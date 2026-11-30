# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Private fixed explicit attach owner; never a general callback executor."""
import contextlib
import copy
import os

from oslo_utils import uuidutils

from nova import exception, objects
from nova.compute import device_mutation, lun_startup, storage_contract
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md_runtime as runtime
from nova.compute import ordinary_nvme_attach as contract
from nova.compute import ordinary_nvme_legacy
from nova.compute import volume_secret_contract as secrets


class AttachCall:
    def __init__(self, guard, context, driver, instance, bdm, volume_api):
        from nova.virt.block_device import DriverVolumeBlockDevice
        if type(bdm) is not DriverVolumeBlockDevice:
            common.conflict()
        self.guard, self.context, self.driver = guard, context, driver
        self.instance, self.bdm, self.volume_api = instance, bdm, volume_api
        self.before = storage_contract.bdm_binding(bdm._bdm_obj)
        self.thread, self.pid = runtime.THREAD.get_ident(), os.getpid()
        self.record = self.scope = self._gate = None
        self.finished = self._entered = self._discovered = False
        self._collection_started = False
        self._attach_started = self._connecting = self._connected = False
        self._guest_complete = self._metadata_complete = self._cinder_complete = False
        self._staged_binding = None
        self._initialization = None

    def _owner(self):
        if self.thread != runtime.THREAD.get_ident() or self.pid != os.getpid():
            common.conflict()

    def _request(self, cell):
        before = self.before
        if (before['instance_uuid'] != self.instance.uuid or
                self.instance.host != self.guard.host):
            common.conflict()
        selected = dict(instance_uuid=self.instance.uuid, project_id=self.instance.project_id,
            bdm_uuid=before['uuid'], volume_id=before['volume_id'], attachment_id=before['attachment_id'])
        request = dict(version=1, action='attach', source_cell_uuid=cell, consumer=selected,
            footprint=dict(version=1, keys=sorted([['all_host', '*'], ['md_parent', '/dev/md'],
                                                  ['volume', before['volume_id']]])),
            arguments=dict(mountpoint=before['device_name'], disk_bus=before['disk_bus'],
                device_type=before['device_type'], tag=before['tag'], origin='attach'))
        contract.validate_request(request)
        return request

    def _args(self):
        return (self.guard.reader.context, self.record['id'], self.guard.host,
            self.guard.reader.cell_uuid, self.record['request']['consumer'], self.record['revision'],
            device_mutation.owner(self.record), self.record['phases'][contract.PHASE]['grant'])

    def _unknown(self):
        if self.record is None:
            return
        try:
            self.record = objects.InstanceDeviceMutation.ordinary_nvme_attach_transition(
                *self._args(), self.before, None)
        except BaseException:
            pass  # Durable DISPATCHED/committed reply loss still excludes use.

    def __enter__(self):
        try:
            self._owner()
            if (self._entered or not self.context.is_admin and self.context.project_id != self.instance.project_id or
                    getattr(self.instance, '_startup_invocation', None) is not None or
                    getattr(self.instance, '_ordinary_nvme_invocation', None) is not None or
                    getattr(self.bdm, '_ordinary_nvme_attach', None) is not None):
                common.conflict()
            self._entered = True
            capability = self.guard.qualify(self.driver)
            request = self._request(capability['cell_uuid'])
            if storage_contract.bdm_binding(self.bdm._bdm_obj) != self.before:
                common.conflict()
            self._gate = contextlib.ExitStack()
            self._gate.enter_context(secrets.gate(self.guard.host, {self.before['volume_id']}))
            self._gate.enter_context(runtime.gate(self.guard.host))
            self.guard.reader.refresh()
            if self.guard.reader.cell_uuid != capability['cell_uuid']:
                common.conflict()
            runtime.STATE.require_host_available(self.guard.host)
            if self.guard.reader.values:
                common.conflict()
            token, executor = uuidutils.generate_uuid(), uuidutils.generate_uuid()
            self.record = objects.InstanceDeviceMutation.ordinary_nvme_attach_publish(
                self.guard.reader.context, token, self.guard.host,
                self.guard.reader.cell_uuid, executor, request, self.before)
            status, grant = contract.state(self.record)
            if (status != 'DISPATCHED' or self.record['id'] != token or self.record['request'] != request or
                    self.record['admitted_host'] != self.guard.host or
                    device_mutation.owner(self.record) != dict(role='compute', id=executor, host=self.guard.host, generation=1)):
                common.conflict()
            self.scope = lun_startup.Invocation(self, grant, contract.intent(self.record))
            runtime.STATE.register(self.guard.host, self.record, self.scope)
            self.bdm._ordinary_nvme_attach = self
            with self.scope._lock:
                self.scope._started, self.scope._workers = True, 1
            return self
        except BaseException:
            try:
                self._unknown()
            finally:
                if self._gate is not None:
                    self._gate.close()
            raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def require_entry(self, bdm, context, instance, volume_api, driver, do_driver_attach):
        """Exact private decorator entry, never a serialized guard bypass."""
        try:
            self._active()
            if (bdm is not self.bdm or context is not self.context or
                    instance is not self.instance or volume_api is not self.volume_api or
                    driver is not self.driver or do_driver_attach is not True or
                    getattr(self, '_bdm_entry_started', False)):
                common.conflict()
            self._current()
            self._bdm_entry_started = True
        except BaseException:
            self._failed()

    def attach_from_bdm(self, context, instance, volume, volume_api, driver, do_driver_attach):
        try:
            self._active()
            if (context is not self.context or instance is not self.instance or
                    volume_api is not self.volume_api or driver is not self.driver or
                    do_driver_attach is not True or not getattr(self, '_bdm_entry_started', False)):
                common.conflict()
            self._bdm_volume = volume
            self.discover(volume)
            if not self.finished:
                self.attach_selected()
                return
        except BaseException:
            self._failed()
        # Positive non-NVMe ACK released the gates. Preserve original later
        # exceptions/compensation while consuming exactly this discovery once.
        if self.before['attachment_id'] is None:
            return self.bdm._legacy_volume_attach(context, volume, self.connector,
                instance, volume_api, driver, do_driver_attach,
                _ordinary_attach=self)
        return self.bdm._volume_attach(context, volume, self.connector, instance,
            volume_api, driver, self.before['attachment_id'], do_driver_attach,
            _ordinary_attach=self)

    def legacy_connection(self, bdm, context, volume, connector, instance, api, driver, attachment):
        try:
            self._owner()
            if (not self.finished or not self._discovered or self._attach_started or
                    getattr(self, '_legacy_consumed', False) or
                    bdm is not self.bdm or context is not self.context or
                    instance is not self.instance or api is not self.volume_api or
                    driver is not self.driver or volume is not self._bdm_volume or
                    connector is not self.connector or attachment != self.before['attachment_id'] or
                    bdm.__dict__.get('_ordinary_nvme_attach') is not self or
                    storage_contract.bdm_binding(bdm._bdm_obj) != self.before or
                    contract.state(self.record)[0] != 'CONFIRMED' or
                    common.output(self.record, contract.PHASE) != dict(
                        version=1, completed=True, disposition='not_nvme',
                        protocol=self.connection['driver_volume_type']) or
                    self.connection['driver_volume_type'] == 'nvmeof' or
                    self._gate._exit_callbacks):
                common.conflict()
            self._legacy_consumed = True
            return self.connection
        except BaseException:
            # A rejected private handoff has not entered legacy continuation.
            # Never let its failure trigger update_db save or remote cleanup.
            raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def discover(self, volume):
        """Collect and consume this live owner's connector exactly once."""
        try:
            self._active()
            if self._collection_started or self._discovered:
                common.conflict()
            self._collection_started = True
            if not isinstance(volume, dict) or volume.get('id') != self.before['volume_id']:
                common.conflict()
            self.volume = copy.deepcopy(volume)
            from nova.virt.libvirt import ordinary_connector_identity
            collector = ordinary_connector_identity.Owned(self)
            self._discovery_collector = collector
            collector.collect()
            self._collector_result = collector.consume()
            return self._discover_collected()
        except BaseException:
            self._failed()

    def _discover_collected(self):
        try:
            self._owner()
            if not self._entered or self._discovered or self.finished:
                common.conflict()
            self.scope.check_native()
            from nova.virt.libvirt import ordinary_connector_identity
            collector = getattr(self, '_discovery_collector', None)
            if type(collector) is not ordinary_connector_identity.Owned:
                common.conflict()
            collector.require_consumed()
            self._discovered = True
            volume = self.volume
            connector = copy.deepcopy(self._collector_result)
            self.connector = copy.deepcopy(connector)
            self._current()
            attachment = self.before['attachment_id']
            if attachment is None:
                ci = self.scope.native_call(self.volume_api.initialize_connection_once,
                    self.context, self.before['volume_id'], connector)
            else:
                if volume.get('multiattach', False) and not self.driver.capabilities.get('supports_multiattach', False):
                    common.conflict()
                response = self.scope.native_call(self.volume_api.attachment_update_once,
                    self.context, attachment, connector, self.before['device_name'])
                if not isinstance(response, dict):
                    common.conflict()
                ci = response.get('connection_info')
            if (not isinstance(ci, dict) or not isinstance(ci.get('data'), dict) or
                    ci.get('driver_volume_type') not in contract.PROTOCOLS):
                common.conflict()
            ci.setdefault('serial', self.before['volume_id'])
            if attachment is not None and volume.get('multiattach', False):
                ci['multiattach'] = True
            self.connection = ci
            if ci['driver_volume_type'] != 'nvmeof':
                self._finish_non_nvme(ci['driver_volume_type'])
                # No local filesystem/transport operation is permitted before
                # this exact own ACK and release, even for an NFS continuation.
                self._gate.close()
            elif ordinary_nvme_legacy.volume_id(ci) != self.before['volume_id']:
                common.conflict()
            return ci
        except BaseException:
            if self.scope is not None:
                self.scope.mark_incomplete()
            raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def _active(self):
        self._owner()
        if (self.finished or self.scope is None or
                getattr(self.bdm, '_ordinary_nvme_attach', None) is not self):
            common.conflict()
        self.guard.require_driver(self.driver)
        self.scope.check_native()

    def _current(self):
        # Original owner only, outside all native subworkers. This is current
        # known-drift refusal, not a fence against independent later writers.
        self._active()
        expected = self._staged_binding if self._staged_binding is not None else self.before
        reply = objects.InstanceDeviceMutation.ordinary_nvme_attach_current(*self._args(), expected)
        common.exact(reply, ('record', 'binding'))
        if reply['record'] != self.record or reply['binding'] != expected:
            common.conflict()

    def _failed(self):
        if self.scope is not None:
            self.scope.mark_incomplete()
        raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def attach_selected(self):
        from nova.virt.libvirt import ordinary_nvme_initialization, ordinary_nvme_guard
        try:
            self._active()
            if (not self._discovered or self._attach_started or
                    self.connection['driver_volume_type'] != 'nvmeof' or
                    storage_contract.bdm_binding(self.bdm._bdm_obj) != self.before):
                common.conflict()
            self._current()
            self._attach_started = True
            self.bdm._preserve_multipath_id(self.connection)
            self._initialization = ordinary_nvme_initialization.Initialization(
                self.driver, self.instance, [self.connection], 'attach')
            self._initialization.__enter__()
            claim = self._initialization.claim(self.driver, self.instance, self.connection)
            claim.bind(self.driver, self.instance, self.connection, self.scope)
            self.scope._ordinary_nvme_permit = ordinary_nvme_guard.AttachPermit(self, claim)
            self.instance._ordinary_nvme_invocation = self.scope
            self.instance._ordinary_nvme_attach = self
            self.driver.attach_volume(self.context, self.connection, self.instance,
                self.before['device_name'], disk_bus=self.before['disk_bus'],
                device_type=self.before['device_type'])
            if not self._metadata_complete:
                common.conflict()
            self.bdm['connection_info'] = self.connection
            if self.bdm.volume_size is None:
                self.bdm.volume_size = self.volume.get('size')
            self.bdm.save()
            self._verify_guest()
            if self.before['attachment_id'] is None:
                status = self.volume.get('attach_status')
                if status == 'detached':
                    self.scope.native_call(self.volume_api.attach_once, self.context,
                        self.before['volume_id'], self.instance.uuid,
                        self.before['device_name'], mode=self.connection['data'].get('access_mode', 'rw'))
                elif status != 'attached':
                    common.conflict()
            else:
                self.scope.native_call(self.volume_api.attachment_complete_once,
                    self.context, self.before['attachment_id'])
            self._verify_guest()
            self._cinder_complete = True
        except BaseException:
            self._failed()

    def attach_native(self, driver, context, ci, instance, mountpoint, disk_bus, device_type, encryption):
        from nova.compute import power_state
        from nova.virt.libvirt import blockinfo, mutation_native, ordinary_swap_xml as xml
        import nova.conf
        try:
            self._active()
            if (driver is not self.driver or instance is not self.instance or ci is not self.connection or
                    context is not self.context or mountpoint != self.before['device_name'] or
                    disk_bus != self.before['disk_bus'] or device_type != self.before['device_type'] or
                    not self._attach_started or self._connected or self._connecting):
                common.conflict()
            owned_host = mutation_native.OwnedHost(self.scope, driver._host)
            guest = owned_host.get_guest(instance)
            self.guest, self.owned_host = guest, owned_host
            if guest.uuid != instance.uuid or not guest.has_persistent_configuration():
                common.conflict()
            self._power = guest.get_power_state(owned_host)
            if self._power not in (power_state.RUNNING, power_state.PAUSED, power_state.SHUTDOWN):
                common.conflict()
            self._live = self._power in (power_state.RUNNING, power_state.PAUSED)
            before = self._observations()
            for text in before.values():
                root = xml._parse(text)
                if any(d.find('target') is not None and d.find('target').get('dev') == mountpoint[5:]
                       for d in root.findall('./devices/disk')):
                    common.conflict()
            data = ci['data']
            if any(key in data for key in ('logical_block_size', 'physical_block_size')) and nova.conf.CONF.libvirt.virt_type not in ('kvm', 'qemu'):
                common.conflict()
            self._current()
            self._connecting = True
            try:
                driver._connect_volume(context, ci, instance, encryption=encryption)
                permit = self.scope._ordinary_nvme_permit
                if len(permit._connections) != 1 or permit.realized != [ci]:
                    common.conflict()
                self._connected = True
            finally:
                self._connecting = False
            disk_info = blockinfo.get_info_from_bdm(instance, nova.conf.CONF.libvirt.virt_type,
                instance.image_meta, dict(device_name=mountpoint[5:], disk_bus=disk_bus, device_type=device_type))
            if disk_info['bus'] == 'scsi':
                disk_info['unit'] = driver._get_scsi_controller_next_unit(guest)
            # Keep the actual config producer, with private strict secret reads.
            config_driver = copy.copy(driver)
            config_driver.volume_drivers = dict(driver.volume_drivers)
            backend = copy.copy(driver._get_volume_driver(ci))
            backend.host = _ConfigHost(self)
            config_driver.volume_drivers['nvmeof'] = backend
            conf = config_driver._get_volume_config(instance, ci, disk_info)
            driver._check_discard_for_attach_volume(conf, instance)
            self._proof = AttachmentProof(instance.uuid, mountpoint, before, conf.to_xml())
            if self._observations() != before:
                common.conflict()
            self._current()
            guest.attach_device(conf, persistent=True, live=self._live)
            self._guest_result = self._proof.verify(self._observations())
            self._guest_complete = True
            metadata_driver = copy.copy(driver)
            metadata_driver._host = owned_host
            instance.device_metadata = metadata_driver._build_device_metadata(context, instance)
            instance.save()
            self._verify_guest()
            self._metadata_complete = True
        except BaseException:
            self._failed()

    def _observations(self):
        if (self.guest.uuid != self.instance.uuid or
                self.guest.get_power_state(self.owned_host) != self._power or
                not self.guest.has_persistent_configuration()):
            common.conflict()
        result = dict(config=self.guest.get_xml_desc(dump_inactive=True))
        if self._live:
            result['live'] = self.guest.get_xml_desc()
        return result

    def _verify_guest(self):
        self._active()
        if not self._guest_complete or self._proof.verify(self._observations()) != self._guest_result:
            common.conflict()

    def save(self, bdm):
        from oslo_serialization import jsonutils
        try:
            self._active()
            if bdm is not self.bdm or not self._metadata_complete:
                common.conflict()
            self._verify_guest()
            wanted = dict(self.before, connection_info=copy.deepcopy(self.connection), volume_size=bdm.volume_size)
            current = storage_contract.bdm_binding(bdm._bdm_obj)
            for key, value in current.items():
                if key not in ('connection_info', 'volume_size') and value != self.before[key]:
                    common.conflict()
            if (bdm['connection_info'] != self.connection or bdm['mount_device'] != self.before['device_name'] or
                    any(bdm[key] != self.before[key] for key in ('disk_bus', 'device_type', 'attachment_id'))):
                common.conflict()
            if self._staged_binding is not None:
                if current != self._staged_binding or wanted != self._staged_binding:
                    common.conflict()
                return  # Exact decorator verification, never another mutation.
            reply = objects.InstanceDeviceMutation.ordinary_nvme_attach_stage(
                *self._args(), self.before, self.connection, bdm.volume_size)
            common.exact(reply, ('record', 'binding'))
            saved = reply['record']
            state, grant = contract.state(saved)
            if (reply['binding'] != wanted or state != 'DISPATCHED' or grant != self.scope.grant or
                    saved['id'] != self.record['id'] or saved['request'] != self.record['request'] or
                    device_mutation.owner(saved) != device_mutation.owner(self.record) or
                    saved['revision'] != self.record['revision'] + 1):
                common.conflict()
            self.record, self._staged_binding = saved, copy.deepcopy(wanted)
            bdm._bdm_obj.connection_info = jsonutils.dumps(self.connection)
            bdm._bdm_obj.volume_size = wanted['volume_size']
            bdm._bdm_obj.obj_reset_changes()
        except BaseException:
            self._failed()

    def complete(self):
        try:
            self._active()
            if not self._cinder_complete or self._staged_binding is None:
                common.conflict()
            self.save(self.bdm)
            self._verify_guest()
            output = dict(version=1, completed=True, disposition='attached', protocol='nvmeof')
            with self.scope._lock:
                if self.scope._workers != 1 or self.scope._uncertain:
                    common.conflict()
                self.scope._workers, self.scope._settled = 0, True
            self.scope.require_settled()
            saved = objects.InstanceDeviceMutation.ordinary_nvme_attach_transition(
                *self._args(), self._staged_binding, output)
            runtime.STATE.acknowledge(self.guard.host, saved, self.scope, output)
            self.record, self.finished = saved, True
        except BaseException:
            self._failed()

    def _finish_non_nvme(self, protocol):
        output = dict(version=1, completed=True, disposition='not_nvme', protocol=protocol)
        contract.validate_output(self.record, output)
        with self.scope._lock:
            if self.scope._workers != 1 or self.scope._uncertain:
                common.conflict()
            self.scope._workers, self.scope._settled = 0, True
        self.scope.require_settled()
        saved = objects.InstanceDeviceMutation.ordinary_nvme_attach_transition(
            *self._args(), self.before, output)
        runtime.STATE.acknowledge(self.guard.host, saved, self.scope, output)
        self.record, self.finished = saved, True

    def __exit__(self, exc_type, error, traceback):
        try:
            self._owner()
            if self.finished:
                return False
            if self.scope is not None:
                self.scope.mark_incomplete()
                with self.scope._lock:
                    if self.scope._workers:
                        self.scope._workers -= 1
            self._unknown()
            raise exception.OrdinaryNVMeConsumerIncomplete() from None
        finally:
            if self._initialization is not None:
                self._initialization.__exit__(None, None, None)
            if getattr(self.instance, '_ordinary_nvme_attach', None) is self:
                del self.instance._ordinary_nvme_attach
            if getattr(self.bdm, '_ordinary_nvme_attach', None) is self:
                del self.bdm._ordinary_nvme_attach
            if getattr(self.instance, '_ordinary_nvme_invocation', None) is self.scope:
                del self.instance._ordinary_nvme_invocation
            if self._gate is not None:
                self._gate.close()


