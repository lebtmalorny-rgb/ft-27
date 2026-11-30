# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Private current mounted NFS swap bindings, never replay authority."""
import copy
import posixpath

from nova import exception

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_nfs_swap as contract
from nova.privsep import ordinary_nfs_graph as native
from nova.privsep import ordinary_local_file as local
from nova.virt.libvirt import ordinary_cdrom as cdrom
from nova.virt.libvirt import ordinary_local_xml as local_xml
from nova.virt.libvirt import ordinary_swap_xml as xml


def _guest(guest, ref, graph):
    if guest.uuid != ref['instance_uuid']:
        common.conflict()
    snapshots = []
    for inactive in (True, False):
        value = guest.get_xml_desc(dump_inactive=inactive)
        root = xml._parse(value)
        if root.tag != 'domain' or xml._single(root, 'uuid', True).text != ref['instance_uuid']:
            common.conflict()
        disk = xml._disk(root, ref['target'][5:])
        source = xml._single(disk, 'source', True)
        driver = xml._single(disk, 'driver', True)
        serial = xml._single(disk, 'serial')
        if (disk.get('type') != 'file' or disk.get('device') != 'disk' or
                source.get('file') != ref['source'] or driver.get('type') != ref['format'] or
                (serial.text if serial is not None else None) != ref['serial'] or
                disk.find('encryption') is not None or disk.find('mirror') is not None):
            common.conflict()
        xml._indices(root)
        xml._source(xml._nfs_disk(disk, graph))
        snapshots.append(value)
    return snapshots


def restore(slot, guest):
    common.exact(slot, ('reference', 'resource', 'outcome'))
    ref = slot['reference']
    contract.reference(ref); contract.resource(slot['resource'], ref)
    if slot['outcome'] != 'mounted':
        common.conflict()
    expected = {k: slot['resource']['mount'][k] for k in ('mountpoint', 'fstype', 'export')}
    first = native.observe_swap(ref['source'], ref['format'], expected)
    native.validate_swap(first, ref['source'], ref['format'], expected)
    before = _guest(guest, ref, first['graph'])
    current = native.observe_swap(ref['source'], ref['format'], expected)
    native.validate_swap(current, ref['source'], ref['format'], expected)
    if (native.stable(first['graph']) != native.stable(current['graph']) or
            first['policy'] != current['policy'] or _guest(guest, ref, current['graph']) != before):
        common.conflict()
    # Historical mount/file IDs are never substituted for this fresh binding.
    return copy.deepcopy(current)


