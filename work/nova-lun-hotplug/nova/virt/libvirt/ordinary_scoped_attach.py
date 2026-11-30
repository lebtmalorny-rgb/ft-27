# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed discovery under the original scoped attach NativeControl owner.

No second operation, grant or session. Collector/export uncertainty retains the
original parent; positive non-NVMe ACK retires only its local MD potential.
"""
import copy
import contextlib

from nova import exception
from nova.compute import device_mutation_contract as common
from nova.compute import device_mutation_repository as repository
from nova.compute import ordinary_md_runtime as runtime
from nova.compute import ordinary_scoped_attach as contract
from nova.compute import storage_contract


class _DriverBinding:
    def __init__(self, original, driver, scope):
        self.original, self.driver, self.scope = original, driver, scope
        self.host, self.owned_host = original._host, driver._host
        self.api, self.raw_api = driver._volume_api, original._volume_api
        self.volume_drivers = driver.volume_drivers


class _ManagerEntry:
    def __init__(self, scope, source, instance, bdm, driver, api):
        self.scope, self.source = scope, source
        self.context = source.elevated()
        self.instance, self.bdm, self.driver, self.api = instance, bdm, driver, api


def prepare_manager(scope, context, original, driver, instance, bdm, api):
    """Bind the original manager's elevation before START or BDM helpers."""
    from nova.virt.libvirt.storage_adapters import CinderAPI
    runtime.State._scoped_owner(scope)
    try:
        binding = require_driver(scope)
        if (context is not scope._context or original is not binding.original or driver is not binding.driver or
                type(api) is not CinderAPI or api._scope is not scope or api._api is not binding.raw_api or
                getattr(scope, '_ordinary_manager_entry', None) is not None or
                getattr(scope, '_ordinary_incoming', None) is not None):
            common.conflict()
        scope.bind_device(bdm)
        entry = _ManagerEntry(scope, context, instance, bdm, driver, api)
        if entry.context is context or not entry.context.is_admin:
            common.conflict()
        scope._ordinary_manager_entry = entry
        ScopedCall(scope, original._host._ordinary_nvme_guard, entry.context,
                   original, instance, bdm, api._api)
        return entry.context
    except BaseException:
        scope.mark_incomplete()
        raise


def bind_driver(original, driver, scope):
    """Called only by the existing owned-driver factory, before any effects."""
    runtime.State._scoped_owner(scope)
    if getattr(scope, '_ordinary_attach_driver', None) is not None:
        common.conflict()
    binding = _DriverBinding(original, driver, scope)
    scope._ordinary_attach_driver = binding
    require_driver(scope)


def require_driver(scope):
    from nova.virt.libvirt.driver import LibvirtDriver
    from nova.virt.libvirt.mutation_native import OwnedHost
    from nova.virt.libvirt.storage_adapters import CinderAPI
    runtime.State._scoped_owner(scope)
    binding = getattr(scope, '_ordinary_attach_driver', None)
    if type(binding) is not _DriverBinding or binding.scope is not scope:
        common.conflict()
    original, driver = binding.original, binding.driver
    if (type(original) is not LibvirtDriver or type(driver) is not LibvirtDriver or
            original is driver or original._host is not binding.host or
            driver._host is not binding.owned_host or type(binding.owned_host) is not OwnedHost or
            binding.owned_host._scope is not scope or binding.owned_host._helper is not binding.host or
            driver._storage_mutation_scope is not scope or driver._volume_api is not binding.api or
            type(binding.api) is not CinderAPI or binding.api._scope is not scope or
            binding.api._api is not binding.raw_api or original._volume_api is not binding.raw_api or
            driver.volume_drivers is not binding.volume_drivers):
        common.conflict()
    return binding


def current_call(scope):
    """Select only the private factory/consumer pair, without a saved-row permit."""
    if scope is None:
        return None
    binding = getattr(scope, '_ordinary_attach_driver', None)
    call = getattr(scope, '_ordinary_incoming', None)
    if binding is None and call is None:
        return None
    if type(call) is not ScopedCall or call.scope is not scope:
        common.conflict()
    call._owner()
    require_driver(scope)
    return call


class ConfigHost:
    """Strict known-volume secret lookup for the actual config producer."""
    def __init__(self, call):
        self.call = call

    def find_secret(self, usage_type, usage_id):
        from nova.virt.libvirt import mutation_native, ordinary_nvme_crypto
        from nova.virt.libvirt import ordinary_scsi_attach
        call = self.call
        call._continuation_record()
        if call.connection['driver_volume_type'] == 'nvmeof':
            if not getattr(call, '_nvme_context_active', False):
                common.conflict()
        elif call.connection['driver_volume_type'] == 'nfs':
            call._nfs_mounted.check()
        else:
            permit = getattr(call, '_scsi_permit', None)
            if (type(permit) is not ordinary_scsi_attach.Permit or
                    permit.call is not call or permit.scope is not call.scope or
                    permit.grant != call.scope.grant):
                common.conflict()
        if (not getattr(call, '_connect_complete', False) or
                usage_type != 'volume' or usage_id != call.before['volume_id']):
            common.conflict()
        unused, secret, intent = ordinary_nvme_crypto._existing(
            call.driver, call.scope, usage_id)
        if call.connection['driver_volume_type'] == 'nfs' and secret is not None:
            common.conflict()  # This finite file realization is plaintext.
        return mutation_native.OwnedHelper(call.scope, secret) if secret is not None else None


