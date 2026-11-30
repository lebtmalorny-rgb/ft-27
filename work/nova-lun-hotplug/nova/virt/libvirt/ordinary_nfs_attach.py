# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""NFS file realization under the original scoped incoming attachment."""
import contextlib
import copy
import posixpath

from nova import exception
from nova.compute import ceph_directory_contract as directory
from nova.compute import device_mutation_contract as common
from nova.compute import lun_startup
from nova.privsep import ordinary_nfs_graph as native
from nova.virt.libvirt.volume import mount, nfs


def _guest_reference(guest, ref, graph):
    from nova.virt.libvirt import ordinary_swap_xml as xml
    if guest.uuid != ref['instance_uuid'] or not guest.has_persistent_configuration():
        common.conflict()
    snapshots = []
    for inactive in (True, False):
        value = guest.get_xml_desc(dump_inactive=inactive)
        root = xml._parse(value)
        if root.tag != 'domain' or xml._single(root, 'uuid', True).text != ref['instance_uuid']:
            common.conflict()
        disk = xml._disk(root, ref['target'][5:])
        if (disk.get('type') != 'file' or disk.get('device') != ref['device'] or
                xml._single(disk, 'source', True).get('file') != ref['source'] or
                xml._single(disk, 'target', True).get('bus') != ref['bus'] or
                xml._single(disk, 'driver', True).get('type') != ref['format'] or
                disk.findtext('serial') != ref['serial'] or
                (xml._single(disk, 'readonly') is not None) != ref['readonly'] or
                disk.find('encryption') is not None or disk.find('mirror') is not None):
            common.conflict()
        xml._indices(root)
        xml._source(xml._nfs_disk(disk, graph))
        snapshots.append(value)
    return snapshots


def restore(slot, guest):
    """Fresh readonly association; historical mount/file IDs grant nothing."""
    from nova.compute import ordinary_nfs_attach as contract
    contract.slot(slot)
    ref = slot['reference']
    expected = {key: slot['resource']['mount'][key] for key in ('mountpoint', 'fstype', 'export')}
    before = native.observe_swap(ref['source'], ref['format'], expected)
    native.validate_swap(before, ref['source'], ref['format'], expected)
    snapshots = _guest_reference(guest, ref, before['graph'])
    current = native.observe_swap(ref['source'], ref['format'], expected)
    native.validate_swap(current, ref['source'], ref['format'], expected)
    if (native.stable(current['graph']) != native.stable(before['graph']) or
            current['policy'] != before['policy'] or _guest_reference(guest, ref, current['graph']) != snapshots):
        common.conflict()
    return copy.deepcopy(current)


class _Result(dict):
    def __init__(self, mounted):
        super().__init__(path=mounted.path)
        self.mounted = mounted
        self.scope = mounted.call.scope
        self.discovery = copy.deepcopy(mounted.call._discovery_connection)


def connected_path(call, backend, ci, result):
    from nova.virt.libvirt.ordinary_scoped_attach import ScopedCall
    if (type(call) is not ScopedCall or type(backend) is not _Driver or backend.call is not call or
            type(result) is not _Result or result.scope is not call.scope or
            result.mounted is not getattr(call, '_nfs_mounted', None) or
            type(result.mounted) is not Mounted or result.mounted.call is not call or
            not result.mounted.done or result.mounted.backend is not backend or
            ci is not call.connection or result.discovery != call._discovery_connection or
            dict(result) != dict(path=result.mounted.path)):
        common.conflict()
    return result.mounted.path


def volume_driver(host, call, ci):
    from nova.virt.libvirt.ordinary_scoped_attach import require_driver
    call._continuation_record()
    if (ci is not call.connection or ci['driver_volume_type'] != 'nfs' or
            host is not require_driver(call.scope).owned_host):
        common.conflict()
    backend = getattr(call, '_volume_backend', None)
    if backend is None:
        if not getattr(call, '_connecting', False) or not getattr(call, '_nfs_plaintext', False):
            common.conflict()
        backend = _Driver(host, call)
        call._volume_backend = backend
    if type(backend) is not _Driver or backend.call is not call or backend.host is not host:
        common.conflict()
    return backend


class _Driver(nfs.LibvirtNFSVolumeDriver):
    def __init__(self, host, call):
        super().__init__(host)
        self.call = call

    def connect_volume(self, ci, instance, mutation_scope=None):
        call = self.call
        try:
            call._continuation_record()
            if (type(self) is not _Driver or call._volume_backend is not self or
                    ci is not call.connection or instance is not call.instance or mutation_scope is not None or
                    not call._connecting or getattr(call, '_nfs_mounted', None) is not None):
                common.conflict()
            mounted = Mounted(call, self)
            call._nfs_mounted = mounted
            result = mounted.connect()
            call._lower_result, call._lower_result_snapshot = result, copy.deepcopy(dict(result))
            ci['data']['device_path'] = result['path']
            return result
        except BaseException:
            call._failed()

    def get_config(self, ci, disk_info):
        from nova.virt.libvirt.ordinary_scoped_attach import ConfigHost
        self.call._continuation_record()
        if ci is not self.call.connection or not getattr(self.call, '_connect_complete', False):
            common.conflict()
        return nfs.LibvirtNFSVolumeDriver(ConfigHost(self.call)).get_config(ci, disk_info)

    def disconnect_volume(self, *args, **kwargs):
        common.conflict()

    def extend_volume(self, *args, **kwargs):
        common.conflict()


