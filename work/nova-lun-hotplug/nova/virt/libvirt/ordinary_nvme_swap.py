# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Private original-owner lifetime for the finite ordinary manager swap."""
import contextlib
import copy
import os
import posixpath
import time

from oslo_utils import uuidutils

from nova import exception, objects
from nova.compute import device_mutation, lun_startup
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md_runtime as runtime
from nova.compute import ordinary_nvme_consumer as consumer
from nova.compute import ordinary_nvme_swap as contract
from nova.compute import volume_secret_contract as secrets
from nova.compute import storage_contract


class _AdapterScope:
    """Private fixed SCSI role; never a new native grant or RPC scope."""
    def __init__(self, call, action):
        self.call, self.action = call, action
        self.grant = copy.deepcopy(call.scope.grant)

    def check_native(self):
        call = self.call
        call.scope.check_native()
        if call.finished or os.getpid() != call.pid or call.scope.grant != self.grant:
            common.conflict()
        if self.action == 'connect':
            if not call._connect_started or call._connected or call._switched:
                common.conflict()
        elif self.action == 'disconnect':
            if not call._switched or not call._disconnect_started or call._disconnected:
                common.conflict()
        else:
            common.conflict()

    def require_removal(self):
        self.check_native()
        if self.action != 'disconnect':
            common.conflict()

    def native_call(self, function, *args, **kwargs):
        self.check_native()
        result = self.call.scope.native_call(function, *args, **kwargs)
        self.check_native()
        return result

    def mark_incomplete(self):
        self.call.scope.mark_incomplete()

    def unlink_ordinary_scsi_publication(self, path):
        from nova.privsep import ordinary_nvme_crypto as crypto
        self.require_removal()
        call = self.call
        selected = getattr(call, '_scsi_old', None)
        if (selected is None or selected['ci'] != call.old or selected['grant'] != self.grant or
                selected['link']['path'] != path or selected['unlink_started'] or
                not selected['raw_link'] and selected['closed'] is None):
            common.conflict()
        selected['unlink_started'] = True
        closed = selected['closed']
        binding = None if closed is None else closed['binding']
        if closed is not None and closed['result'] not in (dict(version=1, exit_code=0), dict(version=1, exit_code=4)):
            common.conflict()
        result = self.native_call(crypto.unlink_scsi_removed_link,
            selected['ready'], selected['link'], binding)
        if result != dict(path=path, resolved=path, source=None, device=None):
            common.conflict()