def current_users(host, instance_uuid, selected_target, slot, released, scope=None):
    """Same bounded NFS graph inventory for swap and selected-ref detach."""
    def read(function, *args, **kwargs):
        return (scope.native_call(function, *args, **kwargs) if scope is not None
                else function(*args, **kwargs))
    guests = read(host.list_guests, only_running=False)
    if len(guests) > 4096 or len({g.uuid for g in guests}) != len(guests):
        common.conflict()
    result, local_files = {}, {}
    old_nodes = {(n['file']['dev'], n['file']['ino']) for n in slot['observed']['graph']['nodes']}
    old_paths = {posixpath.join(slot['mounted']['mountpoint'], n['name']) for n in slot['observed']['graph']['nodes']}
    for guest in guests:
        scoped, local_scoped = [], []
        for inactive in (True, False):
            root = xml._parse(read(guest.get_xml_desc, dump_inactive=inactive))
            if xml._single(root, 'uuid', True).text != guest.uuid:
                common.conflict()
            entries, local_entries = {}, {}
            for filesystem in root.findall('./devices/filesystem'):
                source = xml._single(filesystem, 'source', True)
                for attribute in ('dir', 'file'):
                    path = source.get(attribute)
                    point = slot['mounted']['mountpoint']
                    if path is not None and (path.rstrip('/') == point or path.startswith(point + '/')):
                        # Disk observations do not account for a filesystem
                        # consumer. No retained-user or last-user grant follows.
                        common.conflict()
            for disk in root.findall('./devices/disk'):
                source = xml._single(disk, 'source')
                media = cdrom.inspect(disk) if disk.get('device') == 'cdrom' else None
                if media is not None:
                    xml._indices(root)
                    if media['source'] is None:
                        key = (guest.uuid, None, media['target']['dev'], None,
                               media['target']['bus'], 'cdrom', 'raw')
                        if key in local_entries:
                            common.conflict()
                        local_entries[key] = dict(cdrom=media)
                        continue
                if source is None:
                    continue
                target = xml._single(disk, 'target', True)
                driver = xml._single(disk, 'driver', True)
                serial = xml._single(disk, 'serial')
                path = source.get('file')
                if released and any(node.get('file') in old_paths for node in disk.findall('.//source')):
                    common.conflict()
                if disk.get('type') != 'file' or posixpath.dirname(path or '') != slot['mounted']['mountpoint']:
                    if any(node.get('file') in old_paths for node in disk.findall('.//source')):
                        common.conflict()
                    if disk.get('type') == 'file':
                        if (disk.get('device') not in ('disk', 'cdrom') or
                                any(disk.find(tag) is not None for tag in ('mirror', 'dataStore'))):
                            raise exception.DeviceMutationUnsupported()
                        xml._indices(root)
                        key = (guest.uuid, path, target.get('dev'), serial.text if serial is not None else None,
                               target.get('bus'), disk.get('device'), driver.get('type'))
                        encrypted = sorted(local_xml.encryption(disk))
                        observed = read(local.observe, path, driver.get('type'), encrypted)
                        local.validate(observed, path, driver.get('type'), encrypted)
                        semantic = local_xml.source(disk, observed)
                        identities = [item['node']['file'] for item in observed['nodes']]
                        if (key in local_entries or any(
                                file_id['mount_id'] == slot['observed']['graph']['mount']['id'] or
                                (file_id['dev'], file_id['ino']) in old_nodes for file_id in identities)):
                            common.conflict()
                        local_entries[key] = dict(observed=local.stable(observed), source=semantic)
                        if media is not None:
                            local_entries[key]['cdrom'] = media
                    elif driver.get('type') != 'raw' or disk.find('backingStore') is not None and len(disk.find('backingStore')):
                        raise exception.DeviceMutationUnsupported()
                    continue
                if disk.get('device') != 'disk' or disk.find('encryption') is not None or disk.find('mirror') is not None:
                    common.conflict()
                key = (guest.uuid, path, target.get('dev'), serial.text if serial is not None else None,
                       target.get('bus'), disk.get('device'), driver.get('type'))
                own = (guest.uuid == instance_uuid and path == slot['path'] and target.get('dev') == selected_target[5:])
                if key in entries or released and own:
                    common.conflict()
                observed = read(native.observe_swap, path, driver.get('type'), slot['mounted'])
                native.validate_swap(observed, path, driver.get('type'), slot['mounted'])
                if observed['policy'] != slot['observed']['policy']:
                    common.conflict()
                xml._indices(root); xml._source(xml._nfs_disk(disk, observed['graph']))
                if not own and old_nodes & {(n['file']['dev'], n['file']['ino']) for n in observed['graph']['nodes']}:
                    common.conflict()
                entries[key] = observed
            scoped.append(entries)
            local_scoped.append(local_entries)
        if set(scoped[0]) != set(scoped[1]) or any(
                native.stable(scoped[0][key]['graph']) != native.stable(scoped[1][key]['graph']) or
                scoped[0][key]['policy'] != scoped[1][key]['policy'] for key in scoped[0]):
            common.conflict()
        if local_scoped[0] != local_scoped[1]:
            common.conflict()
        local_files.update(local_scoped[1])
        result.update(scoped[1])
    # Local disks are exclusion evidence, never NFS users or mount references.
    # Bind once in this private operation and reobserve before each effect/ACK.
    if 'local_files' in slot and slot['local_files'] != local_files:
        common.conflict()
    slot['local_files'] = copy.deepcopy(local_files)
    return result


