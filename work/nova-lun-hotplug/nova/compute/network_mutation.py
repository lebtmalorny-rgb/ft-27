# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Private ordinary NIC/IP consumers; public wire activation is separate."""
import contextlib
import copy

from oslo_concurrency import lockutils
from oslo_serialization import jsonutils
from oslo_utils import uuidutils

from nova.compute import device_mutation as mutation
from nova.compute import device_mutation_contract as common
from nova.compute import device_mutation_repository as repository
from nova.compute import network_contract
import nova.conf
from nova import exception
from nova import objects
from nova.network import model as network_model


def selected_transport(api):
    # Never selected by normal API construction until final route closure.
    from nova.compute import device_mutation_wire
    return device_mutation_wire.selected(api, '_network_mutation_transport')


def check_instance(impl, context, instance, kind, **request):
    scope = getattr(impl, '_network_mutation_scope', None)
    if scope is None:
        from nova.compute import storage_mutation
        storage_mutation.reject_untracked(context, instance.uuid)
        return
    scope._owner_only()
    scope.check_native()
    record = scope.snapshot
    matching_kind = record['kind'] == kind or (
        record['kind'] == 'network_vif_deleted' and kind == 'interface_detach'
    )
    if (not matching_kind or instance.uuid != record['instance_uuid'] or
            instance.host != record['admitted_host'] or
            instance.project_id != record['project_id'] or
            any(record['request'].get(k) != v for k, v in request.items())):
        common.conflict()


def produce(api, context, instance, kind, **intent):
    transport = selected_transport(api)
    repository.require_network(context)
    if transport.require_network_contract(context, instance.host, 1) != 1:
        raise exception.DeviceMutationUnsupported()
    if kind == 'fixed_ip_remove':
        intent['address'] = network_contract.address(intent['address'])
    request = dict(version=1, **intent)
    record, unused = repository.begin(context, uuidutils.generate_uuid(),
        instance_uuid=instance.uuid, project_id=instance.project_id,
        kind=kind, request=request, admitted_host=instance.host,
        initial_owner=dict(role='api', id=uuidutils.generate_uuid(),
                           generation=0, host=nova.conf.CONF.host))
    record = repository.handoff(context, record['id'],
        expected_revision=record['revision'], owner=mutation.owner(record),
        next_role='compute', next_host=instance.host, next_step=kind)
    reply = transport.execute_network_mutation(context, instance, record['id'],
        record['handoff']['generation'], kind, wait=kind == 'interface_attach')
    if kind == 'interface_attach':
        if isinstance(reply, dict) and 'status' in reply:
            if reply['status'] != 'succeeded':
                common.conflict()
            return network_model.VIF.hydrate(common.output(
                reply, network_contract.phase(kind))['vif'])
        return reply


def _action(context, record, method, **kwargs):
    return getattr(repository, method)(context, record['id'],
        expected_revision=record['revision'], owner=mutation.owner(record),
        **kwargs)


def observations(driver, instance):
    from nova.compute import power_state
    guest = driver._host.get_guest(instance)
    state = guest.get_power_state(driver._host)
    if state not in (power_state.RUNNING, power_state.PAUSED,
                     power_state.SHUTDOWN):
        raise exception.DeviceMutationUnsupported()
    running = state in (power_state.RUNNING, power_state.PAUSED)
    result = {'config': guest.get_xml_desc(dump_inactive=True)}
    if running:
        result['live'] = guest.get_xml_desc()
    return running, result