class SwapCall:
    def __init__(self, guard, context, driver, instance, bdm, new_volume,
                 new_attachment_id, resize_to, is_cinder_migration, volume_api):
        self.guard, self.driver, self.instance, self.bdm = guard, driver, instance, bdm
        self.context = context
        self.volume_api = volume_api
        self.new_volume = copy.deepcopy(new_volume)
        self.arguments = dict(mountpoint=bdm.device_name, new_attachment_id=new_attachment_id,
                              resize_to=resize_to, is_cinder_migration=is_cinder_migration)
        self.thread, self.pid = runtime.THREAD.get_ident(), os.getpid()
        self.before = storage_contract.bdm_binding(bdm)
        self.old = copy.deepcopy(self.before['connection_info'])
        self.record = self.scope = self._gate = None
        self.finished = self._entered = self._discovered = False
        self._switched = False
        self._connect_started = self._connected = False
        self._switch_started = False
        self._disconnect_started = self._disconnected = self._complete_started = False
        self._legacy_taken = False
        self._nfs = None
        self._metadata_refresh = None

    def _owner(self):
        if self.thread != runtime.THREAD.get_ident() or self.pid != os.getpid():
            common.conflict()

    def _request(self, cell):
        selected = dict(instance_uuid=self.instance.uuid, project_id=self.instance.project_id,
            old_volume_id=self.bdm.volume_id, new_volume_id=self.new_volume['id'], bdm_uuid=self.bdm.uuid)
        keys = {('all_host', '*'), ('md_parent', '/dev/md'),
                ('volume', selected['old_volume_id']), ('volume', selected['new_volume_id'])}
        if isinstance(self.old, dict) and self.old.get('driver_volume_type') == 'nvmeof':
            keys.update(consumer.resource_keys(self.old, selected['old_volume_id']))
        request = dict(version=1, action='swap', source_cell_uuid=cell, consumer=selected,
            footprint=dict(version=1, keys=[list(key) for key in sorted(keys)]), arguments=copy.deepcopy(self.arguments))
        contract.validate_request(request)
        return request

    def _unknown(self):
        if self.record is None:
            return
        try:
            self.record = objects.InstanceDeviceMutation.ordinary_nvme_swap_transition(
                self.guard.reader.context, self.record['id'], self.guard.host, self.guard.reader.cell_uuid,
                self.record['request']['consumer'], self.record['revision'], device_mutation.owner(self.record),
                self.record['phases'][contract.PHASE]['grant'], self.before, None)
        except BaseException:
            pass  # Existing DISPATCHED or committed/lost result remains authoritative.

    def __enter__(self):
        try:
            self._owner()
            if not self.context.is_admin and self.context.project_id != self.instance.project_id:
                common.conflict()
            if (self._entered or getattr(self.instance, '_startup_invocation', None) is not None or
                    getattr(self.instance, '_ordinary_nvme_invocation', None) is not None):
                common.conflict()
            self._entered = True
            capability = self.guard.qualify(self.driver)
            request = self._request(capability['cell_uuid'])
            self._gate = contextlib.ExitStack()
            volumes = {self.bdm.volume_id, self.new_volume['id']}
            self._gate.enter_context(secrets.gate(self.guard.host, volumes))
            self._gate.enter_context(runtime.gate(self.guard.host))
            # Shared filesystem consumers/restoration take this before any
            # mount-manager use_count, in the same secret -> MD -> mount order.
            self._gate.enter_context(lun_startup.mount_gate(self.guard.host))
            self.guard.reader.refresh()
            if self.guard.reader.cell_uuid != capability['cell_uuid']:
                common.conflict()
            runtime.STATE.require_host_available(self.guard.host)
            if self.guard.reader.values:
                common.conflict()
            self.record = objects.InstanceDeviceMutation.ordinary_nvme_swap_publish(
                self.guard.reader.context, uuidutils.generate_uuid(), self.guard.host,
                self.guard.reader.cell_uuid, uuidutils.generate_uuid(), request, self.before)
            status, grant = contract.state(self.record)
            if status != 'DISPATCHED':
                common.conflict()
            self.scope = lun_startup.Invocation(self, grant, contract.intent(self.record))
            runtime.STATE.register(self.guard.host, self.record, self.scope)
            # Match the actual caller's old attachment before discovery. The
            # DB correlation is current, not permission to adopt a changed BDM.
            current = self.record['action_receipts']['ordinary_nvme_swap']
            protocol = self.old.get('driver_volume_type') if isinstance(self.old, dict) else None
            if (current['old_attachment_id'] != self.bdm.attachment_id or
                    current['old_protocol'] != (protocol if protocol in contract.PROTOCOLS else None)):
                common.conflict()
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

    def discover(self, connector):
        try:
            self._owner()
            if not self._entered or self._discovered or self.finished:
                common.conflict()
            self.scope.check_native()
            self._discovered = True
            self.connector = copy.deepcopy(connector)
            # Cinder keeps the authorized caller's project/token/catalog route.
            # Guard's tokenless admin context is only Nova journal authority.
            context = self.context
            attachment = self.arguments['new_attachment_id']
            if attachment is None:
                new = self.scope.native_call(lambda: self.volume_api.initialize_connection_once(
                    context, self.new_volume['id'], connector))
            else:
                if self.new_volume.get('multiattach', False) and not self.driver.capabilities.get('supports_multiattach', False):
                    common.conflict()
                value = self.scope.native_call(lambda: self.volume_api.attachment_update_once(
                    context, attachment, connector, self.arguments['mountpoint']))
                if not isinstance(value, dict):
                    common.conflict()
                new = value.get('connection_info')
            if not isinstance(new, dict) or not isinstance(new.get('data'), dict) or not isinstance(self.old, dict):
                common.conflict()
            protocols = (self.old.get('driver_volume_type'), new.get('driver_volume_type'))
            if any(protocol not in contract.PROTOCOLS for protocol in protocols):
                common.conflict()
            if attachment is not None and self.new_volume.get('multiattach', False):
                new['multiattach'] = True
            self.old.setdefault('serial', self.bdm.volume_id)
            new.setdefault('serial', self.new_volume['id'])
            self.new = new
            if 'nvmeof' not in protocols:
                self.finish(dict(version=1, completed=True, disposition='not_nvme',
                    old_protocol=protocols[0], new_protocol=protocols[1], save_volume_id=None))
            else:
                from nova.virt.libvirt.ordinary_nvme_guard import SwapPermit
                if getattr(self.instance, '_ordinary_nvme_invocation', None) is not None:
                    common.conflict()
                self.scope._ordinary_nvme_permit = SwapPermit(self)
                self.instance._ordinary_nvme_invocation = self.scope
            return self.old, new
        except BaseException:
            if self.scope is not None:
                self.scope.mark_incomplete()
            raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def legacy_connections(self, context, driver, instance, bdm, connector,
                           old_volume_id, new_volume, resize_to,
                           new_attachment_id, is_cinder_migration):
        """One private handoff after the exact non-NVMe ACK and gate exit."""
        try:
            self._owner()
            if (not self.finished or self._legacy_taken or self._gate._exit_callbacks or
                    context is not self.context or driver is not self.driver or
                    instance is not self.instance or bdm is not self.bdm or
                    storage_contract.bdm_binding(bdm) != self.before or
                    connector != self.connector or old_volume_id != self.before['volume_id'] or
                    new_volume != self.new_volume or
                    dict(mountpoint=bdm.device_name, new_attachment_id=new_attachment_id,
                         resize_to=resize_to, is_cinder_migration=is_cinder_migration) != self.arguments or
                    common.output(self.record, contract.PHASE)['disposition'] != 'not_nvme'):
                common.conflict()
            self._legacy_taken = True
            return self.old, self.new
        except BaseException:
            raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def connect_new(self):
        """Enter the selected new connection once, under the swap grant."""
        from nova.virt.libvirt import ordinary_nvme_crypto
        try:
            self._owner()
            if (not self._discovered or self.finished or self._switched or
                    self._connect_started or
                    getattr(self.instance, '_ordinary_nvme_invocation', None) is not self.scope):
                common.conflict()
            self.scope.check_native()
            # Consume before entry, including failures before a result exists.
            # Permit.check stays reusable by nested lower/upper validation.
            self._connect_started = True
            self.native = copy.copy(self.driver)
            self.native.volume_drivers = dict(self.driver.volume_drivers)
            # Preserve original swap ordering: native LUKS is unsupported
            # before new connection, including a retained libvirt secret.
            self.old_encryption = ordinary_nvme_crypto._metadata(
                self.native, self.context, self.old, None, self.scope)
            self.new_encryption = ordinary_nvme_crypto._metadata(
                self.native, self.context, self.new, None, self.scope)
            if any(value and self.native._allow_native_luksv1(value)
                   for value in (self.old_encryption, self.new_encryption)):
                raise exception.DeviceMutationUnsupported()
            from nova.virt.libvirt import storage_adapters
            self._scsi_backends = {}
            for action, ci in (('connect', self.new), ('disconnect', self.old)):
                protocol = ci['driver_volume_type']
                if protocol in ('fibre_channel', 'iscsi'):
                    backend = storage_adapters.volume_driver(self.driver._host,
                        _AdapterScope(self, action), ci)
                    self._scsi_backends[action] = backend
                    self.native.volume_drivers[protocol] = backend
            if 'nfs' in (self.old['driver_volume_type'], self.new['driver_volume_type']):
                from nova.virt.libvirt.ordinary_nfs_swap import Mounted
                self._nfs = Mounted(self)
            if self.new['driver_volume_type'] == 'nvmeof':
                self.native._connect_volume(self.context, self.new, self.instance,
                                            encryption=self.new_encryption)
            elif self.new['driver_volume_type'] == 'nfs':
                self._nfs.check()
            elif self.new['driver_volume_type'] == 'rbd':
                self._rbd_call('connect')
            elif self.new['driver_volume_type'] in ('fibre_channel', 'iscsi'):
                self._scsi_call('connect')
            else:
                raise exception.DeviceMutationUnsupported()
            self.scope.check_native()
            self._connected = True
        except BaseException:
            if self.scope is not None:
                self.scope.mark_incomplete()
            raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def _scsi_call(self, action):
        from nova.virt.libvirt import ordinary_nvme_crypto
        self._owner()
        ci = self.new if action == 'connect' else self.old
        encryption = self.new_encryption if action == 'connect' else self.old_encryption
        permit = self.scope._ordinary_nvme_permit
        permit.check(self.driver._host, self.instance, ci, action)
        backend = self._scsi_backends[action]
        if action == 'connect':
            # Keep the installed connector's target normalization private.
            # Only this exact successful helper result realizes the path.
            selected = copy.deepcopy(ci)
            if ci['data'].get('encrypted') is True:
                # These fixed FC/iSCSI transports consume encrypted only in
                # os-brick's permissive result-link decorator. Keep their
                # locks/body, and own publication explicitly after success.
                selected['data']['encrypted'] = False
            self.scope.native_call(backend.connect_volume, selected, self.instance)
            path = selected['data'].get('device_path')
            if (not isinstance(path, str) or not path.startswith('/dev/') or
                    len(path) > 4096 or posixpath.normpath(path) != path or '\x00' in path):
                common.conflict()
            if ci['data'].get('encrypted') is True:
                from os_brick import utils as brick_utils
                from nova.privsep import ordinary_nvme_header as reader
                from nova.privsep import ordinary_nvme_crypto as crypto
                ready = self.scope.native_call(reader.ready_scsi, path, storage_contract.connection_mapping(ci))
                reader.validate_scsi_ready(ready)
                if ready['source']['path'] != path:
                    common.conflict()
                publication = self.scope.native_call(crypto.prepare_scsi_link, ready)
                link = brick_utils._symlink_name_from_device_path(path)
                if (brick_utils._device_path_from_symlink(link) != path or
                        publication['path'] != link or publication['source']['target'] != ready['source']['resolved'] or
                        publication['device'] != ready['source']['device']):
                    common.conflict()
                self._scsi_new = dict(raw=path, ready=copy.deepcopy(ready), publication=copy.deepcopy(publication))
                path = link
            ci['data']['device_path'] = path
            if 'multipath_id' in selected['data']:
                identity = selected['data']['multipath_id']
                if not isinstance(identity, str) or not 0 < len(identity) <= 255:
                    common.conflict()
                ci['data']['multipath_id'] = identity
            permit.realized = [copy.deepcopy(ci)]
            ordinary_nvme_crypto.attach(self.native, self.context, self.instance, ci, encryption, permit)
        else:
            if ci['data'].get('encrypted') is True:
                import stat
                from os_brick import utils as brick_utils
                from nova.privsep import ordinary_nvme_header as reader
                from nova.privsep import ordinary_nvme_crypto as crypto
                link = ci['data']['device_path']
                raw = brick_utils._device_path_from_symlink(link)
                if raw == link or brick_utils._symlink_name_from_device_path(raw) != link:
                    common.conflict()
                ready = self.scope.native_call(reader.ready_scsi, raw, storage_contract.connection_mapping(ci))
                reader.validate_scsi_ready(ready)
                publication = self.scope.native_call(crypto.paths_scsi, link, [posixpath.basename(link)])['source']
                if (ready['source']['path'] != raw or publication['path'] != link or
                        publication['source'] is None or not stat.S_ISLNK(publication['source']['mode'])):
                    common.conflict()
                raw_link = (publication['source']['target'] == ready['source']['resolved'] and
                            publication['device'] == ready['source']['device'])
                self._scsi_old = dict(ci=copy.deepcopy(ci), grant=copy.deepcopy(self.scope.grant),
                    ready=copy.deepcopy(ready), link=copy.deepcopy(publication), raw_link=raw_link,
                    closed=None, unlink_started=False)
            ordinary_nvme_crypto.detach(self.native, self.context, self.instance, ci, encryption, permit)
            if ci['data'].get('encrypted') is True and not self._scsi_old['raw_link'] and self._scsi_old['closed'] is None:
                common.conflict()
            if self.native._should_disconnect_target(self.context, self.instance,
                    ci.get('multiattach', False), backend, self.before['volume_id']):
                self.scope.native_call(backend.disconnect_volume, ci, self.instance, force=False)
        self.scope.check_native()

    def _rbd_call(self, action):
        """Fixed network driver half, with independently tracked upper secret."""
        from nova.virt.libvirt import ordinary_nvme_crypto
        from nova.virt.libvirt.volume import net
        self._owner()
        if action not in ('connect', 'disconnect'):
            common.conflict()
        ci = self.new if action == 'connect' else self.old
        encryption = self.new_encryption if action == 'connect' else self.old_encryption
        permit = self.scope._ordinary_nvme_permit
        permit.check(self.driver._host, self.instance, ci, action)
        if ci['driver_volume_type'] != 'rbd':
            common.conflict()
        # The RBD volume driver's connect/disconnect are the fixed inherited
        # no-op bodies. Keep their ordinary dispatch and upper crypto separate;
        # never call the normal driver's untracked rollback path.
        backend = net.LibvirtNetVolumeDriver(self.driver._host)
        self.native.volume_drivers['rbd'] = backend
        if action == 'connect':
            self.scope.native_call(backend.connect_volume, ci, self.instance)
            ordinary_nvme_crypto.attach(self.native, self.context, self.instance, ci, encryption, permit)
        else:
            ordinary_nvme_crypto.detach(self.native, self.context, self.instance, ci, encryption, permit)
            if self.native._should_disconnect_target(self.context, self.instance,
                    ci.get('multiattach', False), backend, self.before['volume_id']):
                self.scope.native_call(backend.disconnect_volume, ci, self.instance, force=False)
        self.scope.check_native()

    def switch_guest(self):
        """Copy and pivot this target; uncertainty never restores config."""
        from nova.compute import power_state
        from nova.virt.libvirt import blockinfo, ordinary_swap_xml
        from nova.virt.libvirt import mutation_native
        import nova.conf
        try:
            self._owner()
            if (not self._connected or self._switch_started or self.finished or
                    getattr(self.instance, '_ordinary_nvme_invocation', None) is not self.scope):
                common.conflict()
            self.scope.check_native()
            self._switch_started = True
            owned_host = mutation_native.OwnedHost(self.scope, self.driver._host)
            guest = owned_host.get_guest(self.instance)
            if guest.uuid != self.instance.uuid or guest.get_power_state(owned_host) not in (
                    power_state.RUNNING, power_state.PAUSED):
                common.conflict()
            target = self.arguments['mountpoint'][5:]
            before = dict(config=guest.get_xml_desc(dump_inactive=True), live=guest.get_xml_desc())
            bus = blockinfo.get_disk_bus_for_disk_dev(nova.conf.CONF.libvirt.virt_type, target)
            old_conf = self.scope.native_call(self.native._get_volume_config, self.instance, self.old,
                dict(dev=target, bus=bus, type='disk'))
            conf = self.scope.native_call(self.native._get_volume_config, self.instance, self.new,
                dict(dev=target, bus=bus, type='disk'))
            if conf.volume_encryption is not None or old_conf.volume_encryption is not None:
                raise exception.DeviceMutationUnsupported()
            if self._nfs is not None:
                self._nfs.bind_guest(before)
            proof = ordinary_swap_xml.Proof(self.instance.uuid, target, before,
                old_conf.to_xml(), conf.to_xml(),
                old_nfs=self._nfs.graph('old') if self._nfs else None,
                new_nfs=self._nfs.graph('new') if self._nfs else None)
            candidate = self.record['action_receipts']['ordinary_nvme_swap'].get('metadata_refresh')
            if candidate is not None:
                from nova.compute import ordinary_swap_metadata
                # Original owner OVO read, outside native workers/STATE locks.
                # Publication selected this exact current entry; missing or
                # changed metadata cannot downgrade the sealed candidate.
                self._owner()
                self.scope.check_native()
                current = objects.Instance.get_by_uuid(self.context, self.instance.uuid,
                    expected_attrs=['device_metadata'])
                self._owner()
                self.scope.check_native()
                if current.host != self.guard.host or current.project_id != self.instance.project_id:
                    common.conflict()
                save_id = self.before['volume_id'] if self.arguments['is_cinder_migration'] else self.new_volume['id']
                self._metadata_refresh = ordinary_swap_metadata.corroborate(candidate,
                    self.before, before, common.metadata_value(current.device_metadata.obj_to_primitive()
                        if current.device_metadata is not None else None), save_id)
            self._frontend_serial = proof.serial
            dev = guest.get_block_device(target)
            if dev.get_job_info() is not None:
                common.conflict()
            if not guest.has_persistent_configuration():
                common.conflict()
            managed_save = guest._domain.hasManagedSaveImage(0)
            if type(managed_save) is not int or managed_save != 0:
                common.conflict()
            # TRANSIENT_JOB permits this copy on the persistent guest without
            # undefine's unrelated NVRAM/managed-save/autostart effects.
            dev.copy(conf.to_xml(), reuse_ext=True, transient=True)
            deadline = time.monotonic() + nova.conf.CONF.long_rpc_timeout
            while True:
                self.scope.check_native()
                if time.monotonic() >= deadline:
                    common.conflict()
                ready = proof.ready(guest.get_xml_desc(), dev.get_job_info())
                if time.monotonic() >= deadline:
                    common.conflict()
                if ready:
                    break
                time.sleep(min(.5, max(0, deadline - time.monotonic())))
            if self._nfs is not None:
                self._nfs.check()
            dev.abort_job(pivot=True)
            if dev.get_job_info() is not None:
                common.conflict()
            # A missing job alone does not identify the pivoted target.
            proof.verify(dict(live=guest.get_xml_desc()))
            if self.arguments['resize_to']:
                nfs_resize = self._nfs is not None and self._nfs.graph('new') is not None
                if nfs_resize:
                    self._nfs.begin_resize()
                dev.resize(self.arguments['resize_to'] * 1024 ** 3)
                if nfs_resize:
                    self._nfs.confirm_resize()
            live = guest.get_xml_desc()
            # Before redefining, prove the settled live target, not job absence.
            proof.verify(dict(live=live))
            if self._nfs is not None:
                self._nfs.check()
            owned_host.write_instance_config(live)
            after = dict(config=guest.get_xml_desc(dump_inactive=True), live=guest.get_xml_desc())
            self._switch = proof.verify(after)
            self.scope.check_native()
            self._switched = True
        except BaseException:
            if self.scope is not None:
                self.scope.mark_incomplete()
            raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def disconnect_old(self):
        """Remove only the old role after the positive Guest switch."""
        try:
            self._owner()
            if not self._switched or self._disconnect_started or self.finished:
                common.conflict()
            self.scope.check_native()
            self._disconnect_started = True
            if self._nfs is not None:
                self._nfs.check()
            # Other protocols are wired through their qualified private
            # adapters separately; never fall back to an untracked helper.
            if self.old['driver_volume_type'] == 'nfs':
                self._nfs.retain_old()
            elif self.old['driver_volume_type'] == 'rbd':
                self._rbd_call('disconnect')
            elif self.old['driver_volume_type'] == 'nvmeof':
                self.native._disconnect_volume(self.context, self.old, self.instance,
                                                encryption=self.old_encryption)
            elif self.old['driver_volume_type'] in ('fibre_channel', 'iscsi'):
                self._scsi_call('disconnect')
            else:
                raise exception.DeviceMutationUnsupported()
            self.scope.check_native()
            self._disconnected = True
        except BaseException:
            self.scope.mark_incomplete()
            raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def complete(self):
        """Settle fixed Cinder calls, then one atomic BDM/receipt write."""
        from oslo_serialization import jsonutils
        try:
            self._owner()
            if not self._disconnected or self._complete_started or self.finished:
                common.conflict()
            self.scope.check_native()
            candidate = self.record['action_receipts']['ordinary_nvme_swap'].get('metadata_refresh')
            if candidate is not None and self._metadata_refresh is None:
                common.conflict()
            self._complete_started = True
            if self._nfs is not None:
                self._nfs.check()
            selected = self.record['request']['consumer']
            old_id, new_id = selected['old_volume_id'], selected['new_volume_id']
            new_attachment = self.arguments['new_attachment_id']
            old_attachment = self.record['action_receipts']['ordinary_nvme_swap']['old_attachment_id']
            if new_attachment is not None:
                self.scope.native_call(self.volume_api.attachment_complete_once, self.context, new_attachment)
            if old_attachment is None:
                self.scope.native_call(self.volume_api.terminate_connection_once,
                    self.context, old_id, self.connector)
            else:
                self.scope.native_call(self.volume_api.attachment_delete_once, self.context, old_attachment)
            save_id = old_id if self.arguments['is_cinder_migration'] else new_id
            if old_attachment is None or self.arguments['is_cinder_migration']:
                response = self.scope.native_call(self.volume_api.migrate_volume_completion_once,
                    self.context, old_id, new_id, error=False)
                if not isinstance(response, dict) or response.get('save_volume_id') != save_id:
                    common.conflict()
            nfs_output = self._nfs.output() if self._nfs is not None else None
            output = dict(version=3, completed=True, disposition='swapped',
                old_protocol=self.old['driver_volume_type'], new_protocol=self.new['driver_volume_type'],
                save_volume_id=save_id, nfs=nfs_output,
                frontend=dict(version=1, instance_uuid=self.instance.uuid, bdm_uuid=self.before['uuid'],
                    volume_id=save_id, attachment_id=new_attachment or old_attachment,
                    target=self.arguments['mountpoint'], serial=self._frontend_serial))
            if candidate is not None:
                output.update(version=4, metadata_refresh=copy.deepcopy(self._metadata_refresh))
            contract.validate_output(self.record, output)
            staged = copy.deepcopy(self.new)
            staged['serial'] = staged['volume_id'] = staged['data']['volume_id'] = save_id
            with self.scope._lock:
                if self.scope._workers != 1 or self.scope._uncertain:
                    common.conflict()
                self.scope._workers, self.scope._settled = 0, True
            self.scope.require_settled()
            saved = objects.InstanceDeviceMutation.ordinary_nvme_swap_save(
                self.guard.reader.context, self.record['id'], self.guard.host, self.guard.reader.cell_uuid,
                selected, self.record['revision'], device_mutation.owner(self.record),
                self.scope.grant, self.before, output, staged)
            if self._nfs is not None:
                self._nfs.advance(saved, output)
            runtime.STATE.acknowledge(self.guard.host, saved, self.scope, output)
            self.record, self.finished = saved, True
            # The caller object reflects success only after the exact ACK.
            self.new = staged
            self.bdm.update(dict(connection_info=jsonutils.dumps(staged), volume_id=save_id,
                source_type='volume', destination_type='volume', snapshot_id=None, no_device=False))
            if new_attachment is not None:
                self.bdm.attachment_id = new_attachment
            if self.arguments['resize_to']:
                self.bdm.volume_size = self.arguments['resize_to']
            self.bdm.obj_reset_changes()
            return copy.deepcopy(staged)
        except BaseException:
            self.scope.mark_incomplete()
            raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def finish(self, output):
        self._owner()
        if self.finished or not self._discovered:
            common.conflict()
        contract.validate_output(self.record, output)
        with self.scope._lock:
            if self.scope._workers != 1 or self.scope._uncertain:
                common.conflict()
            self.scope._workers, self.scope._settled = 0, True
        self.scope.require_settled()
        self.record = objects.InstanceDeviceMutation.ordinary_nvme_swap_transition(
            self.guard.reader.context, self.record['id'], self.guard.host, self.guard.reader.cell_uuid,
            self.record['request']['consumer'], self.record['revision'], device_mutation.owner(self.record),
            self.scope.grant, self.before, output)
        runtime.STATE.acknowledge(self.guard.host, self.record, self.scope, output)
        self.finished = True

    def __exit__(self, exc_type, error, traceback):
        try:
            self._owner()
            if self.finished:
                return False  # Released non-NVMe continuation keeps normal errors.
            if self.scope is not None:
                self.scope.mark_incomplete()
                with self.scope._lock:
                    if self.scope._workers:
                        self.scope._workers -= 1
            self._unknown()
            raise exception.OrdinaryNVMeConsumerIncomplete() from None
        finally:
            if getattr(self.instance, '_ordinary_nvme_invocation', None) is self.scope:
                del self.instance._ordinary_nvme_invocation
            self._gate.close()