class Mounted:
    """The mounted NFS half of one private swap; no mount/umount fallback."""
    def __init__(self, call):
        import posixpath
        from nova import exception
        from nova.virt.libvirt.volume import mount, nfs
        self.call, self.manager = call, mount.get_manager()
        self.slots, self.serial = {}, None
        backend = nfs.LibvirtNFSVolumeDriver(call.driver._host)
        call.native.volume_drivers['nfs'] = backend
        for side, ci, encryption in (('old', call.old, call.old_encryption), ('new', call.new, call.new_encryption)):
            if ci['driver_volume_type'] != 'nfs':
                continue
            if encryption or ci['data'].get('encrypted'):
                raise exception.DeviceMutationUnsupported()
            native.filename(ci['data']['name'])
            path = backend._get_device_path(ci)
            if ci['data'].get('device_path') not in (None, path):
                common.conflict()
            configured = self._configured(backend, ci)
            self.manager.bind_reservations(call.guard.reader.context, call.guard.host)
            self.manager.refresh_reservations(call.guard.host, posixpath.dirname(path), call.record, invocation=call.scope)
            if not hasattr(self, 'state'):
                self.state = call._gate.enter_context(self.manager.get_state())
            if self.state.pending_mounts.get(posixpath.dirname(path)):
                common.conflict()
            mounted = call.scope.native_call(mount.read_mount, posixpath.dirname(path))
            if mounted is None and side == 'new':
                observed, mounted = self._create(backend, ci, path, configured)
            else:
                if (mounted is None or mounted['fstype'] not in ('nfs', 'nfs4') or
                        mounted['export'] != ci['data']['export']):
                    raise exception.DeviceMutationUnsupported()
                observed = call.scope.native_call(native.observe_swap, path, ci['data'].get('format', 'raw'), mounted)
            native.validate_swap(observed, path, ci['data'].get('format', 'raw'), mounted)
            if side == 'new' and len(observed['graph']['nodes']) != 1:
                raise exception.DeviceMutationUnsupported()
            point = self.state.mountpoints[posixpath.dirname(path)]
            with point.lock:
                if point.identity not in (None, mounted):
                    common.conflict()
                saved = self._point(point)
            self.slots[side] = dict(ci=ci, path=path, backend=backend, configured=configured,
                mounted=copy.deepcopy(mounted), observed=observed, point=point, before=saved)
            ci['data']['device_path'] = path
        self.check()
        if 'old' in self.slots:
            from nova.virt.libvirt import mutation_native
            guest = mutation_native.OwnedHost(call.scope, call.driver._host).get_guest(call.instance)
            self.bind_guest(dict(config=guest.get_xml_desc(dump_inactive=True), live=guest.get_xml_desc()))
            slot = self.slots['old']
            slot['users'] = self._users(slot, released=False)
            with slot['point'].lock:
                point = slot['point']
                if (point.observations != {key: 1 for key in slot['users']} or
                        any(pair not in {(key[1].rsplit('/', 1)[1], key[0]) for key in slot['users']} for pair in point.attachments) or
                        set(point.references) - set(point.correlations.values())):
                    common.conflict()
                own = [key for key in slot['users'] if key[0] == call.instance.uuid and key[1] == slot['path'] and
                    key[2] == call.arguments['mountpoint'][5:] and key[3] == self.serial]
                if len(own) != 1:
                    common.conflict()
                slot['own'] = own[0]
                slot['own_reference'] = point.correlations.get(own[0])
                if slot['own_reference'] is not None:
                    reference = point.references[slot['own_reference']]
                    binding = reference['binding']
                    if reference['kind'] == 'ordinary_nfs_swap':
                        if not contract.matches_binding(binding, call.before):
                            common.conflict()
                    elif reference['kind'] == 'ordinary_bdm':
                        if any(call.before.get(key) != value for key, value in binding.items()):
                            common.conflict()
                    else:
                        common.conflict()

            if len(slot['users']) == 1:
                from nova.privsep import ceph_mount_observation as epochs
                from nova.privsep import ordinary_nfs_mount as removal
                epoch = call.scope.native_call(epochs.epoch)
                witness = call.scope.native_call(removal.inspect_remove, slot['observed'])
                removal._validate(witness, slot['observed'])
                if witness['epoch'] != epoch or call.scope.native_call(epochs.epoch) != epoch:
                    common.conflict()
                slot['removal'] = copy.deepcopy(witness)

    def _create(self, backend, ci, path, configured):
        """One fixed new-role chain inside this already-dispatched parent."""
        from nova.compute import ceph_directory_contract as directories
        from nova.privsep import ordinary_nfs_create as creation
        call = self.call
        point = self.state.mountpoints[posixpath.dirname(path)]
        with point.lock:
            before = self._point(point)
            if (point.identity is not None or point.references or point.attachments or
                    point.observations or point.correlations or point.nfs_swaps):
                common.conflict()
        caller = call.scope.native_call(creation.caller_namespace)
        worker = call.scope.native_call(creation.capture_context)
        creation.validate_context(worker)
        expected_caller = dict(boot_id=worker['directory']['boot_id'],
            namespace=worker['directory']['namespace'], network_namespace=worker['network_namespace'])
        if caller != expected_caller:
            common.conflict()
        plan = call.scope.native_call(creation.inspect_create, configured['base'],
            ci['data']['export'], configured['argv'], ci['data']['name'],
            ci['data'].get('format', 'raw'), worker)
        creation.validate_plan(plan)
        if (plan['context'] != worker or plan['recipe']['base'] != configured['base'] or
                plan['recipe']['path'] != posixpath.dirname(path) or
                plan['filename'] != ci['data']['name'] or plan['format'] != ci['data'].get('format', 'raw') or
                plan['policy'] != creation.policy(ci['data']['export'], configured['argv'])):
            common.conflict()
        def check():
            call._owner(); call.scope.check_native()
            if self._configured(backend, ci) != configured:
                common.conflict()
            with self.manager.cond:
                if self.manager.state is not self.state:
                    common.conflict()
            with point.lock:
                if self._point(point) != before:
                    common.conflict()
            if (self.state.pending_mounts.get(posixpath.dirname(path)) or
                    call.scope.native_call(creation.caller_namespace) != caller):
                common.conflict()
        confirmed = []
        check()
        for index in range(len(plan['recipe']['missing'])):
            output = call.scope.native_call(creation.mkdir_owned, plan, index, confirmed)
            directories.result(plan['recipe'], index, output)
            confirmed.append(copy.deepcopy(output))
            check()
        directories.ready(plan['recipe'], confirmed)
        check()
        output = call.scope.native_call(creation.mount_owned, plan, confirmed)
        creation.validate_result(plan, output)
        check()
        observed = copy.deepcopy(output['observed'])
        mounted = {key: observed['policy']['mount'][key] for key in ('mountpoint', 'fstype', 'export')}
        # No registry adoption here: the whole swap owns the exclusion until
        # its exact BDM/receipt ACK and the existing local reference advance.
        return observed, mounted

    @staticmethod
    def _configured(backend, ci):
        from nova.virt.libvirt.volume import nfs
        return copy.deepcopy(dict(base=backend._get_mount_point_base(),
            configured=nfs.CONF.libvirt.nfs_mount_options, requested=ci['data'].get('options'),
            argv=backend._mount_options(ci)))

    @staticmethod
    def _point(point):
        return copy.deepcopy((point.identity, point.references, point.attachments,
                              point.observations, point.correlations, point.nfs_swaps))

    def check(self):
        call = self.call
        call._owner(); call.scope.check_native()
        with self.manager.cond:
            if self.manager.state is not self.state:
                common.conflict()
        for side, slot in self.slots.items():
            if self._configured(slot['backend'], slot['ci']) != slot['configured']:
                common.conflict()
            with slot['point'].lock:
                if self._point(slot['point']) != slot['before']:
                    common.conflict()
            if side == 'old' and slot.get('released'):
                self._remaining(slot)
                if slot['released'] == 'unmounted':
                    from nova.privsep import ceph_mount_observation as epochs
                    from nova.privsep import ordinary_nfs_mount as removal
                    if (call.scope.native_call(epochs.epoch) != slot['removal']['epoch'] or
                            call.scope.native_call(removal.verify_removed, slot['observed'], slot['removal']) != {'outcome': 'unmounted'} or
                            call.scope.native_call(epochs.epoch) != slot['removal']['epoch']):
                        common.conflict()
                continue  # Old file lineage was frozen before Cinder removal.
            observed = call.scope.native_call(native.observe_swap, slot['path'],
                slot['ci']['data'].get('format', 'raw'), slot['mounted'])
            native.validate_swap(observed, slot['path'], slot['ci']['data'].get('format', 'raw'), slot['mounted'])
            if (native.stable(observed['graph']) != native.stable(slot['observed']['graph']) or
                    observed['policy'] != slot['observed']['policy']):
                common.conflict()
            slot['observed'] = observed

    def bind_guest(self, before):
        target = self.call.arguments['mountpoint'][5:]
        serials = []
        for raw in before.values():
            root = xml._parse(raw)
            if xml._single(root, 'uuid', True).text != self.call.instance.uuid:
                common.conflict()
            serial = xml._single(xml._disk(root, target), 'serial')
            serials.append(serial.text if serial is not None else None)
        if len(serials) != 2 or serials[0] != serials[1]:
            common.conflict()
        if getattr(self, 'bound', False) and self.serial != serials[0]:
            common.conflict()
        self.serial = serials[0]
        self.bound = True
        self.check()

    def begin_resize(self):
        """Seal the one new-file size transition after the live pivot proof."""
        call = self.call
        self.check()
        if (not self.bound or 'new' not in self.slots or
                not call._switch_started or call._switched or
                hasattr(self, '_resize')):
            common.conflict()
        size = call.arguments['resize_to'] * 1024 ** 3
        observed = self.slots['new']['observed']
        node = observed['graph']['nodes'][0]
        before = (node['physical_size'] if node['format'] == 'raw' else
                  node['container']['virtual_size'])
        if not 0 < before <= size < 2 ** 63:
            common.conflict()
        self._resize = dict(state='entered', size=size,
                            before=copy.deepcopy(observed))

    def confirm_resize(self):
        call = self.call
        call._owner(); call.scope.check_native()
        transition = getattr(self, '_resize', None)
        if transition is None or transition['state'] != 'entered':
            common.conflict()
        transition['state'] = 'checking'
        slot = self.slots['new']
        current = call.scope.native_call(native.observe_swap, slot['path'],
            slot['ci']['data'].get('format', 'raw'), slot['mounted'])
        native.validate_swap(current, slot['path'],
                             slot['ci']['data'].get('format', 'raw'), slot['mounted'])
        expected = copy.deepcopy(transition['before'])
        node = expected['graph']['nodes'][0]
        if node['format'] == 'raw':
            node['physical_size'] = transition['size']
        else:
            node['container']['virtual_size'] = transition['size']
        if (native.stable(current['graph']) != native.stable(expected['graph']) or
                current['policy'] != expected['policy']):
            common.conflict()
        slot['observed'] = current
        # Recheck both roles and all local/configured evidence. Only the new
        # file's exact owned size transition receives the replacement witness.
        self.check()
        transition['state'] = 'confirmed'

    def _users(self, slot, released):
        return current_users(self.call.driver._host, self.call.instance.uuid,
            self.call.arguments['mountpoint'], slot, released, self.call.scope)

    def _remaining(self, slot):
        actual = self._users(slot, released=True)
        expected = {key: value for key, value in slot['users'].items() if key != slot['own']}
        if (not actual and 'removal' not in slot) or set(actual) != set(expected) or any(
                native.stable(actual[key]['graph']) != native.stable(expected[key]['graph']) or
                actual[key]['policy'] != expected[key]['policy'] for key in actual):
            common.conflict()

    def retain_old(self):
        call = self.call
        call._owner(); call.scope.check_native()
        if not call._switched or not call._disconnect_started or call._disconnected:
            common.conflict()
        slot = self.slots['old']
        if slot.get('released'):
            common.conflict()
        self.check()
        self._remaining(slot)
        if 'removal' in slot:
            from nova.privsep import ceph_mount_observation as epochs
            from nova.privsep import ordinary_nfs_mount as removal
            if call.scope.native_call(epochs.epoch) != slot['removal']['epoch']:
                common.conflict()
            result = call.scope.native_call(removal.umount_owned, slot['observed'], slot['removal'])
            if result != {'outcome': 'unmounted'}:
                common.conflict()
            slot['released'] = 'unmounted'
        else:
            slot['released'] = 'retained'
        self.check()

    def graph(self, side):
        return self.slots[side]['observed']['graph'] if side in self.slots else None

    def output(self):
        call = self.call
        if not getattr(self, 'bound', False):
            common.conflict()
        self.check()
        result = dict(version=1, old=None, new=None)
        for side, slot in self.slots.items():
            ref = dict(version=1, kind='ordinary_nfs_swap', host=call.guard.host,
                instance_uuid=call.instance.uuid, bdm_uuid=call.before['uuid'],
                volume_id=call.before['volume_id'] if side == 'old' or call.arguments['is_cinder_migration'] else call.new_volume['id'],
                attachment_id=call.before['attachment_id'] if side == 'old' else
                    call.arguments['new_attachment_id'] or call.before['attachment_id'],
                target=call.arguments['mountpoint'], serial=self.serial, source=slot['path'],
                export=slot['ci']['data']['export'], format=slot['ci']['data'].get('format', 'raw'))
            graph = slot['observed']['graph']
            value = dict(reference=ref, resource=dict(mount=copy.deepcopy(graph['mount']),
                file=copy.deepcopy(graph['nodes'][0]['file'])), outcome='mounted' if side == 'new' else slot.get('released'))
            contract.reference(ref); contract.resource(value['resource'], ref)
            result[side] = value
        self.expected_output = copy.deepcopy(result)
        return result

    def advance(self, saved, output):
        from nova.compute import ordinary_md_runtime as runtime
        from nova.virt.libvirt.volume import mount
        call = self.call
        runtime.STATE.validate_ack(call.guard.host, saved, call.scope, output)
        if output.get('nfs') != self.expected_output:
            common.conflict()
        with self.manager.cond:
            if self.manager.state is not self.state:
                common.conflict()
            for side, slot in self.slots.items():
                point = slot['point']
                with point.lock:
                    if self._point(point) != slot['before']:
                        common.conflict()
                    ref = output['nfs'][side]['reference']
                    if side == 'old':
                        if not slot.get('released'):
                            common.conflict()
                        own_key = slot['own_reference']
                        if own_key is not None:
                            del point.references[own_key]
                            point.nfs_swaps.pop(own_key, None)
                        del point.observations[slot['own']]
                        point.attachments.discard((posixpath.basename(slot['path']), call.instance.uuid))
                        point._correlate()
                        if slot['released'] == 'unmounted':
                            if point.references or point.observations or point.attachments or point.nfs_swaps:
                                common.conflict()
                            point.identity = None
                            self.manager.owned_mounts.pop(slot['mounted']['mountpoint'], None)
                    else:
                        point.add_reference(ref)
                        point.identity = copy.deepcopy(slot['mounted'])
                        point.nfs_swaps[mount.reference_key(mount.runtime_reference(ref))] = copy.deepcopy(slot['observed'])
                        self.manager.owned_mounts[slot['mounted']['mountpoint']] = point