class _NetworkInvocation(mutation._AttachInvocation):
    """Common retained control with conductor-only network writers."""

    def __init__(self, context, record, owner, grant):
        super().__init__(context, record, owner, grant)
        self._phase = network_contract.phase(record['kind'])
        self._change = None
        self._native_config = None
        self._resources = self._pci = None
        self._removal = None
        self._placement = None
        self._released = False

    def check_port_input(self, port):
        self.check_native()
        args = self.snapshot['phases'][self._phase]['intent']['arguments']
        if network_contract.port(port) not in args['ports']:
            common.conflict()

    def select_resources(self, resources, mappings):
        self.check_native()
        record = self.snapshot
        ports = record['phases'][self._phase]['intent']['arguments']['ports']
        if record['kind'] != 'interface_attach' or len(ports) != 1:
            common.conflict()
        selected = network_contract.resource_allocation(ports[0], mappings)
        if selected is None or selected['allocations'] != resources:
            common.conflict()
        self._resources = selected

    def placement_started(self, consumer, resources, adding):
        self.check_native()
        record = self.snapshot
        if (consumer != record['instance_uuid'] or self._resources is None or
                resources != self._resources['allocations'] or
                adding != (record['kind'] == 'interface_attach') or
                self._placement is not None):
            common.conflict()
        if not adding:
            self.require_removal()

    def placement_completed(self, consumer, before, after, resources, adding):
        self.placement_started(consumer, resources, adding)
        proof = dict(consumer=consumer, before=copy.deepcopy(before),
                     after=copy.deepcopy(after), adding=adding)
        network_contract.validate_placement(self.snapshot, self._resources,
                                            proof)
        self._placement = proof

    def _owner_only(self):
        if mutation._NATIVE_THREAD.get_ident() != self._owner_thread:
            common.conflict()

    def _pci_snapshot(self, tracker):
        self._owner_only()
        self.check_native()
        return {d.id: network_contract.pci_state(d) for d in tracker.pci_devs}

    def _save_pci(self, tracker, stage, before, pci):
        after = self._pci_snapshot(tracker)
        changed = sorted(key for key in before if before[key] != after[key])
        self._checkpoint('write_network_pci', stage=stage, pci=pci,
            before=[before[key] for key in changed],
            after=[after[key] for key in changed])
        for device in tracker.pci_devs:
            if device.id in changed:
                device.obj_reset_changes(network_contract.PCI_STATE)

    def claim_pci(self, tracker, context, requests, numa):
        self._owner_only()
        if len(requests.requests) != 1:
            common.conflict()
        request = jsonutils.loads(requests.to_json())[0]
        before = self._pci_snapshot(tracker)
        prior = list(tracker.claims.get(requests.instance_uuid, []))
        devices = tracker.claim_instance(context, requests, numa)
        # The legacy whole-instance tracker helper replaces this mapping.
        # Restore independent NIC claims under the same existing RT lock.
        tracker.claims[requests.instance_uuid] = prior + devices
        if len(devices) != 1:
            common.conflict()
        pci = dict(device=network_contract.pci_identity(devices[0]),
            request=request)
        network_contract.validate_pci(self.snapshot, pci)
        self._save_pci(tracker, 'claimed', before, pci)
        self._pci = pci
        return devices

    def allocate_pci(self, tracker, instance):
        before = self._pci_snapshot(tracker)
        if self._pci is None:
            common.conflict()
        selected = [d for d in tracker.claims.get(instance.uuid, [])
                    if d.id == self._pci['device']['id'] and
                    d.request_id == self._pci['request']['request_id']]
        if len(selected) != 1:
            common.conflict()
        tracker._allocate_instance(instance, selected)
        tracker.claims[instance.uuid] = [
            d for d in tracker.claims[instance.uuid] if d not in selected]
        tracker.allocations[instance.uuid] += selected
        self._save_pci(tracker, 'allocated', before, self._pci)

    def free_pci(self, tracker, device, instance):
        self.require_removal()
        before = self._pci_snapshot(tracker)
        if (self._pci is None or network_contract.pci_identity(device) !=
                self._pci['device'] or device.address in tracker.stale or
                device.address in tracker.to_be_removed_when_freed):
            common.conflict()
        # Plan the existing pure device transition on detached objects. Never
        # expose a free device in the shared tracker until conductor's exact
        # receipt is acknowledged: a lost reply must leave allocation held.
        clones = [objects.PciDevice(**{
            field: copy.deepcopy(getattr(item, field))
            for field in item.fields if item.obj_attr_is_set(field)})
            for item in tracker.pci_devs]
        tracker._build_device_tree(clones)
        target = next(item for item in clones if item.id == device.id)
        if (target.status != 'allocated' or
                target.instance_uuid != instance.uuid or
                target.request_id != self._pci['request']['request_id']):
            common.conflict()
        target.free()
        after = {item.id: network_contract.pci_state(item) for item in clones}
        changed = sorted(key for key in before if before[key] != after[key])
        self._checkpoint('write_network_pci', stage='freed', pci=self._pci,
            before=[before[key] for key in changed],
            after=[after[key] for key in changed])
        tracker.free_device(device, instance)
        if self._pci_snapshot(tracker) != after:
            common.conflict()
        for item in tracker.pci_devs:
            if item.id in changed:
                item.obj_reset_changes(network_contract.PCI_STATE)

    def bind_detach_pci(self, instance, device, request):
        self._owner_only()
        if device is not None:
            serialized = objects.InstancePCIRequests(requests=[request],
                instance_uuid=instance.uuid).to_json()
            self._pci = dict(device=network_contract.pci_identity(device),
                             request=jsonutils.loads(serialized)[0])
            self._change['pci'] = self._pci
        network_contract.validate_attachment(self.snapshot, self._change)

    def update_fixed_ip(self, client, before, payload, subnet_id=None):
        from neutronclient.common import exceptions as neutron_exc
        self.check_native()
        change = dict(before=network_contract.port(before),
            payload=copy.deepcopy(payload), subnet_id=subnet_id)
        network_contract.validate_ip_payload(self.snapshot, change['before'],
                                             payload, subnet_id)
        try:
            response = client.update_port(before['id'],
                {'port': {'fixed_ips': copy.deepcopy(payload)}})
        except (neutron_exc.BadRequest, neutron_exc.Conflict,
                neutron_exc.NotFound):
            # A definite API rejection has not performed this update. Only
            # add-IP may continue its existing candidate search after this.
            raise
        except BaseException:
            self.mark_incomplete()
            raise
        try:
            change['after'] = network_contract.port(response['port'])
            network_contract.validate_ip_change(self.snapshot, change)
            with self._lock:
                self._ready()
                if self._change is not None:
                    common.conflict()
                self._change = copy.deepcopy(change)
        except BaseException:
            self.mark_incomplete()
            raise

    def save_cache(self, instance, info):
        with self._rpc():
            with self._lock:
                self._ready()
                if not self._started or self._settled or self._change is None:
                    common.conflict()
                record = copy.deepcopy(self._record)
                change = copy.deepcopy(self._change)
            if instance.uuid != record['instance_uuid']:
                common.conflict()
            port = (change['port']
                    if record['kind'].startswith('interface_') else
                    change['after'])
            target = network_contract.cache_target(info, port['id'])
            try:
                current = repository.write_network_cache(self._context,
                    record['id'], expected_revision=record['revision'],
                    owner=self._owner, grant=self._grant, change=change,
                    target=target)
            except BaseException:
                self.mark_incomplete()
                raise
            with self._lock:
                self._record = current
                self._ready()
            # Return the merged current cache, never publish the stale siblings
            # supplied by this invocation's Neutron observation.
            instance.info_cache = (
                objects.InstanceInfoCache.get_by_instance_uuid(
                    self._context, instance.uuid))

    def _checkpoint(self, method, **kwargs):
        with self._rpc():
            with self._lock:
                self._ready()
                if not self._started or self._settled:
                    common.conflict()
                record = copy.deepcopy(self._record)
            try:
                current = getattr(repository, method)(self._context,
                    record['id'], expected_revision=record['revision'],
                    owner=self._owner, grant=self._grant, **kwargs)
            except BaseException:
                self.mark_incomplete()
                raise
            with self._lock:
                self._record = current
                self._ready()
            return current

    def save_vif(self, vif, port, preexisting):
        self._owner_only()
        change = dict(port=network_contract.port(port),
            preexisting=preexisting,
            tag=vif.tag, resources=self._resources, pci=self._pci)
        network_contract.validate_attachment(self.snapshot, change)
        if (vif.uuid != change['port']['id'] or
                vif.instance_uuid != self.snapshot['instance_uuid'] or
                vif.address != '%s/%s' % (change['port']['mac'], vif.uuid)):
            common.conflict()
        self._checkpoint('write_network_vif', attachment=change)
        with self._lock:
            self._change = copy.deepcopy(change)
        saved = objects.VirtualInterface.get_by_uuid(self._context, vif.uuid)
        for field in saved.fields:
            if saved.obj_attr_is_set(field):
                setattr(vif, field, getattr(saved, field))
        vif.obj_reset_changes()

    def save_interface_metadata(self, instance, before):
        self._owner_only()
        record = self.snapshot
        if (instance.uuid != record['instance_uuid'] or
                instance.host != record['admitted_host'] or
                instance.project_id != record['project_id'] or
                instance.obj_what_changed() - {'info_cache',
                    'pci_requests', 'pci_devices',
                                               'device_metadata'}):
            common.conflict()
        after = instance.device_metadata
        self._checkpoint('write_network_metadata',
            before=common.canonical(
                before.obj_to_primitive() if before else None),
            after=common.canonical(
                after.obj_to_primitive() if after else None))
        fresh = objects.Instance.get_by_uuid(self._context, instance.uuid,
            expected_attrs=['device_metadata'])
        instance.device_metadata = fresh.device_metadata
        instance.obj_reset_changes(['device_metadata'])

    def bind_detach(self, instance, vif):
        self._owner_only()
        record = self.snapshot
        args = record['phases'][self._phase]['intent']['arguments']
        matches = [p for p in args['ports'] if p['id'] == vif['id']]
        if len(matches) != 1:
            common.conflict()
        saved = objects.VirtualInterface.get_by_uuid(self._context, vif['id'])
        if saved is None or saved.instance_uuid != instance.uuid:
            common.conflict()
        self._change = dict(port=matches[0],
            preexisting=bool(vif.get('preserve_on_delete')), tag=saved.tag,
            resources=network_contract.resource_allocation(matches[0]),
                pci=None)
        self._resources = self._change['resources']
        if matches[0]['vnic_type'] not in ('direct', 'direct-physical',
            'macvtap'):
            network_contract.validate_attachment(record, self._change)

    @property
    def baseline(self):
        return self.snapshot['phases'][self._phase][
            'intent']['arguments']['baseline']

    def detach_config(self, config, observed):
        from lxml import etree
        from nova.virt.libvirt import device_mutation as descriptors
        from nova.virt.libvirt import config as vconfig
        self.check_native()
        self._native_config = config.to_xml()
        node = etree.fromstring(self._native_config.encode())
        identity = descriptors._network_identity(node)
        baseline = self.baseline
        selected = None
        if set(observed) != set(baseline['scopes']):
            common.conflict()
        for scope, xml in observed.items():
            root = descriptors._ordinary_root(xml)
            if baseline['topology_revision'] is None:
                descriptors._check_domain(baseline, root, scope)
                saved = baseline['snapshot']['ordinary'][
                    'network_targets'][scope]
            else:
                descriptors.check_before(baseline, observed)
                saved = baseline['snapshot']['network_targets'][scope]
            matches = descriptors._network_matches(root, identity)
            if (len(matches) != 1 or identity not in saved or
                    descriptors._ordinary_hash(matches[0]) !=
                    saved[identity]['hash'] or
                    common.digest(descriptors._network_config(node)) !=
                    saved[identity]['config_hash']):
                common.conflict()
            selected = matches[0]
        cls = (vconfig.LibvirtConfigGuestInterface if node.tag == 'interface'
               else vconfig.LibvirtConfigGuestHostdevPCI)
        result = cls()
        result.parse_dom(selected)
        return result

    def record_removal(self, observed):
        from nova.virt.libvirt import device_mutation as descriptors
        self.check_native()
        port = self._change['port']
        self._removal = descriptors.network_detach(self.baseline, observed,
            dict(port_id=port['id'], mac=port['mac']), self._native_config)

    def require_removal(self):
        self.check_native()
        if self._removal is None:
            common.conflict()

    def check_detach_port(self, port):
        self.require_removal()
        if network_contract.port(port) != self._change['port']:
            common.conflict()

    def check_release_ports(self, ports, preexisting):
        self.require_removal()
        if (list(ports) != [self._change['port']['id']] or self._released or
                self._change['preexisting'] != preexisting):
            common.conflict()

    def unbind_port(self, client, port_id, body):
        self.check_release_ports([port_id], True)
        expected = copy.deepcopy(self._change['port'])
        for name in ('pci_vendor_info', 'pci_slot', 'allocation',
                     'physical_network', 'card_serial_number', 'vf_num',
                     'pf_mac_address', 'device_mac_address'):
            expected['profile'].pop(name, None)
        expected.update(host='', device_id='', allocation=None)
        payload = dict(body['port'])
        if 'dns_name' in payload and payload.pop('dns_name') != '':
            common.conflict()
        if payload != {'binding:host_id': None, 'device_id': '',
                       'device_owner': '',
                           'binding:profile': expected['profile']}:
            common.conflict()
        response = client.update_port(port_id, body)
        if network_contract.port(response['port']) != expected:
            common.conflict()

    def released_ports(self, ports, preexisting):
        self.check_release_ports(ports, preexisting)
        self._released = True

    def release_deleted_port(self, instance, port_id):
        self.require_removal()
        record = self.snapshot
        if (record['kind'] != 'network_vif_deleted' or
                port_id != record['request']['port_id'] or self._released or
                self._change['port'] != record['request']['binding']['port']):
            common.conflict()
        # This is an explicit trusted already-deleted notification, never a
        # synthetic Neutron release ACK. Native absence was proved separately.
        self._released = True
        vif = objects.VirtualInterface.get_by_uuid(self._context, port_id)
        self.delete_vif(instance, vif)
        self._checkpoint('write_network_cache',
                         change=self._change, target=None)
        return (self._resources['allocations'] if self._resources else None)

    def delete_vif(self, instance, vif):
        self._owner_only()
        self.require_removal()
        if vif.uuid != self._change['port']['id'] or not self._released:
            common.conflict()
        self._checkpoint('delete_network_vif', attachment=self._change,
                          verification=self._removal)
        fresh = objects.Instance.get_by_uuid(self._context, instance.uuid,
            expected_attrs=['device_metadata'])
        instance.device_metadata = fresh.device_metadata
        instance.obj_reset_changes(['device_metadata'])

    def bind_native(self, config, observed):
        from nova.virt.libvirt import device_mutation as descriptors
        from lxml import etree
        self.check_native()
        xml = config.to_xml()
        node = etree.fromstring(xml.encode() if isinstance(xml, str) else xml)
        identity = descriptors._network_identity(node)
        args = self.snapshot['phases'][self._phase]['intent']['arguments']
        baseline = args['baseline']
        if set(observed) != set(baseline['scopes']):
            common.conflict()
        if baseline['topology_revision'] is not None:
            if node.tag != 'interface':
                raise exception.DeviceMutationUnsupported()
            descriptors.check_before(baseline, observed)
        for value in observed.values():
            if descriptors._network_matches(descriptors._ordinary_root(value),
                                             identity):
                common.conflict()
        self._native_config = xml

    def result(self, verification):
        self._owner_only()
        record = self.snapshot
        result = dict(change=copy.deepcopy(self._change),
            cache_receipt_hash=record['phases'][self._phase][
                'local_receipts']['cache_updated']['hash'],
            verification=verification)
        if record['kind'] in network_contract.INTERFACES:
            detaching = record['kind'] in network_contract.DETACH_KINDS
            result['metadata_receipt_hash'] = record['phases'][self._phase][
                'local_receipts']['vif_deleted' if detaching else
                                 'metadata_updated']['hash']
            cache = objects.InstanceInfoCache.get_by_instance_uuid(
                self._context, record['instance_uuid']).network_info
            result['vif'] = network_contract.cache_target(cache,
                self._change['port']['id'])
            result['placement'] = copy.deepcopy(self._placement)
            result['pci_receipt_hash'] = (record['phases'][self._phase][
                'local_receipts']['pci_freed' if detaching else
                    'pci_allocated']['hash'] if self._pci else None)
        return result


