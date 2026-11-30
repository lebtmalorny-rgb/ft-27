# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Backend-specific same-owner ordinary storage evidence."""
import copy
import os
import stat

from oslo_utils import fileutils

import nova.privsep.fs
from nova.compute import ordinary_power_contract as contract

from nova.compute import device_mutation_contract as common
from nova.virt.libvirt.volume import mount
from nova.virt.libvirt.volume import nfs


def attachment_connection(ci):
    """Only the named backend's Nova-generated field is outside Cinder CI."""
    value = copy.deepcopy(ci)
    for key in ('connector', 'id', 'volume_id', 'instance', 'status',
                'attached_at', 'detached_at', 'serial', 'multiattach'):
        value.pop(key, None)
    if value.get('driver_volume_type') in ('nfs', 'nvmeof', 'iscsi',
                                         'fibre_channel'):
        value['data'].pop('device_path', None)
    if value.get('driver_volume_type') in ('iscsi', 'fibre_channel'):
        value['data'].pop('multipath_id', None)
    return value


def nfs_reference(driver, ci, instance_uuid, expected=None, retain=False,
                  allow_absent=False, reference=None):
    backend = driver._get_volume_driver(ci)
    if type(backend) is not nfs.LibvirtNFSVolumeDriver:
        common.conflict()
    data = ci['data']
    name = data['name']
    if (not name or name in ('.', '..') or os.path.basename(name) != name):
        common.conflict()
    mountpoint = backend._get_mount_path(ci)
    path = backend._get_device_path(ci)
    if data.get('device_path') != path:
        common.conflict()
    with mount.get_manager().get_state() as state:
        with state._get_locked(mountpoint) as point:
            state._require_settled(mountpoint)
            actual = mount.read_mount(mountpoint)
            if actual is None and allow_absent:
                return None
            if (actual is None or actual['fstype'] not in ('nfs', 'nfs4') or
                    actual['export'] != data['export']):
                common.conflict()
            st = os.stat(path, follow_symlinks=False)
            if not stat.S_ISREG(st.st_mode):
                common.conflict()
            evidence = dict(mount=actual, path=path,
                file=dict(dev=st.st_dev, ino=st.st_ino))
            if expected is not None and evidence != expected:
                common.conflict()
            if retain:
                if reference is None or reference['instance_uuid'] != instance_uuid:
                    common.conflict()
                point.require_reference(reference)
            return evidence


def prepare_nfs(driver, instance, session, binding):
    ci = copy.deepcopy(binding['connection_info'])
    backend = driver._get_volume_driver(ci)
    if type(backend) is not nfs.LibvirtNFSVolumeDriver:
        common.conflict()
    path = backend._get_device_path(ci)
    if ci['data'].get('device_path', path) != path:
        common.conflict()
    ci['data']['device_path'] = path
    intent = dict(version=1, resource_kind='ordinary_nfs_bdm', action='mount',
        instance_uuid=instance.uuid, host=instance.host,
        operation_id=session.record['id'], binding=copy.deepcopy(binding),
        connection_info=ci, mountpoint=backend._get_mount_path(ci),
        options=backend._mount_options(ci))
    contract.nfs_mount(intent)
    evidence = nfs_reference(driver, ci, instance.uuid, allow_absent=True)
    return intent, ci, evidence


