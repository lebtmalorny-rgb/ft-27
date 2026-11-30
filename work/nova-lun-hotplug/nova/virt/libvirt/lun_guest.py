# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""One private assembled guest and finite startup materialization."""
import copy

from lxml import etree
from oslo_serialization import jsonutils

from nova.compute import device_mutation_contract as common
from nova.compute import guest_plan
from nova.compute import local_power_contract
from nova.compute import lifecycle_cache as cache_contract
from nova.compute import lun_startup
from nova.compute import storage_contract
from nova.console import serial
import nova.conf
from nova import exception
from nova.virt import driver as virt_driver
from nova.virt.libvirt import config
from nova.virt.libvirt import lun_firmware
from nova.virt.libvirt import lun_topology
from nova.virt.libvirt import lifecycle_cache
from nova.virt.libvirt import lifecycle_serial

CONF = nova.conf.CONF
_KEY = object()


def _xml(node):
    return etree.tostring(node, encoding='unicode')


def _serial_incarnation():
    return lifecycle_serial.incarnation()


def _configuration(driver):
    return dict(virt_type=CONF.libvirt.virt_type,
        images_type=CONF.libvirt.images_type,
        instances_path=CONF.instances_path,
        preallocate_images=CONF.preallocate_images,
        ephemeral_encryption=CONF.ephemeral_storage_encryption.enabled,
        hw_disk_discard=CONF.libvirt.hw_disk_discard,
        disk_cachemode=driver._disk_cachemode,
        disk_cachemodes=dict(driver.disk_cachemodes),
        images_rbd_pool=CONF.libvirt.images_rbd_pool,
        images_rbd_ceph_conf=CONF.libvirt.images_rbd_ceph_conf,
        rbd_user=CONF.libvirt.rbd_user,
        rbd_secret_uuid=CONF.libvirt.rbd_secret_uuid,
        serial_enabled=CONF.serial_console.enabled,
        serial_host=CONF.serial_console.proxyclient_address,
        serial_range=list(serial._get_port_range()),
        serial_incarnation=_serial_incarnation())


def _local_power(session):
    from nova.compute import lun_local_power
    return type(session) is lun_local_power.LocalPowerSession


def _capable(session):
    if _local_power(session):
        if (session.record['kind'] not in ('lifecycle_start',
                'lifecycle_reboot_hard') or session.topology is None or
                not hasattr(session, 'source_native')):
            common.conflict()
        session.source_native.check_original()
        return
    # Subclass inheritance supplies no new local-power/target grants.
    if (type(session) is not lun_startup.Session or
            session.record is None or
            session.record['request']['action'] not in ('startup', 'resume') or
            session.record['owner_role'] != 'compute' or
            session.topology is None):
        common.conflict()
    session.action('check')


class _Guest(lun_topology.ManagedGuest):
    def __init__(self, topology):
        super().__init__(topology)
        self._ready = False

    def _frontend(self):
        return super().format_dom()

    def format_dom(self):
        if not self._ready:
            common.conflict()
        self._prepared._serial_current()
        return self._frontend()


class _Serial(config.LibvirtConfigGuestChar):
    def __init__(self, tag, port, saved, kind='tcp'):
        super().__init__(root_name=tag)
        self.type = kind
        self.target_port = port
        self._saved = copy.deepcopy(saved)

    def format_dom(self):
        node = super().format_dom()
        if self.type == 'tcp' and self.listen_port is None:
            node.remove(node.find('source'))
        if self._saved is not None:
            for key in ('target', 'model', 'master'):
                old = node.find(key)
                if old is not None:
                    node.remove(old)
                attrs = self._saved['shape'].get(key)
                if attrs is not None:
                    node.append(etree.Element(key, **attrs))
            model = self._saved['shape'].get('target_model')
            if model is not None:
                etree.SubElement(node.find('target'), 'model', **model)
            if self._saved['model']:
                node.set('model', self._saved['model'])
        return node