def receive(compute, context, instance, token_id, handoff_generation, step):
    from nova.network import mutation_adapters
    from nova.virt.libvirt import device_mutation as descriptors
    from nova.virt.libvirt import driver as libvirt_driver
    repository.require_network(context)
    mutation_adapters.qualify_neutron()
    if type(compute.driver) is not libvirt_driver.LibvirtDriver:
        raise exception.DeviceMutationUnsupported()
    record = repository.get(context, token_id, instance_uuid=instance.uuid,
                            project_id=instance.project_id)
    if (record['kind'] not in network_contract.KINDS or
            step != record['kind'] or record['flow_version'] != 1 or
            record['admitted_host'] != compute.host or
            type(handoff_generation) is not int):
        common.conflict()
    phase = network_contract.phase(record['kind'])
    if phase in record['phase_results']:
        if (record['phase_results'][phase]['owner_generation'] !=
                handoff_generation):
            common.conflict()
        return record
    if record['handoff'] != dict(generation=handoff_generation,
            to_role='compute', to_host=compute.host, next_step=step):
        common.conflict()
    if record['owner_id'] is not None:
        return record
    record = repository.claim(context, token_id,
        expected_revision=record['revision'],
        handoff_generation=handoff_generation, step=step,
        receiver=dict(role='compute', id=uuidutils.generate_uuid(),
                      host=compute.host))
    try:
        topology = dict(objects.InstanceLunTopology.get_by_instance_uuid(
            context, instance.uuid))
    except exception.LunHotplugNotFound:
        topology = None
    lock = (lockutils.lock(instance.uuid, lock_file_prefix='nova-',
        external=True)
            if topology else contextlib.nullcontext())
    with lock:
        attributes = ['info_cache', 'device_metadata']
        if record['kind'] in network_contract.INTERFACES:
            attributes.append('flavor')
        instance = objects.Instance.get_by_uuid(context, instance.uuid,
                                               expected_attrs=attributes)
        # Serialized embedded flavors can retain old dirty flags, and loading
        # them supplies legacy default fields. Establish the fresh read's
        # change boundary before this invocation can modify anything.
        instance.obj_reset_changes(recursive=True)
        if instance.host != compute.host:
            common.conflict()
        running, observed = observations(compute.driver, instance)
        baseline = descriptors.capture_network(instance.uuid, observed,
            running=running, topology=topology)
        port_values = []
        if record['kind'] in ('fixed_ip_add', 'fixed_ip_remove'):
            search = dict(device_id=instance.uuid,
                device_owner='compute:%s' % instance.availability_zone)
            if record['kind'] == 'fixed_ip_add':
                search['network_id'] = record['request']['network_id']
            else:
                search['fixed_ips'] = (
                    'ip_address=%s' % record['request']['address'])
            port_values = [network_contract.port(p) for p in
                compute.network_api.list_ports(context, **search)['ports']]
        elif record['kind'] == 'interface_detach' or (
                record['kind'] == 'interface_attach' and
                record['request']['port_id']):
            port_id = record['request']['port_id']
            # Keep the tenant-visible authorization/read before using service
            # credentials. Elevating a context retains its user auth token;
            # resource_request and binding data require explicit admin auth.
            compute.network_api.show_port(context, port_id)
            admin = compute.network_api._get_client(context, admin=True)
            port_values = [network_contract.port(
                compute.network_api._show_port(
                context, port_id, neutron_client=admin))]
        if topology is not None and any(
                p['vnic_type'] == 'direct-physical' for p in port_values):
            # This frontend is a standalone hostdev, outside the managed
            # descriptor identity set, even while Neutron reports unbound.
            # Direct HW_VEB is an interface and remains supported.
            raise exception.DeviceMutationUnsupported()
        record = _action(context, record, 'seal', phase=phase, intent=dict(
            host=instance.host, node=instance.node, baseline=baseline,
            cache_before=jsonutils.loads(instance.get_network_info().json()),
            ports=port_values))
        record, grant = _action(context, record, 'dispatch', phase=phase,
                                intent_hash=record['phases'][phase]['hash'])
        scope = _NetworkInvocation(context, record,
            mutation.owner(record), grant)
        owned = copy.copy(compute)
        owned._network_mutation_scope = scope
        owned.network_api = copy.copy(compute.network_api)
        owned.network_api._network_mutation_scope = scope
        try:
            request = record['request']
            if record['kind'] == 'fixed_ip_add':
                helper = lambda: owned.add_fixed_ip_to_instance(
                    context, request['network_id'], instance)
            elif record['kind'] == 'fixed_ip_remove':
                helper = lambda: owned.remove_fixed_ip_from_instance(
                    context, request['address'], instance)
            elif record['kind'] in ('interface_attach', 'interface_detach'):
                from nova.virt.libvirt import network_adapters
                owned.driver = network_adapters.driver_for_interface(
                    compute.driver, scope)
                if record['kind'] == 'interface_attach':
                    helper = lambda: owned._attach_interface(context, instance,
                        request['network_id'], request['port_id'],
                        request['requested_ip'], request['tag'])
                else:
                    helper = lambda: owned._detach_interface(context, instance,
                        request['port_id'])
            else:
                raise exception.DeviceMutationUnsupported()
            scope.run_helper(helper)
            final_running, observed = observations(compute.driver, instance)
            if final_running != running:
                common.conflict()
            if record['kind'] == 'interface_attach':
                port = scope._change['port']
                verification = descriptors.network_attach(baseline, observed,
                    dict(port_id=port['id'], mac=port['mac']),
                        scope._native_config)
            elif record['kind'] == 'interface_detach':
                port = scope._change['port']
                verification = descriptors.network_detach(baseline, observed,
                    dict(port_id=port['id'], mac=port['mac']),
                        scope._native_config)
            else:
                verification = descriptors.network_no_change(baseline,
                    observed)
            result = scope.result(verification)
            record = scope.confirm(result)
            return _action(context, record, 'finish', outcome='succeeded',
                            completion=result)
        except BaseException:
            scope.mark_incomplete()
            try:
                _action(context, scope.snapshot, 'mark_unknown',
                    grant=grant, reason_code='network_helper_incomplete')
            except Exception:
                pass
            raise