def prepare_nfs_detach(driver, instance, record):
    binding = record['request']['binding']
    ci = copy.deepcopy(binding['connection_info'])
    if ci.get('driver_volume_type') != 'nfs':
        return None
    backend = driver._get_volume_driver(ci)
    if type(backend) is not nfs.LibvirtNFSVolumeDriver:
        common.conflict()
    path = backend._get_device_path(ci)
    if ci['data'].get('device_path', path) != path:
        common.conflict()
    ci['data']['device_path'] = path
    ref = dict(version=1, resource_kind='ordinary_nfs_bdm', action='umount',
        instance_uuid=instance.uuid, host=instance.host, operation_id=record['id'],
        binding=copy.deepcopy(binding), connection_info=ci,
        mountpoint=backend._get_mount_path(ci), options=backend._mount_options(ci))
    # receive_detach holds the external host mount gate. Refresh before
    # acquiring a state user or point lock and before any guest detach.
    mount.get_manager().refresh_reservations(instance.host, ref['mountpoint'],
                                             record)
    with mount.get_manager().get_state() as state:
        with state._get_locked(ref['mountpoint']) as point:
            state._require_settled(ref['mountpoint'])
            keys = [(kind, binding['uuid'], instance.uuid) for kind in ('ordinary_nfs_swap', 'ordinary_nfs_attach')]
            present = [key for key in keys if key in point.references]
            if len(present) > 1:
                common.conflict()
            key = present[0] if present else keys[0]
            selected = copy.deepcopy(point.references.get(key))
            prior = copy.deepcopy(point.nfs_swaps.get(key))
    if selected is not None:
        from nova.compute import ordinary_nfs_attach, ordinary_nfs_swap
        from nova.privsep import ordinary_nfs_graph
        from nova.virt.libvirt import ordinary_nfs_attach as private_attach
        from nova.virt.libvirt import ordinary_nfs_swap as private_nfs
        logical = selected['binding']
        incoming = logical['kind'] == ordinary_nfs_attach.KIND
        validator = ordinary_nfs_attach if incoming else ordinary_nfs_swap
        validator.detach_reference(ref, logical)
        if selected != mount.runtime_reference(logical) or prior is None:
            common.conflict()
        expected = {key: prior['graph']['mount'][key] for key in ('mountpoint', 'fstype', 'export')}
        observed = ordinary_nfs_graph.observe_swap(path, logical['format'], expected)
        ordinary_nfs_graph.validate_swap(observed, path, logical['format'], expected)
        if (ordinary_nfs_graph.stable(observed['graph']) != ordinary_nfs_graph.stable(prior['graph']) or
                observed['policy'] != prior['policy']):
            common.conflict()
        guest_reader = private_attach._guest_reference if incoming else private_nfs._guest
        guest_reader(driver._host.get_guest(instance), logical, observed['graph'])
        value = dict(version=3 if incoming else 2, reference=ref,
                     mount_before=expected, graph_before=observed['graph'])
        value['selected_attach' if incoming else 'selected_swap'] = logical
        contract.nfs_removal(record, value)
        return value
    observed = nfs_reference(driver, ci, instance.uuid, retain=True, reference=ref)
    value = dict(version=1, reference=ref, mount_before=observed['mount'])
    contract.nfs_removal(record, value)
    return value


def mount_nfs(driver, instance, scope):
    scope.check_native()
    intent = scope.intent
    contract.nfs_mount(intent)
    if (intent['operation_id'] != scope.session.record['id'] or
            intent['instance_uuid'] != instance.uuid or
            intent['host'] != instance.host or intent['binding'] not in
            scope.session.bindings):
        common.conflict()
    ci = intent['connection_info']
    backend = driver._get_volume_driver(ci)
    if (type(backend) is not nfs.LibvirtNFSVolumeDriver or
            backend._get_mount_path(ci) != intent['mountpoint'] or
            backend._get_device_path(ci) != ci['data']['device_path'] or
            backend._mount_options(ci) != intent['options']):
        common.conflict()
    path = intent['mountpoint']
    with mount.get_manager().get_state() as state:
        with state._get_locked(path) as point:
            state._require_settled(path)
            before = scope.native_call(mount.read_mount, path)
            if before is not None and (not contract.nfs_matches(intent, before)
                    or point.identity is not None and before != point.identity):
                common.conflict()
            state.retain_pending(path, mount.pending_scope(scope, intent))
            point.add_reference(intent)
            state.owned_mounts[path] = point
            if before is None:
                try:
                    scope.native_call(fileutils.ensure_tree, path)
                    scope.native_call(nova.privsep.fs.mount, 'nfs',
                        ci['data']['export'], path, intent['options'])
                    before = scope.native_call(mount.read_mount, path)
                    if not contract.nfs_matches(intent, before):
                        common.conflict()
                except BaseException:
                    scope.mark_incomplete()
                    raise
            point.identity = copy.deepcopy(before)
            point.add_reference(intent)
            state.owned_mounts[path] = point
            result = dict(outcome='mounted', mount=before,
                bdm_uuid=intent['binding']['uuid'], instance_uuid=instance.uuid,
                resource=dict(host=instance.host, mountpoint=path))
            contract.nfs_mount_result(intent, result)
            return result