class Mounted:
    """One private mount/file result; no registry adoption before final ACK."""
    def __init__(self, call, backend):
        self.call, self.backend, self.manager = call, backend, mount.get_manager()
        self.started = self.done = False

    def _guard(self):
        self.call._continuation_record()
        self._binding()

    def _binding(self):
        from nova.virt.libvirt.ordinary_scoped_attach import require_driver
        call = self.call
        if (type(self) is not Mounted or call._nfs_mounted is not self or
                type(self.backend) is not _Driver or self.backend.call is not call or
                self.backend is not call._volume_backend or
                self.backend.host is not require_driver(call.scope).owned_host or
                mount.get_manager() is not self.manager or not getattr(call, '_nfs_plaintext', False)):
            common.conflict()

    def _configured(self):
        ci = self.call.connection
        return copy.deepcopy(dict(base=self.backend._get_mount_point_base(),
            configured=nfs.CONF.libvirt.nfs_mount_options, requested=ci['data'].get('options'),
            argv=self.backend._mount_options(ci)))

    @staticmethod
    def _point(point):
        return copy.deepcopy((point.identity, point.references, point.attachments,
                              point.observations, point.correlations, point.nfs_swaps))

    @contextlib.contextmanager
    def _hold(self):
        self._guard()
        call = self.call
        with lun_startup.mount_gate(call.guard.host):
            self.manager.bind_reservations(call.context, call.guard.host)
            self.manager.refresh_reservations(call.guard.host, self.mountpoint, call.record, incoming=call)
            with self.manager.get_state() as state:
                if getattr(self, 'state', state) is not state:
                    common.conflict()
                yield state

    def connect(self):
        self._guard()
        if self.started:
            common.conflict()
        self.started = True
        ci = self.call.connection
        native.filename(ci['data']['name'])
        self.path = self.backend._get_device_path(ci)
        directory.path(self.path)
        self.mountpoint = posixpath.dirname(self.path)
        self.format = ci['data'].get('format', 'raw')
        if self.format not in ('raw', 'qcow2') or ci['data'].get('device_path') not in (None, self.path):
            common.conflict()
        self.configured = self._configured()
        with self._hold() as self.state:
            if self.state.pending_mounts.get(self.mountpoint):
                common.conflict()
            self.point = self.state.mountpoints[self.mountpoint]
            self.mounted = self.call.scope.native_call(mount.read_mount, self.mountpoint)
            with self.point.lock:
                if self.point.identity not in (None, self.mounted):
                    common.conflict()
                self.before = self._point(self.point)
            if self.mounted is None:
                self.observed, self.mounted = self._create()
            else:
                if self.mounted['fstype'] not in ('nfs', 'nfs4') or self.mounted['export'] != ci['data']['export']:
                    common.conflict()
                self.observed = self.call.scope.native_call(native.observe_swap, self.path, self.format, self.mounted)
            native.validate_swap(self.observed, self.path, self.format, self.mounted)
            if len(self.observed['graph']['nodes']) != 1:
                raise exception.DeviceMutationUnsupported()
            self._check()
            self.done = True
            return _Result(self)

    def _create(self):
        """Realize this original attach's fixed recipe once; never compensate."""
        from nova.privsep import ordinary_nfs_create as creation
        call, ci = self.call, self.call.connection
        with self.point.lock:
            point = self.point
            if (point.identity is not None or point.references or point.attachments or
                    point.observations or point.correlations or point.nfs_swaps):
                common.conflict()
        caller = call.scope.native_call(creation.caller_namespace)
        worker = call.scope.native_call(creation.capture_context)
        creation.validate_context(worker)
        if caller != dict(boot_id=worker['directory']['boot_id'], namespace=worker['directory']['namespace'],
                          network_namespace=worker['network_namespace']):
            common.conflict()
        plan = call.scope.native_call(creation.inspect_create, self.configured['base'],
            ci['data']['export'], self.configured['argv'], ci['data']['name'], self.format, worker)
        creation.validate_plan(plan)
        if (plan['context'] != worker or plan['recipe']['base'] != self.configured['base'] or
                plan['recipe']['path'] != self.mountpoint or plan['filename'] != ci['data']['name'] or
                plan['format'] != self.format or plan['policy'] != creation.policy(ci['data']['export'], self.configured['argv'])):
            common.conflict()

        def check():
            self._check_state()
            if call.scope.native_call(creation.caller_namespace) != caller:
                common.conflict()

        confirmed = []
        check()
        for index in range(len(plan['recipe']['missing'])):
            output = call.scope.native_call(creation.mkdir_owned, plan, index, confirmed)
            directory.result(plan['recipe'], index, output)
            confirmed.append(copy.deepcopy(output))
            check()
        directory.ready(plan['recipe'], confirmed)
        check()
        output = call.scope.native_call(creation.mount_owned, plan, confirmed)
        creation.validate_result(plan, output)
        check()
        observed = copy.deepcopy(output['observed'])
        return observed, {key: observed['policy']['mount'][key] for key in ('mountpoint', 'fstype', 'export')}

    def _check_state(self):
        self._guard()
        self._registry()

    def _registry(self):
        if self._configured() != self.configured or self.state.pending_mounts.get(self.mountpoint):
            common.conflict()
        with self.manager.cond:
            if (self.manager.state is not self.state or
                    self.state.mountpoints.get(self.mountpoint) is not self.point):
                common.conflict()
        with self.point.lock:
            if self._point(self.point) != self.before:
                common.conflict()

    def _check(self):
        self._check_state()
        if self.call.scope.native_call(mount.read_mount, self.mountpoint) != self.mounted:
            common.conflict()
        current = self.call.scope.native_call(native.observe_swap, self.path, self.format, self.mounted)
        native.validate_swap(current, self.path, self.format, self.mounted)
        if (native.stable(current['graph']) != native.stable(self.observed['graph']) or
                current['policy'] != self.observed['policy']):
            common.conflict()

    def check(self):
        if not self.done:
            common.conflict()
        with self._hold():
            self._check()

    def _final_guard(self):
        from nova.compute import ordinary_md_runtime, ordinary_scoped_attach
        call = self.call
        record = ordinary_md_runtime.STATE.check_scoped_mount_settled(call.guard.host, call)
        self._binding()
        if (not self.done or call.scope._device is not call.bdm or
                call.connection != call._realized_connection or
                call._lower_result != call._lower_result_snapshot or
                connected_path(call, self.backend, call.connection, call._lower_result) != self.path):
            common.conflict()
        ordinary_scoped_attach.realized(record, call._discovery_connection, call.connection)
        call._current_binding(record)
        return record

    def finalize(self):
        """Readonly final witness on the original settled owner thread."""
        from nova.compute import ordinary_nfs_attach as contract
        self._final_guard()
        if getattr(self, 'final_started', False):
            common.conflict()
        self.final_started = True
        call = self.call
        with lun_startup.mount_gate(call.guard.host), self.manager.get_state() as state:
            if state is not self.state:
                common.conflict()
            self._registry()
            # No worker/mutation entry is reopened after helper settlement.
            # These two fixed leaves are read-only; the original local entry
            # remains held through confirm, finish and registry publication.
            if mount.read_mount(self.mountpoint) != self.mounted:
                common.conflict()
            self._final_guard()
            observed = native.observe_swap(self.path, self.format, self.mounted)
            native.validate_swap(observed, self.path, self.format, self.mounted)
            if (native.stable(observed['graph']) != native.stable(self.observed['graph']) or
                    observed['policy'] != self.observed['policy']):
                common.conflict()
            self._final_guard(); self._registry()
            disk = call._guest_proof.expected
            ref = dict(version=1, kind=contract.KIND, host=call.guard.host,
                instance_uuid=call.instance.uuid, bdm_uuid=call.before['uuid'],
                volume_id=call.before['volume_id'], attachment_id=call.before['attachment_id'],
                target=call.before['device_name'], serial=disk.findtext('serial'), source=self.path,
                export=call.connection['data']['export'], format=self.format,
                bus=disk.find('target').get('bus'), device=disk.get('device'), readonly=disk.find('readonly') is not None)
            value = dict(reference=ref, outcome='mounted', resource=dict(
                mount=copy.deepcopy(observed['graph']['mount']), file=copy.deepcopy(observed['graph']['nodes'][0]['file'])))
            contract.slot(value)
            if not contract.matches_binding(ref, call._current_binding(call.record)):
                common.conflict()
            self.final_output, self.final_observed = copy.deepcopy(value), copy.deepcopy(observed)

    def publish(self, finished):
        from nova.compute import ordinary_scoped_attach
        record = self._final_guard()
        ordinary_scoped_attach.finished_reply(record, finished)
        if (getattr(self, 'published', False) or
                common.output(record, self.call.scope._phase)['ordinary_nfs_mount'] != self.final_output):
            common.conflict()
        ref = self.final_output['reference']
        reference = mount.runtime_reference(ref)
        key = mount.reference_key(reference)
        own = (ref['instance_uuid'], ref['source'], ref['target'][5:], ref['serial'], ref['bus'], ref['device'], ref['format'])
        with lun_startup.mount_gate(self.call.guard.host), self.manager.cond:
            with self.point.lock:
                if (self.manager.state is not self.state or self.state.mountpoints.get(self.mountpoint) is not self.point or
                        self._configured() != self.configured or self.state.pending_mounts.get(self.mountpoint) or
                        self._point(self.point) != self.before or own in self.point.observations or key in self.point.references):
                    common.conflict()
                self.point.observations[own] = 1
                self.point.add_reference(ref)
                self.point.identity = copy.deepcopy(self.mounted)
                self.point.nfs_swaps[key] = copy.deepcopy(self.final_observed)
                self.manager.owned_mounts[self.mountpoint] = self.point
                self.published = True