def execute_deleted_event(compute, context, instance, record):
    """Consume a winning WAITING admission, with no Neutron mutation."""
    from nova.virt.libvirt import device_mutation as descriptors
    from nova.virt.libvirt import network_adapters
    from nova.virt.libvirt import driver as libvirt_driver
    if type(compute.driver) is not libvirt_driver.LibvirtDriver:
        raise exception.DeviceMutationUnsupported()
    try:
        topology = dict(objects.InstanceLunTopology.get_by_instance_uuid(
            context, instance.uuid))
    except exception.LunHotplugNotFound:
        topology = None
    # Admission already excludes first-LUN creation until this row closes.
    # Unmanaged independent targets use the accepted target-specific proofs.
    lock = (lockutils.lock(instance.uuid, lock_file_prefix='nova-',
                           external=True)
            if topology is not None else contextlib.nullcontext())
    with lock:
        instance = objects.Instance.get_by_uuid(context, instance.uuid,
            expected_attrs=['info_cache', 'device_metadata', 'flavor'])
        instance.obj_reset_changes(recursive=True)
        binding = record['request']['binding']
        if not binding or not binding['port'] or not binding['vif']:
            raise exception.DeviceMutationUnsupported()
        running, observed = observations(compute.driver, instance)
        baseline = descriptors.capture_network(instance.uuid, observed,
            running=running, topology=topology)
        phase = network_contract.phase(record['kind'])
        record = _action(context, record, 'seal', phase=phase, intent=dict(
            host=instance.host, node=instance.node, baseline=baseline,
            cache_before=jsonutils.loads(instance.get_network_info().json()),
            ports=[binding['port']]))
        record, grant = _action(context, record, 'dispatch', phase=phase,
                                intent_hash=record['phases'][phase]['hash'])
        scope = _NetworkInvocation(
            context, record, mutation.owner(record), grant)
        owned = copy.copy(compute)
        owned._network_mutation_scope = scope
        owned.driver = network_adapters.driver_for_interface(
            compute.driver, scope)
        try:
            scope.run_helper(lambda: owned._detach_interface(
                context, instance, record['request']['port_id']))
            final_running, observed = observations(compute.driver, instance)
            if final_running != running:
                common.conflict()
            port = binding['port']
            proof = descriptors.network_detach(baseline, observed, dict(
                port_id=port['id'], mac=port['mac']), scope._native_config)
            result = scope.result(proof)
            record = scope.confirm(result)
            return _action(context, record, 'finish', outcome='succeeded',
                            completion=result)
        except BaseException:
            scope.mark_incomplete()
            current = scope.poll()
            if current['phases'][phase]['state'] == 'DISPATCHED':
                _action(context, current, 'mark_unknown', grant=grant,
                        reason_code='deleted_vif_helper_incomplete')
            raise