def nvme_reference(ci, allow_absent=False):
    """Read fresh controller, namespace and block identity; never connect.

    The installed connector's get_volume_paths returns supplied paths and its
    controller finder can create hostnqn or accept ANY host. Neither is proof.
    """
    from os_brick.initiator.connectors import nvmeof
    data = copy.deepcopy(ci['data'])
    if 'volume_replicas' in data:
        from nova import exception
        raise exception.DeviceMutationUnsupported()
    props = nvmeof.NVMeOFConnProps(data, find_controllers=False)
    target = props.targets[0]
    host_nqn = target.host_nqn
    if not host_nqn:
        with open('/etc/nvme/hostnqn') as stream:
            host_nqn = stream.read().strip()
    if not host_nqn or not (target.uuid or target.nguid or target.ns_id):
        common.conflict()
    field, value = (('uuid', target.uuid) if target.uuid else
        ('nguid', target.nguid) if target.nguid else ('nsid', str(target.ns_id)))
    candidate = data.get('device_path')
    path = os.path.realpath(candidate) if candidate else None
    if path is not None:
        try:
            observed = os.stat(path)
        except FileNotFoundError:
            path = None
        else:
            if not stat.S_ISBLK(observed.st_mode):
                common.conflict()
    portals = [dict(address=p.address, port=p.port, transport=p.transport)
               for p in target.portals]
    controllers = []
    for ctrl in sorted(nvmeof.glob.glob(nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme*')):
        read = lambda key: nvmeof.sysfs_property(key, ctrl)
        if (read('subsysnqn') != target.nqn or read('hostnqn') != host_nqn or
                read('state') != 'live'):
            continue
        address = read('address')
        if not address:
            continue
        addresses = dict(item.split('=', 1) for item in address.split(','))
        portal = dict(address=addresses.get('traddr'),
                      port=addresses.get('trsvcid'), transport=read('transport'))
        if portal not in portals:
            continue
        for namespace in sorted(nvmeof.glob.glob(ctrl + '/nvme*')):
            discovered = '/dev/' + nvmeof.nvme_basename(namespace)
            if (nvmeof.sysfs_property(field, namespace) != value or
                    path is not None and discovered != path):
                continue
            controllers.append(dict(controller=os.path.basename(ctrl),
                namespace=namespace, portal=portal))
    if not controllers:
        if path is None and allow_absent:
            return None
        common.conflict()
    if path is None:
        path = min('/dev/' + nvmeof.nvme_basename(c['namespace'])
                   for c in controllers)
        controllers = [c for c in controllers if '/dev/' +
                       nvmeof.nvme_basename(c['namespace']) == path]
    observed = os.stat(path)
    if not stat.S_ISBLK(observed.st_mode):
        common.conflict()
    block = dict(major=os.major(observed.st_rdev),
                 minor=os.minor(observed.st_rdev))
    dev = nvmeof.sysfs_property('dev', '/sys/class/block/' +
                               os.path.basename(path))
    if dev != '%s:%s' % (block['major'], block['minor']):
        common.conflict()
    evidence = dict(path=path, block=block, nqn=target.nqn, host_nqn=host_nqn,
        namespace=dict(field=field, value=value), portals=portals,
        controllers=controllers)
    contract.nvme_evidence(ci, evidence)
    return evidence


def _frontend_reference(context, host, cell, project, binding):
    from nova import objects
    from nova.compute import ordinary_md_runtime, ordinary_nvme_swap
    if ordinary_md_runtime.STATE.pending_instance(host, binding['instance_uuid']):
        common.conflict()
    reply = objects.InstanceDeviceMutation.ordinary_swap_frontend(context,
        host, cell, project, binding)
    common.exact(reply, ('version', 'host', 'cell_uuid', 'instance_uuid', 'reference'))
    common.uuid(reply['cell_uuid'])
    if (type(reply['version']) is not int or reply['version'] != 1 or
            reply['host'] != host or cell is not None and reply['cell_uuid'] != cell or
            reply['instance_uuid'] != binding['instance_uuid']):
        common.conflict()
    value = reply['reference']
    if value is not None:
        ordinary_nvme_swap.frontend_reference(value)
        if not ordinary_nvme_swap.matches_frontend(value['frontend'], binding):
            common.conflict()
    return copy.deepcopy(value), reply['cell_uuid']


def prepare_frontend(session, binding):
    value, unused_cell = _frontend_reference(session.context,
        session.record['admitted_host'], session.record['action_receipts']['local_power_cell'],
        session.record['project_id'], binding)
    return value


def prepare_detach_frontend(context, record, binding):
    # Original-owner read before dispatch; no native subworker journal access.
    return _frontend_reference(context, record['admitted_host'],
        getattr(context, 'cell_uuid', None), record['project_id'], binding)


def prepare_nvme(driver, ci, binding, session, original=None, frontend=None):
    from os_brick.initiator.connectors import nvmeof
    backend = driver._get_volume_driver(ci)
    if type(backend.connector) is not nvmeof.NVMeOFConnector:
        common.conflict()
    backend.connector.check_multipath(ci['data'])
    if 'volume_replicas' in ci['data']:
        from nova.compute import ordinary_md
        path = ci['data'].get('device_path')
        if len(ordinary_md.targets(ci)) == 1 and path and not path.startswith('/dev/md'):
            ordinary_md.replica_source(ci, binding, original, frontend)
            return copy.deepcopy(ci), nvme_replica_reference(ci), [], None
        from nova.privsep import ordinary_md as native
        namespaces = [nvme_reference(target, allow_absent=True) for target in ordinary_md.targets(ci)]
        if any(item is None for item in namespaces):
            return prepare_md_restore(ci, binding, session, namespaces, driver=driver)
        selected = [{key: value[key] for key in ('path', 'block')} for value in namespaces]
        membership = native.inspect_membership(selected)
        if membership['mode'] == 'unheld':
            return prepare_md_restore(ci, binding, session, namespaces)
        evidence = nvme_md_reference(ci)
        realized = copy.deepcopy(ci)
        realized['data']['device_path'] = evidence['path']
        return realized, evidence, [], None
    evidence = nvme_reference(ci, allow_absent=True)
    realized = copy.deepcopy(ci)
    if evidence is not None:
        realized['data']['device_path'] = evidence['path']
        return realized, evidence, [], None
    unused, plans = nvme_connection_plans(backend, ci, binding, session)
    realized['data']['device_path'] = contract.pending_volume_path(binding)
    return realized, None, plans, None


def nvme_connection_plans(backend, ci, binding, session):
    from os_brick.initiator.connectors import nvmeof
    props = nvmeof.NVMeOFConnProps(copy.deepcopy(ci['data']),
                                  find_controllers=False)
    target = props.targets[0]
    host_nqn = target.host_nqn
    if not host_nqn:
        with open('/etc/nvme/hostnqn') as stream:
            host_nqn = stream.read().strip()
    description = dict(nqn=target.nqn, host_nqn=host_nqn,
        namespace=(dict(field='uuid', value=target.uuid) if target.uuid else
            dict(field='nguid', value=target.nguid) if target.nguid else
            dict(field='nsid', value=str(target.ns_id))),
        portals=[dict(address=p.address, port=p.port, transport=p.transport)
                 for p in target.portals])
    contract.nvme_target(ci, description)
    plans = []
    for portal in description['portals']:
        controller = nvme_controller(description, portal)
        plans.append(dict(bdm_uuid=binding['uuid'], binding=binding,
            operation_id=session.record['id'], host=session.record[
                'admitted_host'], target=description, portal=portal,
            controller=controller, action='rescan' if controller else 'connect'))
        if not backend.connector._do_multipath():
            break
    if not plans:
        common.conflict()
    return description, plans


def prepare_md_restore(ci, binding, session, namespaces, driver=None):
    from nova.compute import ordinary_md
    from nova.compute import ordinary_md_restore
    from nova.privsep import ordinary_md as native
    from nova.privsep import ordinary_md_alias
    from nova.privsep import ordinary_md_profile
    proposed = 'md_' + common.digest(dict(operation=session.record['id'], bdm=binding['uuid']))[:24]
    selected = ordinary_md_alias.select(ci['data']['alias'], proposed)
    alias = dict(version=1, alias=ci['data']['alias'], name=selected['name'], before=selected['observation'])
    profile = ordinary_md_profile.capture()
    deferred = any(item is None for item in namespaces)
    connects, targets = [], []
    if deferred:
        if driver is None:
            common.conflict()
        backend = driver._get_volume_driver(ci)
        for target_ci, observed in zip(ordinary_md.targets(ci), namespaces):
            if observed is None:
                target, pending = nvme_connection_plans(backend, target_ci, binding, session)
                connects.extend(pending)
            else:
                target = {key: observed[key] for key in ('nqn', 'host_nqn', 'namespace', 'portals')}
            targets.append(target)
        native.check_deferred(selected['name'], [
            {key: item[key] for key in ('path', 'block')} for item in namespaces if item is not None])
        classified = None
    else:
        classified = native.classify_existing(ci, namespaces, selected['name'])
        targets = [{key: item[key] for key in ('nqn', 'host_nqn', 'namespace', 'portals')}
                   for item in namespaces]
    if [nvme_reference(target, allow_absent=deferred) for target in ordinary_md.targets(ci)] != namespaces:
        common.conflict()
    request = dict(version=1, operation_id=session.record['id'], host=session.record['admitted_host'],
        bdm_uuid=binding['uuid'], binding=binding, name=selected['name'], targets=targets,
        classified=classified, profile=profile, readonly=ci['data'].get('access_mode') == 'ro', alias=alias)
    if deferred:
        request['initial_namespaces'] = copy.deepcopy(namespaces)
    plan = dict(version=1, operation_id=request['operation_id'], host=request['host'],
        bdm_uuid=binding['uuid'], binding=binding, alias=alias, setup=request, evidence=None)
    ordinary_md_restore.plan(session.record, plan)
    realized = copy.deepcopy(ci)
    realized['data']['device_path'] = '/dev/md/' + alias['alias']
    return realized, None, connects, plan


def revalidate_md_restore(request):
    from nova.compute import ordinary_md
    from nova.privsep import ordinary_md as native
    from nova.privsep import ordinary_md_alias
    from nova.privsep import ordinary_md_profile
    ci, expected = request['binding']['connection_info'], request['classified']
    if expected is None:
        namespaces = [nvme_reference(target, allow_absent=True) for target in ordinary_md.targets(ci)]
        if (namespaces != request.get('initial_namespaces') or
                ordinary_md_profile.capture() != request['profile'] or
                ordinary_md_alias.capture(request['alias']['alias'], request['name']) != request['alias']['before']):
            common.conflict()
        native.check_deferred(request['name'], [
            {key: item[key] for key in ('path', 'block')} for item in namespaces if item is not None])
        return
    namespaces = [nvme_reference(target) for target in ordinary_md.targets(ci)]
    if (ordinary_md_profile.capture() != request['profile'] or
            ordinary_md_alias.capture(request['alias']['alias'], request['name']) != request['alias']['before'] or
            native.classify_existing(ci, namespaces, request['name']) != expected or
            [nvme_reference(target) for target in ordinary_md.targets(ci)] != namespaces):
        common.conflict()


def nvme_replica_reference(ci):
    from nova.compute import ordinary_md
    from nova.privsep import ordinary_md as native
    replicas = ordinary_md.targets(ci)
    if len(replicas) != 1:
        common.conflict()
    target = copy.deepcopy(replicas[0])
    target['data']['device_path'] = ci['data']['device_path']
    namespace = nvme_reference(target)
    holders = native.inspect_raw(ci['data']['device_path'], namespace['path'], namespace['block'])
    if nvme_reference(target) != namespace:
        common.conflict()
    value = dict(version=1, path=ci['data']['device_path'], block=namespace['block'],
                 namespace=namespace, holders=holders)
    ordinary_md.replica_evidence(ci, value)
    return value


def nvme_md_reference(ci):
    from nova.compute import ordinary_md as md_contract
    from nova.privsep import ordinary_md as native
    replicas = md_contract.targets(ci)
    namespaces = [nvme_reference(target) for target in replicas]
    selected = [{key: value[key] for key in ('path', 'block')} for value in namespaces]
    array = native.inspect(selected, ci['data'].get('device_path') or '/dev/md/' + ci['data']['alias'],
                           ci['data'].get('access_mode') == 'ro')
    if [nvme_reference(target) for target in replicas] != namespaces:
        common.conflict()
    value = dict(version=1, path=array['path'], block=array['block'], array=array,
                 namespaces=namespaces)
    md_contract.evidence(ci, value)
    return value


def nvme_controller(target, portal):
    from os_brick.initiator.connectors import nvmeof
    matches = []
    for ctrl in sorted(nvmeof.glob.glob(nvmeof.NVME_CTRL_SYSFS_PATH + 'nvme*')):
        read = lambda key: nvmeof.sysfs_property(key, ctrl)
        if (read('subsysnqn') != target['nqn'] or
                read('hostnqn') != target['host_nqn']):
            continue
        address = read('address')
        if not address:
            continue
        values = dict(item.split('=', 1) for item in address.split(','))
        current = dict(address=values.get('traddr'), port=values.get('trsvcid'),
                       transport=read('transport'))
        if current != portal:
            continue
        if read('state') != 'live':
            common.conflict()
        matches.append(os.path.basename(ctrl))
    if len(matches) > 1:
        common.conflict()
    return matches[0] if matches else None


def connect_nvme(driver, scope):
    from os_brick.initiator.connectors import base
    from os_brick.initiator.connectors import nvmeof
    from nova.virt.libvirt import storage_adapters
    intent = scope.intent
    contract.nvme_connect(intent)
    if (intent['operation_id'] != scope.session.record['id'] or
            intent['binding'] not in scope.session.bindings or
            intent['host'] != scope.session.record['admitted_host']):
        common.conflict()
    backend = driver._get_volume_driver(intent['binding']['connection_info'])
    if type(backend.connector) is not nvmeof.NVMeOFConnector:
        common.conflict()
    connector = copy.copy(backend.connector)
    connector._execute = storage_adapters._Executor(scope,
                                                     connector._execute)

    @base.synchronized('connect_volume', external=True)
    def connected():
        scope.check_native()
        target, portal = intent['target'], intent['portal']
        current = scope.native_call(nvme_controller, target, portal)
        # A newly observed exact controller is a settled no-send retention,
        # never a reason to replay the already dispatched own command.
        if intent['action'] == 'rescan':
            if current != intent['controller']:
                common.conflict()
            command = ['ns-rescan', '/dev/' + current]
        elif current is None:
            command = ['connect', '-a', portal['address'], '-s', portal['port'],
                '-t', portal['transport'], '-n', target['nqn'], '-Q', '128',
                '-l', '-1', '-q', target['host_nqn']]
        else:
            command = None
        if command is not None:
            scope.native_call(connector.run_nvme_cli, command)
        current = scope.native_call(nvme_controller, target, portal)
        if current is None:
            common.conflict()
        return dict(controller=current, sent=command is not None,
                    portal=portal, target=target)
    return connected()


def read_attachment(session, binding):
    from nova.compute import lun_hotplug
    from nova.volume import cinder
    api = cinder.API()
    attachment_id = binding['attachment_id']
    before = binding['connection_info']
    if attachment_id is None or before.get('multiattach'):
        volume = api.get(session.context, binding['volume_id'])
        if volume.get('id') != binding['volume_id']:
            common.conflict()
        if before.get('multiattach') and volume.get('multiattach') is not True:
            common.conflict()
        if attachment_id is None:
            attachment_id = volume.get('attachments', {}).get(
                session.record['instance_uuid'], {}).get('attachment_id')
    if not attachment_id:
        common.conflict()
    attachment = lun_hotplug.attachment_record(api.attachment_get(
        session.context, attachment_id))
    if (attachment['id'] != attachment_id or attachment['volume_id'] !=
            binding['volume_id'] or attachment['instance'] !=
            session.record['instance_uuid'] or
            attachment['status'] not in ('attaching', 'attached') or
            attachment_connection(attachment['connection_info']) !=
            attachment_connection(before)):
        common.conflict()
    for ci in (before, attachment['connection_info']):
        for source in (ci, ci['data']):
            if any(source.get(key) not in (None, binding['volume_id'])
                   for key in ('serial', 'volume_id')):
                common.conflict()
    return attachment


def scsi_reference(ci, allow_absent=False):
    from nova.compute import storage_contract
    from nova.privsep import ordinary_storage
    path = ci['data'].get('device_path')
    if path is None and allow_absent:
        return None
    proof = ordinary_storage.inspect_scsi(path,
        storage_contract.connection_mapping(ci), allow_absent=allow_absent)
    if proof is None and allow_absent:
        return None
    contract.scsi_evidence(ci, proof)
    return proof


def prepare_scsi(driver, instance, session, binding):
    from nova.compute import lun_startup
    from nova.compute import storage_contract
    from nova.virt.libvirt import storage_adapters
    storage_adapters.qualify_selected()
    provenance = lun_startup.validate_attachment(driver, instance, session,
                                                binding)
    ci = binding['connection_info']
    intent = dict(binding=binding, provenance=provenance,
        identity=storage_contract.connection_mapping(ci), encryption={})
    return scsi_reference(ci, allow_absent=True), intent


def connect_scsi(driver, scope):
    from nova.virt.libvirt import storage_adapters
    scope.check_native()
    intent = scope.intent
    binding = intent['binding']
    if (binding not in scope.session.bindings or intent['scsi_connection'][
            'provenance'] != scope.session.record['action_receipts'][
                'connections'][binding['uuid']] or intent['evidence'] is not None):
        common.conflict()
    ci = copy.deepcopy(binding['connection_info'])
    backend = storage_adapters.volume_driver(driver._host, scope, ci)
    # Connector normalization of discovery inputs stays on this private copy.
    # Only the named result fields may enter Nova's connection information.
    device = scope.native_call(backend.connector.connect_volume,
                              copy.deepcopy(ci['data']))
    ci['data']['device_path'] = device['path']
    if 'multipath_id' in device:
        ci['data']['multipath_id'] = device['multipath_id']
    proof = scope.native_call(scsi_reference, ci)
    result = dict(connection_info=ci, evidence=proof)
    contract.scsi_connect_result(intent, result)
    return result


def volume_secret(driver, volume_id):
    """A local missing-secret answer must not hide a libvirt failure."""
    from nova.virt.libvirt import host
    try:
        return driver._host.get_connection().secretLookupByUsage(
            host.libvirt.VIR_SECRET_USAGE_TYPE_VOLUME, volume_id)
    except host.libvirt.libvirtError as error:
        if error.get_error_code() == host.libvirt.VIR_ERR_NO_SECRET:
            return None
        raise


def prepare_plain_detach(driver, context, record, baseline):
    """Capture only the selected plain consumer, outside native/SQL scope."""
    from os_brick import encryptors
    from os_brick import utils as brick_utils
    from nova.compute import ordinary_crypt as public
    from nova.privsep import ordinary_crypt
    binding = record['request']['binding']
    ci = binding['connection_info']
    if not ci['data'].get('encrypted') or volume_secret(driver, binding['volume_id']) is not None:
        return None
    encryption = driver._get_volume_encryption(context, ci)
    if (not encryption or contract.external_noop(encryption) or
            encryptors.LEGACY_PROVIDER_CLASS_TO_FORMAT_MAP.get(
                encryption.get('provider'), encryption.get('provider')) != 'plain'):
        return None
    evidence = scsi_reference(ci)
    graph = evidence['graph']
    if graph['kind'] != 'dm' or len(graph['slaves']) != 1:
        common.conflict()
    source = ordinary_crypt.source_observation(ci['data']['device_path'])
    publication = (public.publication(ci['data']['device_path'])
        if ci['data']['device_path'].startswith(brick_utils.CUSTOM_LINK_PREFIX) else None)
    raw_ci = copy.deepcopy(ci)
    raw_ci['data']['device_path'] = (publication['raw'] if publication else
                                    '/dev/block/%s:%s' % tuple(graph['slaves'][0]['number']))
    value = dict(version=1, operation_id=record['id'], instance_uuid=record['instance_uuid'],
        bdm_uuid=binding['uuid'], volume_id=binding['volume_id'], connection_info=copy.deepcopy(ci),
        source_hash=baseline['snapshot']['removal']['source_hash'], encryption=encryption,
        raw_ci=raw_ci, raw_evidence=scsi_reference(raw_ci), evidence=evidence,
        publication=publication, current_source=source,
        link=dict(state='symlink', dev=source['dev'], ino=source['ino'], target=source['target'])
            if source['kind'] == 'symlink' else None,
        mapping=ordinary_crypt.plain_mapping(graph['number'], graph['table']['uuid']),
        profile=ordinary_crypt.profile('plain'))
    public.plain_removal(value, record, baseline)
    return value


def prepare_crypto(driver, session, binding, evidence=None, realized_ci=None):
    secret = volume_secret(driver, binding['volume_id'])
    if secret is not None:
        if binding['connection_info'].get('multiattach'):
            common.conflict()
        intent = dict(mode='native_retained', volume_id=binding['volume_id'],
                      secret_uuid=secret.UUIDString(), usage_id=secret.usageID())
        contract.crypto_intent(intent, binding)
        return intent
    ci = binding['connection_info']
    encryption = driver._get_volume_encryption(session.context, ci)
    if encryption and ci.get('multiattach'):
        common.conflict()
    if encryption and contract.external_noop(encryption):
        intent = dict(mode='external_noop', volume_id=binding['volume_id'],
                      connection_info=copy.deepcopy(ci), encryption=copy.deepcopy(encryption))
        contract.crypto_intent(intent, binding)
        return intent
    if (encryption and ci['driver_volume_type'] in ('fibre_channel', 'iscsi') and
            evidence is not None and
            evidence['graph']['kind'] == 'dm' and all(
                segment['kind'] == 'crypt'
                for segment in evidence['graph']['table']['segments'])):
        intent = dict(mode='external_retained', volume_id=binding['volume_id'],
            connection_info=copy.deepcopy(ci), evidence=copy.deepcopy(evidence),
            encryption=copy.deepcopy(encryption))
        contract.crypto_intent(intent, binding)
        return intent
    if encryption and driver._allow_native_luksv1(encryption):
        from nova.compute import volume_secret_contract as secrets
        from nova.virt.libvirt import ordinary_secret
        identifier = secrets.secret_uuid(session.record['id'], binding['uuid'],
                                         binding['volume_id'])
        intent = dict(mode='native_new', volume_id=binding['volume_id'],
            bdm_uuid=binding['uuid'], operation_id=session.record['id'],
            connection_info=copy.deepcopy(ci), encryption=copy.deepcopy(encryption),
            secret_uuid=identifier, usage_id=binding['volume_id'],
            secret_xml=secrets.secret_xml(identifier, binding['volume_id']),
            header_before=None,
            header_kind=contract.native_header_kind(ci))
        contract.crypto_intent(intent, binding)
        ordinary_secret.absent(driver._host.get_connection(), intent)
        if evidence is not None:
            from nova.privsep import ordinary_luks
            current_ci = realized_ci or ci
            kind = contract.native_header_reader(intent)
            if kind in ('file', 'file_qcow2'):
                from nova.compute import ordinary_nfs_graph
                graph = ordinary_nfs_graph.native.observe(current_ci['data']['device_path'],
                    current_ci['data'].get('format', 'raw'), True, encryption, evidence['mount'])
                proof = ordinary_nfs_graph.top_header(graph)
                fresh = nfs_reference(driver, current_ci,
                                      session.record['instance_uuid'])
                resource_kind = 'nfs_file'
            elif ci['driver_volume_type'] == 'nvmeof':
                proof = ordinary_luks.inspect(current_ci['data']['device_path'], kind, encryption)
                fresh, resource_kind = nvme_reference(current_ci), 'nvme_namespace'
            else:
                proof = ordinary_luks.inspect(current_ci['data']['device_path'], kind, encryption)
                fresh, resource_kind = scsi_reference(current_ci), 'scsi_block'
            if fresh != evidence:
                common.conflict()
            contract.header_evidence(resource_kind, intent, proof, fresh)
            intent['header_before'] = proof
        return intent
    from os_brick import encryptors
    provider = encryptors.LEGACY_PROVIDER_CLASS_TO_FORMAT_MAP.get(
        encryption.get('provider'), encryption.get('provider')) if encryption else None
    if provider in ('plain', 'luks2') and ci[
            'driver_volume_type'] in ('fibre_channel', 'iscsi'):
        from nova.compute import ordinary_crypt as crypto_contract
        from nova.privsep import ordinary_crypt
        publication = crypto_contract.publication(ci['data']['device_path'])
        raw_ci = copy.deepcopy(ci)
        raw_ci['data']['device_path'] = publication['raw']
        raw_evidence = scsi_reference(raw_ci)
        profile = ordinary_crypt.profile(provider)
        header = ordinary_crypt.observe(publication['raw'], 'block', encryption, profile)
        ordinary_crypt.mapping_absent(publication, crypto_contract.mapping_uuid(
            provider, publication['name'], header['header']['uuid'] if provider == 'luks2' else None))
        if scsi_reference(raw_ci) != raw_evidence:
            common.conflict()
        intent = dict(mode='external_new', kind=provider, volume_id=binding['volume_id'],
            bdm_uuid=binding['uuid'], operation_id=session.record['id'],
            connection_info=copy.deepcopy(ci), raw_ci=raw_ci, raw_evidence=raw_evidence,
            publication=publication, link_before=ordinary_crypt.inspect_link(publication),
            profile=profile, encryption=copy.deepcopy(encryption), header_before=header)
        crypto_contract.intent(intent, binding)
        return intent
    if encryption or ci['data'].get('encrypted'):
        from nova import exception
        raise exception.DeviceMutationUnsupported()
    return None


def revalidate_crypto(driver, session, intent):
    """External fetch in owner context, before granting a native invocation."""
    if intent['mode'] in ('external_retained', 'native_new', 'external_noop', 'external_new') and (
            driver._get_volume_encryption(session.context,
                intent['connection_info']) != intent['encryption']):
        common.conflict()


def retain_crypto(driver, scope):
    scope.check_native()
    intent = scope.intent
    if intent['mode'] == 'external_noop':
        return dict(outcome='external_noop')
    if intent['mode'] == 'external_retained':
        evidence = scope.native_call(scsi_reference, intent['connection_info'])
        if evidence != intent['evidence']:
            common.conflict()
        return dict(evidence=evidence, outcome='external_retained')
    secret = scope.native_call(volume_secret, driver, intent['volume_id'])
    if (secret is None or scope.native_call(secret.UUIDString) !=
            intent['secret_uuid'] or scope.native_call(secret.usageID) !=
            intent['usage_id']):
        common.conflict()
    return dict(secret_uuid=intent['secret_uuid'], outcome='native_retained')