class _ConfigHost:
    """Exact known-volume strict lookup for the original NVMe config producer."""
    def __init__(self, call):
        self.call = call

    def find_secret(self, usage_type, usage_id):
        from nova.virt.libvirt import mutation_native, ordinary_nvme_crypto
        call = self.call
        call._active()
        if usage_type != 'volume' or usage_id != call.before['volume_id']:
            common.conflict()
        connection, secret, intent = ordinary_nvme_crypto._existing(
            call.driver, call.scope, usage_id)
        return mutation_native.OwnedHelper(call.scope, secret) if secret is not None else None


class AttachmentProof:
    """Private actual generated config relation; full scope XML stays private."""
    def __init__(self, instance_uuid, mountpoint, before, config_xml, *, source_type='block'):
        from nova.virt.libvirt import device_mutation as descriptor
        from nova.virt.libvirt import ordinary_swap_xml as xml
        common.uuid(instance_uuid)
        if (not isinstance(mountpoint, str) or not mountpoint.startswith('/dev/') or
                not isinstance(before, dict) or set(before) not in ({'config'}, {'config', 'live'})):
            common.conflict()
        self.target = mountpoint[5:]
        self.expected = xml._parse(config_xml)
        if (source_type not in ('block', 'file') or
                self.expected.tag != 'disk' or self.expected.get('type') != source_type or
                xml._single(self.expected, 'target', True).get('dev') != self.target or
                'index' in xml._single(self.expected, 'source', True).attrib):
            common.conflict()
        self.baseline = descriptor.capture_unmanaged(instance_uuid, before, running='live' in before)
        self.before_hashes = {}
        serial_node = xml._single(self.expected, 'serial')
        self.serial = serial_node.text if serial_node is not None else None
        for scope, text in before.items():
            root = xml._parse(text); xml._indices(root)
            if any(d.find('target') is not None and d.find('target').get('dev') == self.target
                   for d in root.findall('./devices/disk')):
                common.conflict()
            if self.serial is not None and any(d.findtext('serial') == self.serial
                    for d in root.findall('./devices/disk')):
                common.conflict()
            self.before_hashes[scope] = descriptor._ordinary_hash(root)
        self.expected_projection = self._projection(self.expected, expected=True)

    def _projection(self, disk, expected=False):
        from nova.virt.libvirt import device_mutation as descriptor
        from nova.virt.libvirt import ordinary_swap_xml as xml
        value = copy.deepcopy(disk)
        source = xml._single(value, 'source', True)
        index = source.attrib.pop('index', None)
        if index is not None:
            if expected:
                common.conflict()
            xml._index(index)
        # Generated alias/address are separately validated as unique placement;
        # any caller-specified alias/address remains an exact config constraint.
        for name in ('alias', 'address'):
            child = xml._single(value, name)
            if child is not None and self.expected.find(name) is None:
                value.remove(child)
        backing = xml._single(value, 'backingStore')
        if backing is not None and self.expected.find('backingStore') is None:
            if backing.attrib or len(backing) or backing.text and backing.text.strip():
                common.conflict()
            value.remove(backing)
        tags = [node.tag for node in value]
        if len(tags) != len(set(tags)):
            common.conflict()
        # Disk child order is formatter-specific; every element/attribute/value
        # remains exact, including encryption secret references and driver flags.
        children = [(node.tag, descriptor._ordinary_hash(node)) for node in value]
        return dict(attributes=dict(value.attrib), children=sorted(children))

    def verify(self, observations):
        from nova.virt.libvirt import device_mutation as descriptor
        from nova.virt.libvirt import ordinary_swap_xml as xml
        if not isinstance(observations, dict) or set(observations) != set(self.before_hashes):
            common.conflict()
        descriptor._ordinary_addition(self.baseline, observations, self.target)
        result = {}
        for scope, text in observations.items():
            root = xml._parse(text); xml._indices(root)
            disk = xml._disk(root, self.target)
            aliases = [node.get('name') for node in root.findall('./devices/*/alias')]
            if len(aliases) != len(set(aliases)) or None in aliases:
                common.conflict()
            if self.serial is not None and len([d for d in root.findall('./devices/disk')
                    if d.findtext('serial') == self.serial]) != 1:
                common.conflict()
            if self._projection(disk) != self.expected_projection:
                common.conflict()
            result[scope] = descriptor._ordinary_hash(root)
            root.find('devices').remove(disk)
            if descriptor._ordinary_hash(root) != self.before_hashes[scope]:
                common.conflict()
        return result