class ScopedCall:
    def __init__(self, scope, guard, context, driver, instance, bdm, volume_api):
        from nova.virt.block_device import DriverVolumeBlockDevice
        from nova.virt.libvirt.ordinary_nvme_guard import Guard
        self.scope = scope
        self._manager_entry = getattr(scope, '_ordinary_manager_entry', None)
        try:
            runtime.State._scoped_owner(scope)
            if type(guard) is not Guard:
                common.conflict()
            guard.require_driver(driver)
            scope.check_native()
            entry = self._manager_entry
            if entry is not None and (type(entry) is not _ManagerEntry or entry.scope is not scope or
                    entry.source is not scope._context or entry.context is not context or
                    entry.instance is not instance or entry.bdm is not bdm or entry.api._api is not volume_api):
                common.conflict()
            if (type(bdm) is not DriverVolumeBlockDevice or entry is None and scope._context is not context or
                    scope._device is not bdm or getattr(scope, '_ordinary_incoming', None) is not None):
                common.conflict()
            record = runtime.STATE.check_scoped(guard.host, scope)
            if (record['instance_uuid'] != instance.uuid or record['project_id'] != instance.project_id or
                    instance.host != guard.host):
                common.conflict()
            self.guard, self.context, self.driver = guard, context, driver
            self.instance, self.bdm, self.volume_api = instance, bdm, volume_api
            self.before = storage_contract.bdm_binding(bdm._bdm_obj)
            self._collection_started = self._discovered = self._md_acknowledged = False
            self._selection_started = False
            self._selection_saved = None
            scope._ordinary_incoming = self
            repository.require_scoped_attach(context)
            capability = guard.qualify(driver)
            args = record['phases'][scope._phase]['intent']['arguments']
            if capability['cell_uuid'] != args[contract.MARKER]['source_cell_uuid']:
                common.conflict()
            self._current()
        except BaseException:
            self._failed()

    @property
    def record(self):
        return self.scope.snapshot

    def _owner(self):
        runtime.State._scoped_owner(self.scope)
        if getattr(self.scope, '_ordinary_incoming', None) is not self:
            common.conflict()
        entry = self._manager_entry
        if entry is not None and (type(entry) is not _ManagerEntry or
                getattr(self.scope, '_ordinary_manager_entry', None) is not entry or
                entry.scope is not self.scope or entry.source is not self.scope._context or
                entry.context is not self.context or entry.instance is not self.instance or entry.bdm is not self.bdm):
            common.conflict()

    def require_entry(self, bdm, context, instance, api, driver, do_driver_attach):
        try:
            self._active()
            entry = self._manager_entry
            binding = require_driver(self.scope)
            if (entry is None or bdm is not self.bdm or context is not self.context or instance is not self.instance or
                    api is not entry.api or driver is not entry.driver or driver is not binding.driver or
                    do_driver_attach is not True or getattr(self, '_decorator_entered', False)):
                common.conflict()
            self._decorator_entered = True
            self._current()
        except BaseException:
            self._failed()

    def _active(self):
        self._owner()
        self.scope.check_native()
        self.guard.require_driver(self.driver)
        if self._md_acknowledged:
            common.conflict()  # This collector/selection lifetime is consumed.
        runtime.STATE.check_scoped(self.guard.host, self.scope)
        if self.scope._device is not self.bdm or storage_contract.bdm_binding(self.bdm._bdm_obj) != self.before:
            common.conflict()

    def _current(self):
        self._active()
        self.scope.incoming_current(self.before)

    def _failed(self):
        # A foreign/forked caller must not acquire an inherited scope lock.
        try:
            runtime.State._scoped_owner(self.scope)
        except BaseException:
            pass
        else:
            self.scope.mark_incomplete()
        raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def _continuation_record(self):
        """Same live call through its ordered local receipt continuation."""
        from nova.virt.libvirt.storage_adapters import CinderAPI
        self._owner()
        self.scope.check_native()
        self.guard.require_driver(self.driver)
        binding = require_driver(self.scope)
        api = getattr(self, '_continuation_api', None)
        if (not getattr(self, '_continuation_started', False) or
                not self._discovered or binding.original is not self.driver or
                getattr(self, '_continuation_driver', None) is not binding.driver or
                type(api) is not CinderAPI or api._scope is not self.scope or api._api is not self.volume_api or
                self.scope._device is not self.bdm or
                self.connection is not self._export_result):
            common.conflict()
        local = storage_contract.bdm_binding(self.bdm._bdm_obj)
        sized = dict(self.before, volume_size=self.before['volume_size']
                     if self.before['volume_size'] is not None else self.volume.get('size'))
        if local not in (self.before, sized):
            common.conflict()
        if getattr(self, '_lower_complete', False):
            if (self._lower_result != self._lower_result_snapshot or
                    self.connection != self._realized_connection):
                common.conflict()
            if self.connection['driver_volume_type'] == 'nvmeof':
                from nova.virt.libvirt import ordinary_nvme_native
                if ordinary_nvme_native.connected_path(self.scope,
                        self._discovery_connection['data'], self._lower_result) != self.connection['data']['device_path']:
                    common.conflict()
            if self.connection['driver_volume_type'] == 'nfs':
                from nova.virt.libvirt import ordinary_nfs_attach
                if ordinary_nfs_attach.connected_path(self, self._volume_backend,
                        self.connection, self._lower_result) != self.connection['data']['device_path']:
                    common.conflict()
        elif self.connection != self._discovery_connection:
            common.conflict()
        record = self.scope.snapshot
        value = contract.state(record)
        receipt = value.get('local_receipts', {}).get(contract.CHECKPOINT)
        if (receipt is None or
                receipt['output'] != contract.selected_output(record, self._discovery_connection)):
            common.conflict()
        if receipt['output']['protocol'] == 'nvmeof':
            if (self._md_acknowledged or len(contract.pending(record)) != 1 or
                    runtime.STATE.check_scoped(self.guard.host, self.scope) != record):
                common.conflict()
        elif not self._md_acknowledged or contract.pending(record):
            common.conflict()
        if receipt['output']['protocol'] == 'nfs':
            runtime.STATE.check_scoped_mount(self.guard.host, self)
        comparable = copy.deepcopy(record)
        comparable['revision'] = self._selection_saved['revision']
        comparable['updated_at'] = self._selection_saved['updated_at']
        receipts = comparable['phases'][self.scope._phase]['local_receipts']
        for name in ('device_metadata_updated', 'bdm_connected'):
            receipts.pop(name, None)
        if contract.owner_record(comparable, self._selection_saved) != self._selection_saved:
            common.conflict()
        self._current_binding(record)
        return record

    def _current_binding(self, record):
        receipt = record['phases'][self.scope._phase].get('local_receipts', {}).get('bdm_connected')
        expected = copy.deepcopy(self.before)
        if receipt is not None:
            if (not getattr(self, '_connect_complete', False) or self._connecting or
                    self.bdm['connection_info'] is not self.connection):
                common.conflict()
            output = common.connected_output(self.before['uuid'], self.before['volume_id'],
                self.before['attachment_id'], self._realized_connection, self.bdm.volume_size)
            if receipt['output'] != output:
                common.conflict()
            expected.update(connection_info=copy.deepcopy(self._realized_connection),
                            volume_size=self.bdm.volume_size)
        return expected

    def current_binding(self):
        return self._current_binding(self._continuation_record())

    def saved_bdm(self, before):
        """Require the exact acknowledged write before the next remote effect."""
        record = self._continuation_record()
        phase = self.scope._phase
        receipts = record['phases'][phase]['local_receipts']
        previous = before['phases'][phase]['local_receipts']
        if ('bdm_connected' not in receipts or
                record['revision'] != before['revision'] + ('bdm_connected' not in previous)):
            common.conflict()
        comparable = copy.deepcopy(record)
        comparable['revision'], comparable['updated_at'] = before['revision'], before['updated_at']
        if 'bdm_connected' not in previous:
            del comparable['phases'][phase]['local_receipts']['bdm_connected']
        if contract.owner_record(comparable, before) != before:
            common.conflict()

    def take_non_nvme_connection(self, driver, context, instance, bdm, volume_api):
        """Consume the actual selected CI once without another Cinder export."""
        return self._take_connection(driver, context, instance, bdm, volume_api,
                                     nvme=False)

    def take_nvme_connection(self, driver, context, instance, bdm, volume_api):
        """Consume selection while retaining the original MD exclusion."""
        return self._take_connection(driver, context, instance, bdm, volume_api,
                                     nvme=True)

    def _take_connection(self, driver, context, instance, bdm, volume_api, *, nvme):
        try:
            self._owner()
            if (getattr(self, '_continuation_started', False) or context is not self.context or
                    instance is not self.instance or bdm is not self.bdm or
                    not self._discovered or
                    (self._discovery_connection['driver_volume_type'] == 'nvmeof') != nvme):
                common.conflict()
            self._continuation_started = True
            self._continuation_driver, self._continuation_api = driver, volume_api
            self._continuation_record()
            self.scope.incoming_current(self.before, continuation=self)
            self._continuation_record()
            return self.connection
        except BaseException:
            self._failed()

    @contextlib.contextmanager
    def nvme_context(self, driver, context, ci, instance):
        """Retain the original owner while preparing one NVMe lower call."""
        from nova.virt.libvirt import ordinary_nvme_guard
        from nova.virt.libvirt import ordinary_nvme_initialization
        permit = None
        try:
            self._owner()
            record = self._continuation_record()
            binding = require_driver(self.scope)
            if (driver is not binding.driver or context is not self.context or
                    ci is not self.connection or instance is not self.instance or
                    ci['driver_volume_type'] != 'nvmeof' or
                    getattr(self, '_nvme_context_entered', False) or
                    getattr(self, '_connect_started', False) or
                    getattr(instance, '_startup_invocation', None) is not None or
                    getattr(instance, '_ordinary_nvme_invocation', None) is not None or
                    getattr(self.scope, '_ordinary_nvme_permit', None) is not None):
                common.conflict()
            self._nvme_context_entered = True
            with contextlib.ExitStack() as stack:
                stack.enter_context(runtime.gate(self.guard.host))
                self.guard.reader.refresh()
                self.scope.incoming_current(self.before, continuation=self)
                current = self._continuation_record()
                marker = current['phases'][self.scope._phase]['intent']['arguments'][contract.MARKER]
                if (current != record or self.guard.reader.cell_uuid != marker['source_cell_uuid'] or
                        self.guard.reader.values != contract.pending(current)):
                    common.conflict()
                runtime.STATE.check_scoped(self.guard.host, self.scope)
                with runtime.STATE.lock:
                    if any(entry['host'] == self.guard.host and
                           entry.get('invocation') is not self.scope
                           for entry in runtime.STATE.pending.values()):
                        common.conflict()
                self._initialization = stack.enter_context(
                    ordinary_nvme_initialization.Initialization(
                        self.driver, instance, [ci], 'attach'))
                claim = self._initialization.claim(self.driver, instance, ci)
                claim.bind(self.driver, instance, ci, self.scope)
                self._initialization_claim = claim
                self._nvme_context_active = True
                try:
                    permit = ordinary_nvme_guard.ScopedAttachPermit(self, claim)
                    self._nvme_permit = self.scope._ordinary_nvme_permit = permit
                    instance._ordinary_nvme_invocation = self.scope
                    yield permit
                    if (getattr(self, '_connect_started', False) and
                            not getattr(self, '_connect_complete', False)):
                        common.conflict()
                finally:
                    self._nvme_context_active = False
                    if permit is not None:
                        if (getattr(self.scope, '_ordinary_nvme_permit', None) is not permit or
                                getattr(instance, '_ordinary_nvme_invocation', None) is not self.scope):
                            common.conflict()
                        del self.scope._ordinary_nvme_permit
                        del instance._ordinary_nvme_invocation
        except BaseException:
            self._failed()

    def attach_from_bdm(self, context, instance, volume, api, driver, do_driver_attach):
        """Continue the original BDM body with this one collected export."""
        try:
            self._owner()
            binding = require_driver(self.scope)
            if (context is not self.context or instance is not self.instance or
                    driver is not binding.driver or do_driver_attach is not True or
                    self.bdm.__dict__.get('_device_mutation_scope') is not self.scope or
                    getattr(self, '_bdm_entry_started', False)):
                common.conflict()
            self._bdm_entry_started = True
            if self._manager_entry is not None and not getattr(self, '_decorator_entered', False):
                common.conflict()
            if not self._discovered:
                if self._manager_entry is None:
                    common.conflict()
                self.discover(volume)
            if volume != self.volume:
                common.conflict()
            self._bdm_volume = volume
            self._bdm_connector = copy.deepcopy(self._collector_result)
            with contextlib.ExitStack() as stack:
                if self.connection['driver_volume_type'] == 'nvmeof':
                    ci = self.take_nvme_connection(driver, context, instance, self.bdm, api)
                    stack.enter_context(self.nvme_context(driver, context, ci, instance))
                if self.before['attachment_id'] is None:
                    self.bdm._legacy_volume_attach(context, volume, self._bdm_connector,
                        instance, api, driver, do_driver_attach, _ordinary_attach=self)
                else:
                    self.bdm._volume_attach(context, volume, self._bdm_connector,
                        instance, api, driver, self.before['attachment_id'], do_driver_attach,
                        _ordinary_attach=self)
                if ((self.before['attachment_id'] is not None or volume.get('attach_status') == 'detached') and
                        not getattr(self, '_cinder_complete', False)):
                    common.conflict()
                self.scope.incoming_current(self.current_binding(), continuation=self)
                self._bdm_complete = True
        except BaseException:
            self._failed()

    def legacy_connection(self, bdm, context, volume, connector, instance, api, driver, attachment):
        try:
            self._owner()
            if (not getattr(self, '_bdm_entry_started', False) or volume is not self._bdm_volume or
                    connector is not self._bdm_connector or attachment != self.before['attachment_id']):
                common.conflict()
            if self.connection['driver_volume_type'] == 'nvmeof':
                self._continuation_record()
                if (bdm is not self.bdm or context is not self.context or instance is not self.instance or
                        api is not self._continuation_api or driver is not self._continuation_driver or
                        not getattr(self, '_nvme_context_active', False) or
                        getattr(self, '_nvme_bdm_consumed', False)):
                    common.conflict()
                self._nvme_bdm_consumed = True
                return self.connection
            return self.take_non_nvme_connection(driver, context, instance, bdm, api)
        except BaseException:
            self._failed()

    def before_cinder(self, api, name, args, kwargs):
        try:
            record = self._continuation_record()
            self.native_realization()
            expected = ('attachment_complete', (self.context, self.before['attachment_id']), {})
            if self.before['attachment_id'] is None:
                expected = ('attach', (self.context, self.before['volume_id'], self.instance.uuid,
                    self.before['device_name']), {'mode': self.connection['data'].get('access_mode', 'rw')})
            if (api is not self._continuation_api or not getattr(self, '_bdm_entry_started', False) or
                    (name, args, kwargs) != expected or not args or args[0] is not self.context or
                    getattr(self, '_cinder_started', False) or
                    'bdm_connected' not in record['phases'][self.scope._phase]['local_receipts']):
                common.conflict()
            self._cinder_started = True
            self._cinder_arguments = (api, name, args, copy.deepcopy(kwargs))
            self.scope.incoming_current(self.current_binding(), continuation=self)
        except BaseException:
            self._failed()

    def after_cinder(self, api, name, args, kwargs):
        try:
            self._continuation_record()
            self.native_realization()
            if (not getattr(self, '_cinder_started', False) or getattr(self, '_cinder_complete', False) or
                    (api, name, args, kwargs) != self._cinder_arguments):
                common.conflict()
            self.scope.incoming_current(self.current_binding(), continuation=self)
            self._cinder_complete = True
        except BaseException:
            self._failed()

    def begin_attach(self, driver, context, ci, instance, mountpoint, disk_bus, device_type):
        try:
            self._continuation_record()
            if (driver is not self._continuation_driver or context is not self.context or
                    ci is not self.connection or instance is not self.instance or
                    (mountpoint, disk_bus, device_type) != tuple(self.before[name] for name in
                        ('device_name', 'disk_bus', 'device_type')) or
                    not getattr(self, '_bdm_entry_started', False) or getattr(self, '_guest_started', False)):
                common.conflict()
            self._guest_started = True
            self.scope.incoming_current(self.current_binding(), continuation=self)
        except BaseException:
            self._failed()

    def prepare_guest(self, guest):
        from nova.compute import power_state
        from nova.virt.libvirt import device_mutation as descriptors
        from nova.virt.libvirt import guest as guest_module, mutation_native
        try:
            self._continuation_record()
            if (not self._guest_started or getattr(self, '_guest', None) is not None or
                    type(guest) is not mutation_native.OwnedHelper or guest._scope is not self.scope or
                    type(guest._helper) is not guest_module.Guest or
                    type(guest._helper._domain) is not mutation_native.OwnedHelper or
                    guest._helper._domain._scope is not self.scope):
                common.conflict()
            self._guest = guest
            self._guest_host = require_driver(self.scope).owned_host
            self._guest_power = guest.get_power_state(self._guest_host)
            if self._guest_power not in (power_state.RUNNING, power_state.PAUSED, power_state.SHUTDOWN):
                common.conflict()
            self._guest_live = self._guest_power in (power_state.RUNNING, power_state.PAUSED)
            self._guest_before = self._guest_observations()
            baseline = self.record['phases'][self.scope._phase]['intent']['arguments']['baseline']
            if baseline['topology_revision'] is not None:
                # Fixed current binds the locked managed topology. Compare
                # this actual domain to that sealed baseline, without
                # reconstructing a topology or recapturing it as unmanaged.
                descriptors.check_before(baseline, self._guest_before)
            else:
                if 'ordinary' in baseline['snapshot']:
                    current = descriptors.capture_unmanaged(self.instance.uuid, self._guest_before, running=self._guest_live)
                else:
                    current = descriptors.capture(self.instance.uuid, self._guest_before, running=self._guest_live, topology=None)
                if current != baseline:
                    common.conflict()
            self.scope.incoming_current(self.current_binding(), continuation=self)
        except BaseException:
            self._failed()

    def _guest_observations(self):
        guest = self._guest
        if (guest.uuid != self.instance.uuid or not guest.has_persistent_configuration() or
                guest.get_power_state(self._guest_host) != self._guest_power):
            common.conflict()
        result = dict(config=guest.get_xml_desc(dump_inactive=True))
        if self._guest_live:
            result['live'] = guest.get_xml_desc()
        return result

    def before_guest(self, guest, conf, live):
        from nova.virt.libvirt.ordinary_nvme_attach import AttachmentProof
        try:
            self._continuation_record()
            if (guest is not self._guest or type(live) is not bool or live != self._guest_live or
                    not self._connect_complete or self._connecting or getattr(self, '_guest_sent', False)):
                common.conflict()
            self._guest_config, self._guest_xml = conf, conf.to_xml()
            source_type, source_attribute = 'block', 'dev'
            if self.connection['driver_volume_type'] == 'nfs':
                self._nfs_mounted.check()
                source_type, source_attribute = 'file', 'file'
            self._guest_proof = AttachmentProof(self.instance.uuid, self.before['device_name'],
                self._guest_before, self._guest_xml, source_type=source_type)
            disk = self._guest_proof.expected
            if (disk.find('source').get(source_attribute) != self._realized_connection['data']['device_path'] or
                    disk.findtext('serial') != self.before['volume_id'] or
                    (disk.find('readonly') is not None) != common.disk_readonly(self.before['device_type'], self.connection)):
                common.conflict()
            self.scope.incoming_current(self.current_binding(), continuation=self)
            if self._guest_observations() != self._guest_before or conf.to_xml() != self._guest_xml:
                common.conflict()
            self._guest_sent = True
        except BaseException:
            self._failed()

    def after_guest(self, guest, conf, live):
        try:
            self._continuation_record()
            if (guest is not self._guest or conf is not self._guest_config or live != self._guest_live or
                    not self._guest_sent or getattr(self, '_guest_complete', False) or conf.to_xml() != self._guest_xml):
                common.conflict()
            if self.connection['driver_volume_type'] == 'nfs':
                self._nfs_mounted.check()
            self._guest_result = self._guest_proof.verify(self._guest_observations())
            self._guest_complete = True
        except BaseException:
            self._failed()

    def _verify_guest(self):
        self._continuation_record()
        if self.connection['driver_volume_type'] == 'nfs':
            self._nfs_mounted.check()
        if (not getattr(self, '_guest_complete', False) or
                self._guest_proof.verify(self._guest_observations()) != self._guest_result):
            common.conflict()

    def after_metadata(self):
        try:
            self._verify_guest()
            if getattr(self, '_metadata_complete', False):
                common.conflict()
            self.scope.incoming_current(self.current_binding(), continuation=self)
            self._metadata_complete = True
        except BaseException:
            self._failed()

    def verify_final(self, observations, running):
        """Final readonly proof after the original helper has fully settled."""
        try:
            self._owner()
            self.scope.require_settled()
            if (not getattr(self, '_metadata_complete', False) or
                    not getattr(self, '_bdm_complete', False) or
                    getattr(self, '_final_verified', False) or running != self._guest_live or
                    self.connection != self._realized_connection or
                    self._guest_config.to_xml() != self._guest_xml or
                    self._guest_proof.verify(observations) != self._guest_result):
                common.conflict()
            if self.connection['driver_volume_type'] == 'nfs':
                self._nfs_mounted.finalize()
            self._final_verified = True
        except BaseException:
            self._failed()

    def finish(self, record):
        try:
            self._owner()
            self.scope.require_settled()
            if not getattr(self, '_final_verified', False):
                common.conflict()
            if self.connection['driver_volume_type'] == 'nvmeof':
                runtime.STATE.acknowledge_scoped_finish(self, record)
            elif self.connection['driver_volume_type'] == 'nfs':
                runtime.STATE.acknowledge_scoped_mount_finish(self, record)
            else:
                contract.finished_reply(self.scope.snapshot, record)
        except BaseException:
            self._failed()

    def begin_connect(self, driver, context, instance, ci, encryption):
        try:
            self._continuation_record()
            if (driver is not self._continuation_driver or context is not self.context or
                    instance is not self.instance or ci is not self.connection or
                    getattr(self, '_connect_started', False)):
                common.conflict()
            if encryption is not None and type(encryption) is not dict:
                common.conflict()
            if ci['driver_volume_type'] == 'nfs':
                if encryption or ('encrypted' in ci['data'] and ci['data']['encrypted'] is not False):
                    raise exception.DeviceMutationUnsupported()
                self._nfs_plaintext = True
            if (ci['driver_volume_type'] in ('iscsi', 'fibre_channel') and
                    'encrypted' in ci['data'] and type(ci['data']['encrypted']) is not bool):
                common.conflict()
            self._connect_started = True
            self.scope.incoming_current(self.before, continuation=self)
            self._connecting = True
            if ci['driver_volume_type'] in ('iscsi', 'fibre_channel'):
                from nova.virt.libvirt import ordinary_scsi_attach
                self._scsi_permit = ordinary_scsi_attach.Permit(self)
            if ci['driver_volume_type'] == 'nvmeof':
                from nova.virt.libvirt import ordinary_nvme_guard
                permit = getattr(self.scope, '_ordinary_nvme_permit', None)
                if type(permit) is not ordinary_nvme_guard.ScopedAttachPermit:
                    common.conflict()
                permit.check(driver._host, instance, ci, 'connect')
        except BaseException:
            self._failed()

    def bind_volume_driver(self, backend, host, ci):
        from os_brick.initiator.connectors import nvmeof
        from nova.virt.libvirt import storage_adapters
        from nova.virt.libvirt.volume import fibrechannel, iscsi, nvme
        try:
            self._continuation_record()
            binding = require_driver(self.scope)
            protocol = self._discovery_connection['driver_volume_type']
            expected = {'iscsi': (iscsi.LibvirtISCSIVolumeDriver, storage_adapters._ISCSIConnector),
                        'fibre_channel': (fibrechannel.LibvirtFibreChannelVolumeDriver, storage_adapters._FCConnector),
                        'nvmeof': (nvme.LibvirtNVMEVolumeDriver, nvmeof.NVMeOFConnector)}[protocol]
            if (not getattr(self, '_connecting', False) or getattr(self, '_volume_backend', None) is not None or
                    host is not binding.owned_host or ci is not self.connection or type(backend) is not expected[0] or
                    backend.host is not host or type(backend.connector) is not expected[1] or
                    protocol != 'nvmeof' and backend.connector._mutation_scope is not self.scope):
                common.conflict()
            self._volume_backend, self._connector = backend, backend.connector
        except BaseException:
            self._failed()

    def before_connector(self, connector, properties):
        try:
            self._continuation_record()
            if (not self._connecting or connector is not self._connector or
                    properties is not self.connection['data'] or getattr(self, '_lower_started', False)):
                common.conflict()
            self._lower_started = True
            self.scope.incoming_current(self.before, continuation=self)
            if (getattr(self, '_scsi_permit', None) is not None and
                    (properties.get('encrypted') is True or
                     self.connection['driver_volume_type'] == 'fibre_channel')):
                # FC normalizes targets in place even for plaintext volumes.
                # Preserve the original Cinder result bound to this call.
                selected = copy.deepcopy(properties)
                if properties.get('encrypted') is True:
                    selected['encrypted'] = False
                self._lower_properties = selected
                return selected
            return properties
        except BaseException:
            self._failed()

    def connector_result(self, connector, properties, result):
        try:
            self._continuation_record()
            if (not self._connecting or not self._lower_started or connector is not self._connector or
                    properties is not self.connection['data'] or getattr(self, '_lower_result', None) is not None or
                    type(result) is not dict or type(result.get('path')) is not str or
                    not result['path'].startswith('/dev/') or not result['path'][5:]):
                common.conflict()
            self._lower_result, self._lower_result_snapshot = result, copy.deepcopy(result)
        except BaseException:
            self._failed()

    def connected_volume(self, backend, ci):
        try:
            self._owner()
            self.scope.check_native()
            if (not self._connecting or backend is not self._volume_backend or ci is not self.connection or
                    getattr(self, '_lower_result', None) is None or self._lower_result != self._lower_result_snapshot):
                common.conflict()
            expected = copy.deepcopy(self._discovery_connection)
            expected['data']['device_path'] = self._lower_result_snapshot['path']
            if expected['driver_volume_type'] == 'fibre_channel' and 'multipath_id' in self._lower_result_snapshot:
                expected['data']['multipath_id'] = self._lower_result_snapshot['multipath_id']
            if ci != expected:
                common.conflict()
            self._realized_connection = copy.deepcopy(expected)
            self._lower_complete = True
            self._continuation_record()
            self.scope.incoming_current(self.before, continuation=self)
            if ci['driver_volume_type'] == 'nfs':
                self._nfs_mounted.check()
        except BaseException:
            self._failed()

    def attach_scsi_crypto(self, driver, context, ci, instance, encryption):
        """Publish the qualified raw result before the exact upper consumer."""
        from os_brick import utils
        from nova.privsep import ordinary_nvme_crypto as privileged
        from nova.privsep import ordinary_nvme_header as header
        from nova.virt.libvirt import ordinary_nvme_crypto
        from nova.virt.libvirt import ordinary_scsi_attach
        try:
            permit = getattr(self, '_scsi_permit', None)
            if type(permit) is not ordinary_scsi_attach.Permit or context is not self.context:
                common.conflict()
            permit.original_driver(driver, instance, ci)
            if not self._lower_complete or getattr(self, '_scsi_crypto_started', False):
                common.conflict()
            self._scsi_crypto_started = True
            if ci['data'].get('encrypted') is not True:
                return ordinary_nvme_crypto.attach(driver, context, instance, ci, encryption, permit)
            raw = self._lower_result_snapshot['path']
            ready = self.scope.native_call(header.ready_scsi, raw, storage_contract.connection_mapping(ci))
            header.validate_scsi_ready(ready)
            if ready['source']['path'] != raw or ready['mapping'] != storage_contract.connection_mapping(ci):
                common.conflict()
            publication = self.scope.native_call(privileged.prepare_scsi_link, ready)
            link = utils._symlink_name_from_device_path(raw)
            if (utils._device_path_from_symlink(link) != raw or publication['path'] != link or
                    publication['source']['target'] != ready['source']['resolved'] or
                    publication['resolved'] != ready['source']['resolved'] or
                    publication['device'] != ready['source']['device']):
                common.conflict()
            self._scsi_new = dict(raw=raw, ready=copy.deepcopy(ready), publication=copy.deepcopy(publication))
            ci['data']['device_path'] = link
            self._realized_connection = copy.deepcopy(ci)
            permit.realized = [copy.deepcopy(ci)]
            permit.realization(driver._host, instance, ci)
            self.scope.incoming_current(self.before, continuation=self)
            return ordinary_nvme_crypto.attach(driver, context, instance, ci, encryption, permit)
        except BaseException:
            self._failed()

    def complete_connect(self, driver, ci, instance):
        try:
            self._continuation_record()
            if (driver is not self._continuation_driver or ci is not self.connection or
                    instance is not self.instance or not self._connecting or not self._lower_complete):
                common.conflict()
            self.scope.incoming_current(self.before, continuation=self)
            self._connecting, self._connect_complete = False, True
        except BaseException:
            self._failed()

    def native_realization(self):
        self._continuation_record()
        if not getattr(self, '_connect_complete', False) or self._connecting:
            common.conflict()
        if getattr(self, '_guest_started', False):
            if not getattr(self, '_metadata_complete', False):
                common.conflict()
            self._verify_guest()
        contract.realized(self.record, self._discovery_connection, self._realized_connection)
        return copy.deepcopy(self._discovery_connection), copy.deepcopy(self._realized_connection)

    def _discovery(self):
        """Private exact result relation, never supplied by a receipt/dict."""
        from nova.virt.libvirt import ordinary_connector_identity
        self._active()
        collector = getattr(self, '_discovery_collector', None)
        if (not self._collection_started or not self._discovered or
                type(collector) is not ordinary_connector_identity.Owned or
                collector.call is not self or collector.scope is not self.scope or
                getattr(self, '_connector_identity', None) is not collector or not collector._consumed or
                self._collector_result != collector._collected or
                self.connection is not self._export_result or self.connection != self._discovery_connection):
            common.conflict()
        contract.selected_output(self.record, self._discovery_connection)
        return self._discovery_connection

    def discover(self, volume):
        from nova.virt.libvirt import ordinary_connector_identity
        try:
            self._active()
            if self._collection_started or self._discovered or not isinstance(volume, dict) or volume.get('id') != self.before['volume_id']:
                common.conflict()
            self._collection_started = True
            self.volume = copy.deepcopy(volume)
            collector = ordinary_connector_identity.Owned(self)
            self._discovery_collector = collector
            collector.collect()
            self._collector_result = collector.consume()
            collector.require_consumed()
            self._current()
            self._discovered = True  # Consumed before the single export call.
            connector = copy.deepcopy(self._collector_result)
            if self.before['attachment_id'] is None:
                ci = self.scope.native_call(self.volume_api.initialize_connection_once,
                    self.context, self.before['volume_id'], connector)
            else:
                if volume.get('multiattach', False) and not self.driver.capabilities.get('supports_multiattach', False):
                    common.conflict()
                response = self.scope.native_call(self.volume_api.attachment_update_once,
                    self.context, self.before['attachment_id'], connector, self.before['device_name'])
                if not isinstance(response, dict):
                    common.conflict()
                ci = response.get('connection_info')
            if not isinstance(ci, dict) or not isinstance(ci.get('data'), dict):
                common.conflict()
            ci.setdefault('serial', self.before['volume_id'])
            if self.before['attachment_id'] is not None and volume.get('multiattach', False):
                ci['multiattach'] = True
            self.bdm._preserve_multipath_id(ci)
            contract.selected_output(self.record, ci)
            self.connection = self._export_result = ci
            self._discovery_connection = copy.deepcopy(ci)
            self._current()
            self.scope.incoming_selected(self)
            if not contract.pending_mounts(self.record):
                runtime.STATE.acknowledge_scoped_mount_selection(self)
            if ci['driver_volume_type'] != 'nvmeof':
                runtime.STATE.acknowledge_scoped_selection(self)
            return ci
        except BaseException:
            self._failed()