class PreparedGuest:
    """Local finite preparation, with no grant or wire constructor."""
    def __init__(self, key, driver, instance, session, network, image,
        disk_info,
                 bdi, shares):
        if key is not _KEY:
            common.conflict()
        _capable(session)
        session.action('guest_inputs')
        self.session = session
        self.inputs = copy.deepcopy(session.record['action_receipts'][
            'guest_inputs'])
        self.topology = copy.deepcopy(session.record['action_receipts'][
            'local_power_source']['view'] if _local_power(session) else
            session.topology)
        self.firmware_purpose = ('local_power' if _local_power(session)
                                 else 'same_host_reuse')
        self.owned = instance
        self.instance = instance.obj_clone()
        # Never use Instance's lazy NUMA loader, even on the private clone.
        raw_numa = (jsonutils.loads(self.inputs['numa'])
                    if self.inputs['numa'] is not None else None)
        self.instance.numa_topology = (local_power_contract.cpu_numa(
            raw_numa, instance.uuid) if raw_numa is not None else None)
        self.instance.vcpu_model = (self.instance.vcpu_model.obj_clone()
            if self.instance.vcpu_model is not None else None)
        self.instance.system_metadata = copy.deepcopy(instance.system_metadata)
        for field, value in self.inputs['instance'].items():
            if getattr(instance, field) != value:
                common.conflict()
        if instance.system_metadata != self.inputs['system_metadata']:
            common.conflict()
        normalize = local_power_contract.numa_binding
        expected_flavor = (jsonutils.loads(self.inputs['flavor'])
                           if self.inputs['flavor'] else {}).get('cur')
        if expected_flavor is None:
            common.conflict()
        expected_flavor['nova_object.data'].setdefault('disabled', False)
        expected_flavor['nova_object.data'].setdefault('is_public', True)
        if normalize(self.instance.flavor.obj_to_primitive(
            )) != normalize(expected_flavor):
            common.conflict()
        actual_nics = sorted((v['id'], v['address'].lower()) for v in network)
        expected_nics = sorted((v['uuid'], v['address'].lower())
                               for v in self.inputs['nics'])
        if actual_nics != expected_nics:
            common.conflict()
        actual_vcpu = (self.instance.vcpu_model.obj_to_primitive()
                       if self.instance.vcpu_model is not None else None)
        expected_vcpu = (jsonutils.loads(self.inputs['vcpu_model'])
                         if self.inputs['vcpu_model'] else None)
        if normalize(actual_vcpu) != normalize(expected_vcpu):
            common.conflict()
        self.image = image.obj_clone()
        pinned = lun_topology.pin_image_meta(instance.image_meta,
            self.topology)
        if pinned.obj_to_primitive(
            )['nova_object.data'] != self.image.obj_to_primitive()[
                'nova_object.data']:
            common.conflict()
        self.disk_info = copy.deepcopy(disk_info)
        self.bdi = copy.deepcopy(bdi or {})
        # Startup restores accepted current boot. Pending PVS rows are inputs
        # for d/e, never startup ordering or applied-policy publication.
        self.bdi.pop('boot_order', None)
        from nova.virt.libvirt import blockinfo
        supplied = blockinfo.get_disk_info('kvm', self.instance, self.image,
                                          copy.deepcopy(self.bdi))
        if supplied != self.disk_info:
            common.conflict()
        self.inventory = guest_plan.normalize_local_bdi(
            self.inputs, self.topology, self.bdi)
        self.disk_info = blockinfo.get_disk_info(
            'kvm', self.instance, self.image, self.bdi)
        self.output_bdi = bdi
        self.output_disk_info = disk_info
        self.network = copy.deepcopy(network)
        self.shares = copy.deepcopy(shares)
        self.disks = []
        self.serials = []
        self.volumes = []
        self.guest = None
        self.plan = None
        self.started = False
        self.ready = False
        self.config = _configuration(driver)
        original = None
        if _local_power(session) and session.source_native.guest is not None:
            original = session.source_native.guest.get_xml_desc()
        self.cache = lifecycle_cache.Preparation(driver, session, original)
        self.firmware_topology = copy.deepcopy(self.topology)
        self.firmware = lun_firmware.observe(self.firmware_topology,
            self.instance,
            session.owner, session.record['id'], self.firmware_purpose)
        self.instance._lun_guest_preparation = self

    def add_disk(self, driver, name, mapping, flavor, image_type, boot_order):
        info = mapping[name]
        unit = None
        if 'unit' in mapping and info['bus'] == 'scsi':
            unit = mapping['unit']
            mapping['unit'] += 1
        selected, frontend = driver.image_backend.guest_projection(
            self.instance, name, image_type, info, self.cache.captured,
            flavor.extra_specs, unit, boot_order)
        self.cache.select(driver, name, frontend)
        self.disks.append((name, selected, copy.deepcopy(info), unit,
            frontend))
        return frontend

    def add_serial(self, guest, index, char_class, log_path):
        tag = ('serial' if char_class is config.LibvirtConfigGuestSerial
               else 'console')
        saved = [d for d in self.topology['preserved_devices']
                 if d['identity'].startswith(tag + ':') and
                 d['shape'].get('target', {}).get('port') == str(index)]
        if len(saved) > 1:
            common.conflict()
        node = _Serial(tag, index, saved[0] if saved else None)
        node.listen_host = CONF.serial_console.proxyclient_address
        if index == 0:
            node.log = config.LibvirtConfigGuestCharDeviceLog()
            node.log.file = log_path
        self.serials.append(node)
        guest.add_device(node)

    def add_pty(self, guest, char_class, target_type, log_path):
        tag = ('serial' if char_class is config.LibvirtConfigGuestSerial
               else 'console')
        saved = [d for d in self.topology['preserved_devices']
                 if d['identity'].startswith(tag + ':') and
                 d['shape'].get('type') == 'pty']
        if (len(saved) != 1 or 'target_model' not in saved[0]['shape'] or
                (target_type is not None and
                 saved[0]['shape'].get('target', {}).get('type') !=
                 target_type)):
            common.conflict()
        node = _Serial(tag, None, saved[0], kind='pty')
        node.log = config.LibvirtConfigGuestCharDeviceLog()
        node.log.file = log_path
        # PTY has no endpoint allocation or process-local reservation slot.
        guest.add_device(node)

    def seal(self, driver, guest):
        self.guest = guest
        guest._prepared = self
        transition = None
        if _local_power(self.session):
            from nova.virt.libvirt import lun_boot
            generated = config.LibvirtConfigGuest.format_dom(guest)
            defaults = lun_boot.capture(generated,
                self.session.snapshot['boot_inputs']['bdms'],
                lun_boot.saved(self.topology)['origin'])
            bindings = local_power_contract.boot_frontend(
                self.session.snapshot['boot_inputs'], generated)
            overlay = lun_boot.prepare_boot_overlay(self.session.snapshot,
                lun_boot.saved(self.topology), defaults, bindings)
            transition = dict(defaults=defaults, frontend=bindings,
                desired=overlay.desired, mode=overlay.mode,
                policy=overlay.policy_reference)
            self.topology['machine']['boot'] = copy.deepcopy(overlay.desired)
            guest.lun_topology = self.topology
            guest.os_boot_dev = list(overlay.desired['os']['boot'])
            order = {item['identity']: item['order']
                     for item in overlay.desired['devices']}
            for device in guest.devices:
                node = device.format_dom()
                if node.tag in ('disk', 'interface'):
                    selected_order = order.get(lun_topology._identity(node))
                    device.boot_order = (str(selected_order)
                        if selected_order is not None else None)
        frontend = guest._frontend()
        disk_nodes = {n.find('target').get('dev'): n
                      for n in frontend.findall('./devices/disk')}
        disks = []
        for name, selected, mapping, unit, placeholder in self.disks:
            node = disk_nodes[placeholder.target_dev]
            disks.append(dict(slot=name, name=name, backend=selected,
                bdm_uuid=self.inventory[name]['bdm_uuid'],
                mapping=mapping, unit=unit, frontend=_xml(node),
                resource=dict(xml=_xml(placeholder.format_dom()))))
        serial_nodes = [n for n in frontend.find('devices')
                        if n.tag in ('serial', 'console') and
                        n.get('type') == 'tcp']
        if len(serial_nodes) != len(self.serials):
            common.conflict()
        serials = [dict(slot=str(i), frontend=_xml(node),
                       host=self.config['serial_host'],
                       range=self.config['serial_range'],
                       incarnation=_serial_incarnation())
                   for i, node in enumerate(serial_nodes)]
        self.plan = dict(version=guest_plan.VERSION,
            token_id=self.session.record['id'],
            owner=copy.deepcopy(self.session.owner),
            topology_revision=self.topology['revision'],
            inputs_sha256=common.digest(self.inputs), boot_mode='current',
            frontend=_xml(frontend), disks=disks, serials=serials,
            volumes=[b['uuid'] for b in self.session.bindings],
            config=self.config, firmware=self.firmware, cache=self.cache.plan())
        if transition is not None:
            self.plan['boot_mode'] = 'local_power'
            self.plan['boot_transition'] = transition
            self.plan['clone_outputs'] = dict(
                vcpu_model=common.canonical(
                    self.instance.vcpu_model.obj_to_primitive())
                    if self.instance.vcpu_model is not None else None,
                default_ephemeral_device=(
                    self.instance.default_ephemeral_device),
                default_swap_device=self.instance.default_swap_device,
                machine_type=self.instance.system_metadata.get(
                    'image_hw_machine_type'))
        # Check every volume binding before any local or remote effect.
        if sorted(vol['uuid'] for vol, info, node in self.volumes) != sorted(
                self.plan['volumes']):
            common.conflict()
        if self.volumes:
            from nova.virt.libvirt import storage_adapters
            storage_adapters.qualify_selected()
        for vol, info, node in self.volumes:
            matches = [b for b in self.session.bindings
                       if b['uuid'] == vol['uuid']]
            if (len(matches) != 1 or
                    matches[0]['volume_id'] != vol['volume_id'] or
                    matches[0]['connection_info'] != vol['connection_info']):
                common.conflict()
            from nova.virt.libvirt import lun_hotplug
            binding = matches[0]
            allocation = self.topology['allocations'].get(binding['volume_id'])
            if allocation:
                if (not allocation.get('wwid') or
                        allocation['bdm_uuid'] != binding['uuid'] or
                        binding['device_type'] != 'lun' or
                        binding['disk_bus'] != 'scsi' or
                        binding['delete_on_termination']):
                    common.conflict()
                lun_hotplug.connection_identity(binding['connection_info'])
            else:
                storage_contract.connection_mapping(binding['connection_info'])
            connector = storage_contract.connector_evidence(
                driver.get_lun_connector(self.owned),
                    self.session.owner['host'])
            storage_contract.connector_identity(binding, connector,
                                                self.session.owner['host'])
        self.session.action('prepare_guest', self.plan)
        self.session.prepared_guest = self
        self.check(driver)
        return self

    def check(self, driver):
        _capable(self.session)
        if (self.session.prepared_guest is not self or
                self.session.record['action_receipts'].get('guest_plan') !=
                self.plan or _configuration(driver) != self.config or
                not lun_firmware.same(lun_firmware.observe(
                    self.firmware_topology,
                    self.instance, self.session.owner,
                    self.session.record['id'], self.firmware_purpose),
                        self.firmware)):
            common.conflict()

    def to_xml(self):
        if not self.ready:
            common.conflict()
        return self.guest.to_xml()

    def require_ready(self, driver, session, instance, current=True):
        if session is not self.session or instance is not self.owned:
            common.conflict()
        if current:
            self.check(driver)
        elif (session.prepared_guest is not self or
              session.record['action_receipts'].get(
                  'guest_plan') != self.plan or
              _configuration(driver) != self.config):
            common.conflict()
        guest_plan.complete(self.plan, session.record)
        if not self.ready:
            common.conflict()
        self._serial_current()

    def _serial_current(self):
        incarnation = _serial_incarnation()
        for entry in self.plan['serials']:
            output = self.session.record['phase_results'][
                'guest_serial:' + entry['slot']]['output']
            lifecycle_serial.current(self.instance.uuid, output['host'],
                                     output['port'], incarnation)
            if output['incarnation'] != incarnation:
                common.conflict()

    def resolve_cache(self, driver):
        self.check(driver)
        self.cache.current(driver)
        for phase in cache_contract.phases(self.plan['cache']):
            previous = self.session.record['phases'].get(phase)
            if previous is not None:
                if previous['state'] != 'CONFIRMED':
                    common.conflict()
                common.output(self.session.record, phase)
                continue
            self.session.native(phase, self.plan['cache']['probe'],
                                self.cache.execute, self.owned)

    def materialize(self, driver):
        self.check(driver)
        if self.started:
            common.conflict()
        self.started = True
        self.resolve_cache(driver)
        for entry, data in zip(self.plan['disks'], self.disks):
            self.check(driver)
            name, backend, mapping, unit, placeholder = data
            phase = 'guest_disk:' + name
            entry = guest_plan.slot(self.plan, phase, self.session.record)

            def construct(scope):
                disk = scope.native_call(driver.image_backend.by_name,
                    self.owned, name, backend, disk_info_mapping=mapping)
                actual = scope.native_call(disk.libvirt_info,
                    etree.fromstring(entry['resource']['xml'].encode()).find(
                        'driver').get('cache'), self.instance.flavor.extra_specs,
                    disk_unit=unit, boot_order=placeholder.boot_order)
                actual.device_addr = placeholder.device_addr
                actual.driver_iommu |= placeholder.driver_iommu
                driver._set_cache_mode(actual)
                # Full resource and frontend identity must remain as prepared.
                if _xml(actual.format_dom()) != entry['resource']['xml']:
                    common.conflict()
                self.guest.devices[self.guest.devices.index(
                    placeholder)] = actual
                return dict(slot=name, backend=backend,
                    resource=entry['resource'], frontend=entry['frontend'])

            self.session.native(phase, guest_plan.intent(self.plan, phase,
                self.session.record),
                                construct, self.owned)
        for index, node in enumerate(self.serials):
            self.check(driver)
            phase = 'guest_serial:' + str(index)
            entry = self.plan['serials'][index]

            def allocate(scope):
                port = lifecycle_serial.acquire(scope, entry)
                if (entry['host'], port) not in serial.ALLOCATED_PORTS:
                    common.conflict()
                node.listen_port = port
                return dict(slot=entry['slot'], host=entry['host'], port=port,
                    incarnation=_serial_incarnation(),
                        frontend=entry['frontend'])

            self.session.native(phase, guest_plan.intent(self.plan, phase),
                                allocate, self.owned)
        volume_slots = {vol['uuid']: (vol, info, placeholder)
                        for vol, info, placeholder in self.volumes}
        for volume in self.plan['volumes']:
            vol, info, placeholder = volume_slots[volume]
            self.check(driver)
            binding = next(b for b in self.session.bindings
                           if b['uuid'] == vol['uuid'])
            configured = []

            def configure(owned_driver, ci):
                actual = owned_driver._get_volume_config(
                    self.owned, ci, info, image_meta=self.image,
                    flavor=self.instance.flavor)
                if actual.source_path != ci['data']['device_path']:
                    raise exception.LunHotplugConflict()
                actual.boot_order = placeholder.boot_order
                actual.device_addr = placeholder.device_addr
                actual.driver_iommu |= placeholder.driver_iommu
                configured.append(actual)

            ci = lun_startup.connect_volume(driver, self.owned, self.session,
                                             binding, configure)
            actual = configured[0]
            self.guest.devices[self.guest.devices.index(placeholder)] = actual
            vol['connection_info'] = ci
        lun_topology.apply_config(self.guest.devices, self.topology,
            virt_driver.block_device_info_get_mapping(self.bdi))
        if any(isinstance(d, lun_topology.DeferredVolume)
               for d in self.guest.devices):
            common.conflict()
        self.guest._frontend()
        self.check(driver)
        guest_plan.complete(self.plan, self.session.record)
        # Finite in-memory outputs only; no arbitrary Instance.save/metadata
        # owner or DB patch. Confirmed CI is already published by startup.
        self.owned.vcpu_model = self.instance.vcpu_model
        for field in ('default_ephemeral_device', 'default_swap_device'):
            if self.instance.obj_attr_is_set(field):
                setattr(self.owned, field, getattr(self.instance, field))
        if 'image_hw_machine_type' in self.instance.system_metadata:
            self.owned.system_metadata['image_hw_machine_type'] = (
                self.instance.system_metadata['image_hw_machine_type'])
        self.output_disk_info['mapping'] = copy.deepcopy(
            self.disk_info['mapping'])
        outputs = {v['uuid']: v['connection_info'] for v, i, p in self.volumes}
        for vol in virt_driver.block_device_info_get_mapping(self.output_bdi):
            if vol['uuid'] in outputs:
                vol['connection_info'] = copy.deepcopy(outputs[vol['uuid']])
        self.guest._ready = self.ready = True
        return self.guest


def prepare(driver, instance, session, network, image, disk_info, bdi, shares):
    if getattr(session, 'prepared_guest', None) is not None:
        common.conflict()
    _capable(session)
    if not _local_power(session):
        try:
            driver._host.get_guest(instance)
        except exception.InstanceNotFound:
            pass
        else:
            common.conflict()
    prepared = PreparedGuest(_KEY, driver, instance, session, network, image,
                             disk_info, bdi, shares)
    guest = driver._assemble_guest_config(prepared.instance, prepared.network,
        prepared.image, prepared.disk_info, block_device_info=prepared.bdi,
        context=session.context, share_info=prepared.shares,
        lun_session=session, preparation=prepared)
    return prepared.seal(driver, guest)
