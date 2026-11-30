# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Topology-free explicit local-power assembly and one-use native effects."""
import copy
import hashlib
import os
import stat

import eventlet
from lxml import etree
from oslo_serialization import jsonutils
from oslo_concurrency import lockutils
from oslo_concurrency import processutils
from oslo_utils import fileutils

from nova.compute import device_mutation_contract as common
from nova.compute import local_power_contract
from nova.compute import lifecycle_cache as cache_contract
from nova.compute import ordinary_power_contract as contract
from nova.compute import ordinary_cpu
from nova.compute import ordinary_pmem
from nova.compute import ordinary_crypt as crypto_contract
import nova.conf
from nova import exception
from nova import utils as nova_utils
from nova.virt import images
from nova.virt.libvirt import imagebackend
from nova.virt.libvirt import lifecycle_cache
from nova.virt.libvirt import lifecycle_serial
from nova.virt.libvirt import config
from nova.virt.libvirt import ordinary_storage
from nova.virt.libvirt import ordinary_secret
from nova.virt.libvirt import ordinary_tpm
from nova.compute import ordinary_nfs_graph
from nova.virt.libvirt import blockinfo
from nova.virt.libvirt import guest
from nova.virt.libvirt import share_mount
from nova.virt.libvirt import utils

CONF = nova.conf.CONF


def require_host(driver):
    caps = driver._host.get_capabilities()
    if (CONF.libvirt.virt_type != 'kvm' or
            caps.host.cpu.arch != 'x86_64'):
        raise exception.DeviceMutationUnsupported()


def selected_cpu(connection, frontend):
    xml = contract.ordinary_xml
    cpu = xml.requested_cpu(frontend)
    if cpu is None:
        return None
    selection = xml.selected(frontend)
    args = [selection[key] for key in ('emulator', 'arch', 'machine', 'virt_type')]
    caps = connection.getDomainCapabilities(*args, flags=0)
    host = xml.expansion_input(frontend, caps, selection)
    expanded = [None, None]
    if host is not None:
        base = copy.deepcopy(host)
        for node in base.findall('feature'):
            base.remove(node)
        expanded = []
        for node in (host, base):
            expanded.append(connection.baselineHypervisorCPU(*args,
                [etree.tostring(node, encoding='unicode')],
                flags=guest.libvirt.VIR_CONNECT_BASELINE_CPU_EXPAND_FEATURES))
    value = dict(selected=selection, capabilities=caps,
                 expanded=expanded[0], model_base=expanded[1])
    xml.cpu_evidence(frontend, value)
    return value


def bind_emulator(connection, frontend):
    root = contract.ordinary_xml.parse(frontend)
    if root.find('./devices/emulator') is None:
        os_type = root.find('./os/type')
        caps = contract.ordinary_xml.parse(connection.getDomainCapabilities(
            None, os_type.get('arch'), os_type.get('machine'), root.get('type'), 0))
        selection = dict(emulator=caps.findtext('path'),
            arch=os_type.get('arch'), machine=os_type.get('machine'),
            virt_type=root.get('type'))
        if (not isinstance(selection['emulator'], str) or
                not os.path.isabs(selection['emulator']) or
                any(caps.findtext(name) != selection[key] for name, key in (
                    ('arch', 'arch'), ('machine', 'machine'), ('domain', 'virt_type')))):
            common.conflict()
        emulator = etree.Element('emulator')
        emulator.text = selection['emulator']
        root.find('devices').insert(0, emulator)
    return etree.tostring(root, encoding='unicode')


def observe_cpu_default(connection, operation, selection, capabilities):
    query = ordinary_cpu.query_xml(operation, selection)
    # Only this fresh resource-free input can reach the PRETEND conversion.
    ordinary_cpu.validate_query(query, operation, selection)
    command = connection.domainXMLToNative('qemu-argv', query, 0)
    return ordinary_cpu.parse_native(command, capabilities, selection)


def resolve_cpu_default(connection, frontend, source, operation):
    xml = contract.ordinary_xml
    if xml.requested_cpu(frontend) is not None:
        return frontend, None
    selection = xml.selected(frontend)
    requested = xml.parse(frontend).find('cpu')
    original = ordinary_cpu.original_cpu(source, selection)
    value = dict(source='original' if original is not None else 'query',
        requested=etree.tostring(requested, encoding='unicode')
        if requested is not None else None, selected=selection,
        query_uuid=ordinary_cpu.query_uuid(operation), original_cpu=original,
        default=None)
    if original is None:
        args = [selection[key] for key in ('emulator', 'arch', 'machine', 'virt_type')]
        capabilities = connection.getDomainCapabilities(*args, flags=0)
        value['default'] = observe_cpu_default(connection, operation,
                                               selection, capabilities)
    return ordinary_cpu.realize(frontend, value), value


class OrdinaryPreparedGuest:
    def __init__(self, driver, instance, session, network, bdi, shares,
                 original=None, mdevs=None):
        self.driver, self.session = driver, session
        self.original = original
        self.cache = lifecycle_cache.Preparation(driver, session, original)
        self.trusted_certs = instance.trusted_certs
        self.instance = instance.obj_clone()
        self.instance.system_metadata = copy.deepcopy(instance.system_metadata)
        inputs = session.record['action_receipts']['guest_inputs']
        raw = inputs['numa']
        self.instance.numa_topology = (local_power_contract.cpu_numa(
            jsonutils.loads(raw), instance.uuid) if raw is not None else None)
        self.instance.vcpu_model = (self.instance.vcpu_model.obj_clone()
            if self.instance.vcpu_model is not None else None)
        self.topology, self.firmware = None, {'profile': 'ordinary'}
        self.disks, self.volumes, self.legacy = [], [], []
        self.instance._lun_guest_preparation = self
        # Other resource adapters are added by the next internal milestones;
        # the interim implementation cannot enter those helpers unaccounted.
        if instance.flavor.extra_specs.get('resources:VGPU') and not mdevs:
            raise exception.DeviceMutationUnsupported()
        self.bdi = copy.deepcopy(bdi)
        self.disk_info = blockinfo.get_disk_info('kvm', self.instance,
            self.instance.image_meta, self.bdi)
        self.guest = driver._assemble_guest_config(self.instance, network,
            self.instance.image_meta, self.disk_info,
            block_device_info=self.bdi, context=session.context,
            share_info=shares, preparation=self,
            mdevs=[item['uuid'] for item in mdevs or []])
        self.volume_plans = self.prepare_volumes()
        self.repairs = [d['repair'] for d in self.disks
                        if d['repair'] is not None]
        if session.context.auth_token is not None and instance.kernel_id:
            for slot, ident in (('kernel', instance.kernel_id),
                                ('ramdisk', instance.ramdisk_id)):
                target = os.path.join(utils.get_instance_path(instance), slot)
                if ident and not os.path.exists(target):
                    image = preflight_image(session.context, ident,
                                            self.trusted_certs)
                    self.repairs.append(dict(slot=slot, image_id=ident,
                        image=image, target=target,
                        stage=repair_stage(session, instance, slot),
                        backing_file=None, disk_path=None,
                        virtual_size=image['size']))
        for repair in self.repairs:
            validate_repair_paths(session, instance, repair)
        self.frontend = self.guest.to_xml()
        self.outputs = dict(vcpu_model=jsonutils.dumps(
            self.instance.vcpu_model.obj_to_primitive())
            if self.instance.vcpu_model is not None else None,
            default_ephemeral_device=self.instance.default_ephemeral_device,
            default_swap_device=self.instance.default_swap_device,
            machine_type=self.guest.os_mach_type)

    def prepare_volumes(self):
        plans = []
        for vol, info, placeholder in self.volumes:
            binding = next((b for b in self.session.bindings
                            if b['uuid'] == vol['uuid']), None)
            if binding is None or vol['connection_info'] != binding[
                    'connection_info']:
                common.conflict()
            ci = binding['connection_info']
            if ci['driver_volume_type'] not in ('rbd', 'nfs', 'nvmeof', 'fibre_channel', 'iscsi'):
                raise exception.DeviceMutationUnsupported()
            ordinary_storage.read_attachment(self.session, binding)
            frontend = ordinary_storage.prepare_frontend(self.session, binding)
            if frontend is not None:
                from nova.compute import ordinary_nvme_swap
                ordinary_nvme_swap.frontend_disk(frontend, binding, self.original)
            mounted, evidence, connects, md_plan = None, None, [], None
            realized_ci, scsi_connection = ci, None
            if ci['driver_volume_type'] == 'nfs':
                mounted, realized_ci, evidence = ordinary_storage.prepare_nfs(
                    self.driver, self.instance, self.session, binding)
            if ci['driver_volume_type'] == 'nvmeof':
                realized_ci, evidence, connects, md_plan = ordinary_storage.prepare_nvme(
                    self.driver, ci, binding, self.session, self.original, frontend)
                if evidence is not None and 'array' in evidence:
                    from nova.compute import ordinary_md_restore
                    from nova.privsep import ordinary_md_alias
                    name = evidence['path'][5:]
                    alias = dict(version=1, name=name, alias=ci['data']['alias'],
                        before=ordinary_md_alias.capture(ci['data']['alias'], name))
                    md_plan = dict(version=1, operation_id=self.session.record['id'],
                        host=self.session.record['admitted_host'], bdm_uuid=binding['uuid'],
                        binding=binding, alias=alias, setup=None, evidence=evidence)
                    ordinary_md_restore.plan(self.session.record, md_plan)
                    realized_ci['data']['device_path'] = '/dev/md/' + alias['alias']
            if ci['driver_volume_type'] in ('fibre_channel', 'iscsi'):
                evidence, scsi_connection = ordinary_storage.prepare_scsi(
                    self.driver, self.instance, self.session, binding)
                if evidence is None:
                    realized_ci = copy.deepcopy(ci)
                    realized_ci['data']['device_path'] = (
                        contract.pending_volume_path(binding))
            crypto = ordinary_storage.prepare_crypto(self.driver, self.session,
                                                       binding, evidence, realized_ci)
            if crypto is not None and crypto['mode'] == 'external_new':
                evidence = crypto['raw_evidence']
            actual = self.driver._get_volume_config(self.instance, realized_ci, info,
                image_meta=self.instance.image_meta, flavor=self.instance.flavor)
            actual.boot_order = placeholder.boot_order
            actual.device_addr = placeholder.device_addr
            actual.driver_iommu |= placeholder.driver_iommu
            if frontend is not None:
                actual.serial = frontend['frontend']['serial']
            if crypto is not None and crypto['mode'] == 'native_new':
                if actual.volume_encryption is not None:
                    common.conflict()
                actual.volume_encryption = config.LibvirtConfigGuestDiskEncryption()
                actual.volume_encryption.format = 'luks'
                secret = config.LibvirtConfigGuestDiskEncryptionSecret()
                secret.type, secret.uuid = 'passphrase', crypto['secret_uuid']
                actual.volume_encryption.secret = secret
            if (crypto is not None and crypto['mode'] == 'native_retained' and
                    self.cache.original is not None):
                original = [d for d in self.cache.original.findall('./devices/disk')
                    if d.find('target').get('dev') == actual.target_dev]
                if original:
                    secret = original[0].find('./encryption/secret')
                    if (len(original) != 1 or secret is None or
                            secret.get('uuid') != crypto['secret_uuid']):
                        common.conflict()
            self.guest.devices[self.guest.devices.index(placeholder)] = actual
            plan = dict(bdm_uuid=binding['uuid'],
                kind={'nfs': 'nfs_file', 'rbd': 'rbd_network',
                      'nvmeof': ('nvme_md_restore' if md_plan is not None and md_plan['setup'] is not None else ('nvme_replica_namespace' if evidence is not None and
                          'holders' in evidence else 'nvme_md') if 'volume_replicas' in ci['data'] else 'nvme_namespace'), 'fibre_channel': 'scsi_block',
                      'iscsi': 'scsi_block'}[ci['driver_volume_type']],
                evidence=evidence,
                binding=binding, mapping=info, mount=mounted,
                connection_info=realized_ci, connects=connects,
                scsi_connection=scsi_connection, crypto=crypto, nfs_graph=None,
                xml=etree.tostring(actual.format_dom(), encoding='unicode'))
            if md_plan is not None:
                plan['md_plan'] = md_plan
            if frontend is not None:
                plan['frontend'] = frontend
            if plan['kind'] == 'nfs_file':
                policy = ordinary_nfs_graph.policy(plan)
                plan['nfs_graph'] = dict(policy, before=None)
                if evidence is not None:
                    graph = ordinary_nfs_graph.native.observe(policy['source'], policy['format'],
                        policy['encrypted'], policy['encryption'], evidence['mount'])
                    if ordinary_storage.nfs_reference(self.driver, realized_ci, self.instance.uuid) != evidence:
                        common.conflict()
                    ordinary_nfs_graph.evidence(plan, graph, evidence)
                    plan['nfs_graph']['before'] = graph
            plans.append(plan)
        if {v['bdm_uuid'] for v in plans} != {b['uuid'] for b in
                self.session.bindings if b['connection_info']}:
            common.conflict()
        return plans

    def add_serial(self, guest, index, char_class, log_path):
        node = char_class()
        node.port, node.type = index, 'tcp'
        node.listen_host = CONF.serial_console.proxyclient_address
        node.listen_port = 0  # finite deferred slot, never passed to define
        if index == 0:
            node.log = config.LibvirtConfigGuestCharDeviceLog()
            node.log.file = log_path
        guest.add_device(node)

    def add_disk(self, driver, name, mapping, flavor, image_type, boot_order):
        info = copy.deepcopy(mapping[name])
        unit = None
        if 'unit' in mapping and info['bus'] == 'scsi':
            unit = mapping['unit']
            mapping['unit'] += 1
        backend, frontend, repair, legacy = project_disk(driver, self.instance,
            self.session, name, image_type, info, unit, boot_order,
            self.cache.captured)
        if legacy is not None:
            self.legacy.append(legacy)
        self.cache.select(driver, name, frontend)
        self.disks.append(dict(name=name, backend=backend, mapping=info,
            unit=unit, repair=repair, xml=etree.tostring(frontend.format_dom(),
                                        encoding='unicode')))
        return frontend


class Start:
    def __init__(self, driver, instance, session):
        if not contract.selected(session.record):
            common.conflict()
        self.driver, self.instance, self.session = driver, instance, session
        self.connection = driver._host.get_connection()
        try:
            self.original = driver._host.get_guest(instance)
        except exception.InstanceNotFound:
            self.original = None
        self.before = self.observe_source()
        self.replacement, self.prepared, self.executed = None, None, False

    def observe_source(self):
        if self.original is None:
            try:
                self.driver._host.get_guest(self.instance)
            except exception.InstanceNotFound:
                return None
            common.conflict()
        target = self.original
        live = target.get_xml_desc()
        live_id = target.id
        live_id = live_id if live_id != -1 else None
        config_xml = target.get_xml_desc(dump_inactive=True)
        contract.ordinary_xml.identity(live, target.uuid, live_id)
        value = dict(uuid=target.uuid,
            live_id=live_id,
            raw=target._domain.info()[0], active=bool(target.is_active()),
            persistent=bool(target._domain.isPersistent()),
            config_sha256=contract.xml_digest(config_xml),
            config_xml=config_xml, live_xml=live,
            live_sha256=contract.xml_digest(live))
        contract.source(value, self.instance.uuid)
        return value

    def check(self, scope=None):
        if scope is None:
            self.session.action('check')
        else:
            if scope.session is not self.session:
                common.conflict()
            scope.check_native()
        if self.driver._host.get_connection() is not self.connection:
            common.conflict()
        if self.replacement is None:
            expected = self.before
            stopped = self.session.record['phases'].get('ordinary_stop')
            if stopped is not None and stopped['state'] == 'CONFIRMED':
                expected = common.output(self.session.record,
                                         'ordinary_stop')['after']
            if self.observe_source() != expected:
                common.conflict()

        else:
            defined = self.session.record['phases'].get('ordinary_define')
            if defined is not None and defined['state'] == 'CONFIRMED':
                config = self.replacement.get_xml_desc(dump_inactive=True)
                contract.ordinary_xml.identity(config, self.instance.uuid)
                if contract.ordinary_xml.static_storage_digest(config) != contract.ordinary_xml.static_storage_digest(
                        common.output(self.session.record, 'ordinary_define')['xml']):
                    common.conflict()

    def prepare(self, network, bdi, shares):
        from nova.virt.libvirt import network_adapters
        require_host(self.driver)
        self.check()
        self.network = copy.deepcopy(network)
        self.shares = sorted(shares, key=lambda mapping: mapping.uuid)
        shares = self.shares
        if network:
            network_adapters.qualify_network(network, ordinary=True)
        mdevs = self.retained_mdevs()
        pmem = self.prepare_pmem()
        self.prepared = OrdinaryPreparedGuest(self.driver, self.instance,
            self.session, copy.deepcopy(self.network), bdi, shares,
            self.before['config_xml'] if self.before is not None else None, mdevs)
        self.prepared.frontend = bind_emulator(self.connection,
                                               self.prepared.frontend)
        self.prepared.frontend, cpu_default = resolve_cpu_default(
            self.connection, self.prepared.frontend, self.before,
            self.session.record['id'])
        if cpu_default is not None:
            cpu = config.LibvirtConfigGuestCPU()
            node = contract.ordinary_xml.parse(self.prepared.frontend).find('cpu')
            cpu.parse_dom(node)
            # The generic CPU parser drops disabled host capabilities. This
            # is a guest policy projection, so retain every explicit policy.
            cpu.features = {config.LibvirtConfigGuestCPUFeature(
                feature.get('name'), feature.get('policy', 'require'))
                for feature in node.findall('feature')}
            model = self.driver._cpu_config_to_vcpu_model(cpu,
                self.prepared.instance.vcpu_model)
            self.prepared.outputs['vcpu_model'] = jsonutils.dumps(model.obj_to_primitive())
        if self.before is not None:
            self.prepared.frontend = contract.preserve_addresses(
                self.prepared.frontend, self.before['config_xml'])
        raw_numa = self.session.record['action_receipts']['guest_inputs']['numa']
        cpu_down = self.driver.cpu_api.stop_plan(self.instance,
            jsonutils.loads(raw_numa) if raw_numa is not None else None)
        serial_config = lifecycle_serial.configuration()
        serials = [dict(slot=str(index), frontend=etree.tostring(node,
            encoding='unicode'), host=serial_config['host'],
            range=serial_config['range'], incarnation=serial_config['incarnation'])
            for index, node in enumerate(contract.serial_nodes(
                contract.ordinary_xml.parse(self.prepared.frontend)))]
        self.tpm = ordinary_tpm.Preparation(self)
        self.plan = dict(version=1, profile=contract.PROFILE, mdevs=mdevs, pmem=pmem, tpm=self.tpm.intent,
            serial_config=serial_config, serials=serials,
            serial_release=contract.source_serials(self.before),
            cpu_down=cpu_down,
            cpu_up=dict(cpu_down, governor=CONF.libvirt.cpu_power_governor_high),
            source=self.before, inputs_sha256=common.digest(
                self.session.record['action_receipts']['guest_inputs']),
            frontend=self.prepared.frontend, disks=self.prepared.disks,
            repairs=self.prepared.repairs, volumes=self.prepared.volume_plans,
            legacy=self.prepared.legacy,
            cache=self.prepared.cache.plan(),
            cpu=selected_cpu(self.connection, self.prepared.frontend),
            cpu_default=cpu_default,
            network=dict(data=jsonutils.loads(jsonutils.dumps(self.network)),
                events=contract.network_events(self.network, CONF.vif_plugging_timeout,
                    self.session.record['kind'], CONF.workarounds.
                    wait_for_vif_plugged_event_during_hard_reboot),
                hard_vnic_types=list(CONF.workarounds.
                    wait_for_vif_plugged_event_during_hard_reboot),
                timeout=CONF.vif_plugging_timeout, fatal=CONF.vif_plugging_is_fatal),
            outputs=self.prepared.outputs,
            instance_directory=utils.get_instance_path(self.instance),
            shares=[share_mount.prepare_lifecycle(self.driver, self.instance, mapping, 'mount',
                                                context=self.session.context)
                    for mapping in self.shares])
        self.check_shares()
        self.session.action('prepare_start', self.plan)
        self.check()
        self.tpm.fetch()
        self.check()
        self.secret_values = {}
        for volume in self.plan['volumes']:
            intent = volume['crypto']
            if intent is not None and intent['mode'] in ('native_new', 'external_new'):
                self.secret_values[volume['bdm_uuid']] = ordinary_secret.fetch(
                    self.session.context, intent)
                self.check()

    def check_shares(self):
        share_mount.check_prepared(self.driver, self.instance, self.session,
                                  self.shares, self.plan['shares'])

    def prepare_pmem(self):
        from nova.privsep import ordinary_pmem as native
        from nova.virt import hardware
        ownership = self.session.record['action_receipts']['ordinary_inputs']['pmem_ownership']
        bindings = ordinary_pmem.selected(ownership)
        ordered = self.driver._get_ordered_vpmem_resources(
            self.instance.resources or [], self.instance.flavor)
        if len(ordered) != len(bindings) or len(ordered) != len(hardware.get_vpmems(
                self.instance.flavor)):
            common.conflict()
        result = []
        for index, resource in enumerate(ordered):
            matches = [binding for binding in bindings if (
                binding['provider_uuid'], binding['identifier']) == (
                    resource.provider_uuid, resource.identifier)]
            if len(matches) != 1:
                common.conflict()
            binding = matches[0]
            meta = ordinary_pmem.metadata(binding)
            cached = self.driver._vpmems_by_name.get(resource.identifier)
            if cached is None or {key: getattr(cached, key) for key in meta} != meta:
                common.conflict()
            configured = list(CONF.libvirt.pmem_namespaces)
            ordinary_pmem.configuration(configured, binding)
            result.append(dict(slot=str(index), binding=binding,
                configuration=configured, proof=native.observe(meta)))
        return result

    def check_pmem(self):
        if self.prepare_pmem() != self.plan['pmem']:
            common.conflict()

    def retain_pmem(self, scope):
        from nova.privsep import ordinary_pmem as native
        self.check(scope)
        intent = scope.intent
        if list(CONF.libvirt.pmem_namespaces) != intent['configuration']:
            common.conflict()
        proof = scope.native_call(native.observe, ordinary_pmem.metadata(intent['binding']))
        if proof != intent['proof']:
            common.conflict()
        return dict(outcome='retained', proof=proof)

    def retained_mdevs(self):
        if self.before is None:
            return []
        devices = self.driver._get_mdevs_from_guest_config(self.before['config_xml'])
        if not devices:
            return []
        assigned = self.driver._get_all_assigned_mediated_devices(self.instance)
        expected = {device.uuid: self.instance.uuid for device in devices}
        if assigned != expected or len(expected) != len(devices):
            common.conflict()
        result = []
        for device in devices:
            value = self.driver._get_mediated_device_information(
                utils.mdev_uuid2name(device.uuid))
            node = self.driver._host.device_lookup_by_name(value['dev_id'])
            value = dict(value, xml=node.XMLDesc(0), active=node.isActive())
            contract.mdev_evidence(value)
            if value['uuid'] != device.uuid:
                common.conflict()
            result.append(value)
        return result

    def cpu_power_plan(self, up=False):
        raw = self.session.record['action_receipts']['guest_inputs']['numa']
        plan = self.driver.cpu_api.stop_plan(self.instance,
            jsonutils.loads(raw) if raw is not None else None)
        if up:
            plan['governor'] = CONF.libvirt.cpu_power_governor_high
        return plan

    def cpu_power(self, scope):
        from nova.virt.libvirt.cpu import core
        self.check(scope)
        up = scope.grant['phase'] == 'ordinary_cpu_up'
        if self.cpu_power_plan(up) != scope.intent:
            common.conflict()
        results = []
        for cpu in scope.intent['targets']:
            self.check(scope)
            if scope.intent['strategy'] == 'cpu_state':
                returned = scope.native_call(core.set_online if up else
                                             core.set_offline, cpu)
                observed = scope.native_call(core.get_online, cpu)
            else:
                returned = scope.native_call(core.set_governor, cpu,
                                               scope.intent['governor'])
                observed = scope.native_call(core.get_governor, cpu)
            results.append(dict(cpu=cpu, returned=returned, observed=observed))
        return dict(outcome='completed_best_effort' if results else
                    'not_required', targets=results)

    def stop(self, scope):
        self.check(scope)
        scope.native_call(self.check_pmem)
        self.check_nfs_graphs(scope)
        for volume in self.plan['volumes']:
            if volume['kind'] == 'nvme_md_restore':
                scope.native_call(ordinary_storage.revalidate_md_restore, volume['md_plan']['setup'])
            elif volume['kind'] in ('nvme_md', 'nvme_replica_namespace'):
                self.volume_reference(scope, volume)
        sent = self.before is not None and self.before['active']
        acknowledged = (scope.native_call(self.original._domain.destroy)
                        if sent else None)
        return dict(before=self.before, after=scope.native_call(
            self.observe_source), sent=sent, acknowledged=acknowledged)

    def save(self, scope):
        self.check(scope)
        removed, acknowledged = False, None
        if self.original is not None:
            domain = self.original._domain
            saved = scope.native_call(domain.hasManagedSaveImage, 0)
            if type(saved) is not int or saved not in (0, 1):
                common.conflict()
            if saved:
                removed = True
                acknowledged = scope.native_call(domain.managedSaveRemove, 0)
            if scope.native_call(domain.hasManagedSaveImage, 0) != 0:
                common.conflict()
        return dict(removed=removed, acknowledged=acknowledged,
                    present_after=False)

    def retain(self, scope):
        self.check(scope)
        return dict(scope.intent, outcome='same_owner_retained')

    def directory(self, scope):
        self.check(scope)
        if scope.intent['directory'] != utils.get_instance_path(self.instance):
            common.conflict()
        scope.native_call(fileutils.ensure_tree, scope.intent['directory'])
        return dict(scope.intent, outcome='present')

    def disk(self, scope):
        self.check(scope)
        value = scope.intent
        disk = scope.native_call(self.driver.image_backend.by_name,
            self.instance, value['name'], value['backend'],
            disk_info_mapping=value['mapping'])
        root = etree.fromstring(value['xml'].encode())
        boot = root.find('boot')
        actual = scope.native_call(disk.libvirt_info,
            root.find('driver').get('cache'), self.instance.flavor.extra_specs,
            disk_unit=value['unit'], boot_order=boot.get('order')
            if boot is not None else None)
        self.driver._set_cache_mode(actual)
        return dict(name=value['name'], xml=etree.tostring(actual.format_dom(),
                                                          encoding='unicode'))

    def volume_reference(self, scope, item):
        ci, evidence = copy.deepcopy(item['connection_info']), None
        if item['kind'] == 'nfs_file':
            evidence = scope.native_call(ordinary_storage.nfs_reference,
                self.driver, ci, self.instance.uuid,
                expected=item['evidence'], retain=True, reference=item['mount'])
        elif item['kind'] == 'nvme_replica_namespace':
            evidence = scope.native_call(ordinary_storage.nvme_replica_reference, ci)
            if evidence != item['evidence']:
                common.conflict()
        elif item['kind'] in ('nvme_md', 'nvme_md_restore'):
            from nova.compute import ordinary_md
            evidence = scope.native_call(ordinary_storage.nvme_md_reference, ci)
            expected_evidence = contract.md_volume_evidence(self.session.record, item)
            if ordinary_md.resource(evidence) != ordinary_md.resource(expected_evidence):
                common.conflict()
            if item.get('md_plan') is not None:
                from nova.compute import ordinary_md_restore
                from nova.privsep import ordinary_md_alias
                plan = item['md_plan']
                observed = scope.native_call(ordinary_md_alias.capture,
                    plan['alias']['alias'], plan['alias']['name'])
                if scope.grant['phase'] == 'ordinary_stop':
                    expected = plan['alias']['before']
                else:
                    phase, intent = ordinary_md_restore.steps(self.session.record, plan)[-1]
                    confirmed = ordinary_md_restore._confirmed(self.session.record,
                        phase, intent, ordinary_md_restore._alias_result)
                    if confirmed is None:
                        common.conflict()
                    expected = confirmed['observation']
                if observed != expected:
                    common.conflict()
                ci['data']['device_path'] = '/dev/md/' + plan['alias']['alias']
            else:
                ci['data']['device_path'] = evidence['path']
        elif item['kind'] == 'nvme_namespace':
            source_ci = (item['binding']['connection_info']
                         if item['connects'] else ci)
            evidence = scope.native_call(ordinary_storage.nvme_reference,
                                         source_ci)
            if item['evidence'] is not None and evidence != item['evidence']:
                common.conflict()
            ci['data']['device_path'] = evidence['path']
        elif item['kind'] == 'scsi_block':
            if item['evidence'] is None:
                connected = self.session.record['phase_results'][
                    'ordinary_scsi_connect:' + item['bdm_uuid']]['output']
                contract.scsi_connect_result(item, connected)
                ci = copy.deepcopy(connected['connection_info'])
            evidence = scope.native_call(ordinary_storage.scsi_reference, ci)
            expected = (item['evidence'] if item['evidence'] is not None
                        else connected['evidence'])
            if evidence != expected:
                common.conflict()
        elif item['kind'] != 'rbd_network':
            common.conflict()
        return ci, evidence

    def md_setup(self, scope):
        from nova.compute import ordinary_md
        from nova.privsep import ordinary_md as native
        from nova.privsep import ordinary_md_alias
        self.check(scope)
        value = scope.intent
        request, classified, previous = value['request'], value['classified'], value['previous']
        ci, name, profile = request['binding']['connection_info'], request['name'], request['profile']
        action = scope.grant['phase'].split(':')[0]
        if action == 'ordinary_md_classify':
            from nova.privsep import ordinary_md_profile
            if classified is not None or previous is not None or request.get('initial_namespaces') is None:
                common.conflict()
            namespaces = [scope.native_call(ordinary_storage.nvme_reference, target)
                          for target in ordinary_md.targets(ci)]
            if any(old is not None and old != new for old, new in
                   zip(request['initial_namespaces'], namespaces)):
                common.conflict()
            if (scope.native_call(ordinary_md_profile.capture) != profile or
                    scope.native_call(ordinary_md_alias.capture,
                        request['alias']['alias'], name) != request['alias']['before']):
                common.conflict()
            result = scope.native_call(native.classify_existing, ci, namespaces, name)
            if [scope.native_call(ordinary_storage.nvme_reference, target)
                    for target in ordinary_md.targets(ci)] != namespaces:
                common.conflict()
            return result
        if classified is None:
            common.conflict()
        def current_namespaces():
            observed = [scope.native_call(ordinary_storage.nvme_reference, target)
                        for target in ordinary_md.targets(ci)]
            if observed != classified['namespaces']:
                common.conflict()
        current_namespaces()
        if action == 'ordinary_md_allocate':
            result = scope.native_call(native.allocate, ci, classified, name, profile)
        else:
            if previous is None:
                common.conflict()
            if action == 'ordinary_md_metadata':
                result = scope.native_call(native.select_metadata, ci, classified, name, profile, previous)
            elif action == 'ordinary_md_member':
                result = scope.native_call(native.bind_member, ci, classified, name, profile, previous, value['index'])
            elif action == 'ordinary_md_start':
                result = scope.native_call(native.start_existing, ci, classified, name, profile, previous, request['readonly'])
                result['alias_observation'] = scope.native_call(ordinary_md_alias.capture, request['alias']['alias'], name)
            else:
                common.conflict()
        current_namespaces()
        return result

    def md_alias(self, scope):
        from nova.privsep import ordinary_md_alias
        self.check(scope)
        value = scope.intent
        if value['ready'] is None or value['evidence'] is None:
            common.conflict()
        plan = value['plan']
        if scope.grant['phase'].startswith('ordinary_md_directory:'):
            return scope.native_call(ordinary_md_alias.directory, plan['alias'], value['ready'])
        return scope.native_call(ordinary_md_alias.publish, plan['binding']['connection_info'],
                                 plan['alias'], value['ready'], value['evidence'])

    def nfs_graph(self, scope):
        self.check(scope)
        item = scope.intent
        ci, resource = self.volume_reference(scope, item)
        p = item['nfs_graph']
        graph = scope.native_call(ordinary_nfs_graph.native.observe, p['source'],
                                  p['format'], p['encrypted'], p['encryption'], resource['mount'])
        if self.volume_reference(scope, item) != (ci, resource):
            common.conflict()
        value = dict(resource=resource, graph=graph)
        ordinary_nfs_graph.result(self.session.record, item, value)
        return value

    def current_nfs_graph(self, item, scope=None):
        p = item['nfs_graph']
        if p is None:
            return None
        call = scope.native_call if scope is not None else lambda f, *a, **kw: f(*a, **kw)
        resource = call(ordinary_storage.nfs_reference, self.driver, item['connection_info'],
                        self.instance.uuid, allow_absent=True)
        phase = 'ordinary_nfs_graph:' + item['bdm_uuid']
        if resource is None:
            if p['before'] is not None or phase in self.session.record['phase_results']:
                common.conflict()
            return None
        graph = call(ordinary_nfs_graph.native.observe, p['source'], p['format'],
                     p['encrypted'], p['encryption'], resource['mount'])
        if call(ordinary_storage.nfs_reference, self.driver, item['connection_info'], self.instance.uuid) != resource:
            common.conflict()
        value = dict(resource=resource, graph=graph)
        ordinary_nfs_graph.result(self.session.record, item, value)
        if phase in self.session.record['phase_results']:
            ordinary_nfs_graph.confirmed(self.session.record, item, value)
        return graph

    def check_nfs_graphs(self, scope=None):
        for item in self.plan['volumes']:
            self.current_nfs_graph(item, scope)

    def secret_header(self, scope):
        from nova.privsep import ordinary_luks
        self.check(scope)
        intent = scope.intent
        item = next(v for v in self.plan['volumes']
                    if v['bdm_uuid'] == intent['bdm_uuid'])
        ci, evidence = self.volume_reference(scope, item)
        proof = None
        graph = self.current_nfs_graph(item, scope)
        if graph is not None:
            proof = ordinary_nfs_graph.top_header(graph)
        elif intent['header_kind'] != 'network_no_local_header':
            proof = scope.native_call(ordinary_luks.inspect,
                ci['data']['device_path'], contract.native_header_reader(intent),
                intent['encryption'])
        if self.volume_reference(scope, item) != (ci, evidence):
            common.conflict()
        volume = dict(bdm_uuid=item['bdm_uuid'], kind=item['kind'],
            xml=contract.volume_xml(item, ci, graph), outcome=contract.volume_outcome(item),
            connection_info=ci, evidence=evidence)
        if item['nfs_graph'] is not None:
            volume['nfs_graph'] = graph
        result = dict(volume=volume, header=proof)
        contract.secret_result(self.session.record,
            'ordinary_secret_header:' + item['bdm_uuid'], intent, result)
        return result

    def secret_define(self, scope):
        if not contract.same_secret_header(self.secret_header(scope), common.output(
                self.session.record, 'ordinary_secret_header:' + scope.intent['bdm_uuid'])):
            common.conflict()
        return ordinary_secret.define(self.connection, scope)

    def secret_value(self, scope):
        defined = common.output(self.session.record,
            'ordinary_secret_define:' + scope.intent['bdm_uuid'])
        contract.secret_result(self.session.record,
            'ordinary_secret_define:' + scope.intent['bdm_uuid'], scope.intent, defined)
        if not contract.same_secret_header(self.secret_header(scope), common.output(
                self.session.record, 'ordinary_secret_header:' + scope.intent['bdm_uuid'])):
            common.conflict()
        return ordinary_secret.value(self.connection, scope,
            self.secret_values.pop(scope.intent['bdm_uuid']))

    def crypto_header(self, scope):
        from nova.privsep import ordinary_crypt
        self.check(scope)
        intent = scope.intent
        evidence = scope.native_call(ordinary_storage.scsi_reference, intent['raw_ci'])
        header = scope.native_call(ordinary_crypt.observe, intent['publication']['raw'],
                                  'block', intent['encryption'], intent['profile'])
        if (evidence != intent['raw_evidence'] or scope.native_call(
                ordinary_storage.scsi_reference, intent['raw_ci']) != evidence or
                scope.native_call(ordinary_crypt.inspect_link, intent['publication']) != intent['link_before']):
            common.conflict()
        crypto_contract.header_evidence(header, intent['raw_ci'], evidence,
                                        intent['encryption'], intent['profile'])
        if header != intent['header_before']:
            common.conflict()
        return header

    def crypto_open(self, scope):
        from nova.privsep import ordinary_crypt
        intent = scope.intent
        header = self.crypto_header(scope)
        if header != common.output(self.session.record, 'ordinary_crypto_header:' + intent['bdm_uuid']):
            common.conflict()
        opened = scope.native_call(ordinary_crypt.open_mapping, intent['profile'],
            header, intent['publication'], intent['encryption'],
            self.secret_values.pop(intent['bdm_uuid']))
        ci = copy.deepcopy(intent['raw_ci'])
        ci['data']['device_path'] = intent['publication']['mapper']
        evidence = scope.native_call(ordinary_storage.scsi_reference, ci)
        result = dict(opened=opened, evidence=evidence)
        crypto_contract.opened(result, intent)
        return result

    def crypto_link(self, scope):
        from nova.privsep import ordinary_crypt
        self.check(scope)
        intent = scope.intent
        opened = common.output(self.session.record, 'ordinary_crypto_open:' + intent['bdm_uuid'])
        crypto_contract.opened(opened, intent)
        ci = copy.deepcopy(intent['raw_ci'])
        ci['data']['device_path'] = intent['publication']['mapper']
        if scope.native_call(ordinary_storage.scsi_reference, ci) != opened['evidence']:
            common.conflict()
        if scope.grant['phase'].startswith('ordinary_crypto_unlink:'):
            return scope.native_call(ordinary_crypt.unlink_raw_link, intent['publication'], intent['link_before'])
        before = intent['link_before']
        if before.get('target') == intent['publication']['raw']:
            before = common.output(self.session.record, 'ordinary_crypto_unlink:' + intent['bdm_uuid'])
        return scope.native_call(ordinary_crypt.publish_link, intent['publication'], before)

    def volume(self, scope):
        self.check(scope)
        item = scope.intent
        if item['crypto'] is not None and item['crypto']['mode'] == 'external_new':
            from nova.privsep import ordinary_crypt
            crypto = item['crypto']
            ci = copy.deepcopy(item['connection_info'])
            ci['data']['device_path'] = crypto['publication']['link']
            link = common.output(self.session.record, 'ordinary_crypto_link:' + item['bdm_uuid'])
            if scope.native_call(ordinary_crypt.inspect_link, crypto['publication']) != link:
                common.conflict()
            evidence = scope.native_call(ordinary_storage.scsi_reference, ci)
        else:
            ci, evidence = self.volume_reference(scope, item)
        if item['crypto'] is not None and item['crypto']['mode'] == 'native_new':
            from nova.compute import volume_secret_contract
            volume_secret_contract.initialized(self.session.record, item)
        actual = scope.native_call(self.driver._get_volume_config,
            self.prepared.instance, ci, item['mapping'],
            image_meta=self.prepared.instance.image_meta,
            flavor=self.prepared.instance.flavor)
        graph = self.current_nfs_graph(item, scope)
        expected_xml = contract.volume_xml(item, ci)
        realized_xml = contract.volume_xml(item, ci, graph)
        root = etree.fromstring(expected_xml.encode())
        boot = root.find('boot')
        actual.boot_order = boot.get('order') if boot is not None else None
        if 'frontend' in item:
            actual.serial = item['frontend']['frontend']['serial']
        if contract.disk_digest(etree.tostring(actual.format_dom(),
                encoding='unicode')) != contract.disk_digest(expected_xml):
            common.conflict()
        result = dict(bdm_uuid=item['bdm_uuid'], kind=item['kind'],
            xml=realized_xml, outcome=contract.volume_outcome(item),
            connection_info=ci, evidence=evidence)
        if item['nfs_graph'] is not None:
            result['nfs_graph'] = graph
        return result

    def image_repair(self, scope):
        self.check(scope)
        action = scope.grant['phase'].split(':', 1)[0]
        item = scope.intent
        validate_repair_paths(self.session, self.instance, item)
        if action == 'ordinary_image_fetch':
            with scope.native_call(open, item['stage'], 'xb') as stream:
                with lockutils.lock('ordinary-image-' +
                        self.session.record['id']):
                    scope.native_call(images.IMAGE_API.download,
                        self.session.context, item['image_id'],
                        data=RetainedDownload(stream),
                        trusted_certs=self.prepared.trusted_certs)
                scope.native_call(stream.flush)
                scope.native_call(os.fsync, stream.fileno())
            return dict(file=file_identity(item['stage']))
        fetched = common.output(self.session.record,
                                'ordinary_image_fetch:' + item['slot'])['file']
        if file_identity(item['stage']) != fetched:
            common.conflict()
        if action == 'ordinary_image_verify':
            force_format = None
            if not CONF.workarounds.disable_deep_image_inspection:
                force_format = scope.native_call(images.do_image_deep_inspection,
                    item['image'], item['image_id'], item['stage'])
            info = scope.native_call(images.qemu_img_info, item['stage'])
            if (info.file_format is None or
                    force_format is not None and
                    info.file_format != force_format or
                    info.backing_file is not None or
                    (info.format_specific or {}).get('data', {}).get('data-file')
                    is not None):
                common.conflict()
            if info.file_format == 'vmdk':
                scope.native_call(images.check_vmdk_image, item['image_id'], info)
            return dict(file=fetched, format=info.file_format,
                        virtual_size=int(info.virtual_size))
        verified = common.output(self.session.record,
                                 'ordinary_image_verify:' + item['slot'])
        if action == 'ordinary_image_convert':
            if verified['format'] == 'raw' or not CONF.force_raw_images:
                return dict(file=fetched, path=item['stage'],
                            format=verified['format'])
            converted = item['stage'] + '.converted'
            # Exclusive reservation prevents reuse of any prior output inode.
            with scope.native_call(open, converted, 'xb'):
                pass
            scope.native_call(processutils.execute, 'qemu-img', 'convert',
                '-t', 'writeback', '-O', 'raw', '-f', verified['format'],
                item['stage'], converted, attempts=1, raise_timeout=True)
            with scope.native_call(open, converted, 'rb') as stream:
                scope.native_call(os.fsync, stream.fileno())
            info = scope.native_call(images.qemu_img_info, converted)
            if info.file_format != 'raw' or info.backing_file is not None:
                common.conflict()
            return dict(file=file_identity(converted), path=converted,
                        format='raw')
        converted = common.output(self.session.record,
                                  'ordinary_image_convert:' + item['slot'])
        if action != 'ordinary_image_publish':
            common.conflict()
        if file_identity(converted['path']) != converted['file']:
            common.conflict()
        directory = os.path.dirname(item['target'])
        scope.native_call(fileutils.ensure_tree, directory)
        with lockutils.lock(os.path.basename(item['target']),
                external=True, lock_path=os.path.join(CONF.instances_path,
                                                      'locks')):
            published = scope.native_call(publish_image, converted['path'],
                item['target'], converted['file'])
            scope.native_call(imagebackend._update_utime_ignore_eacces,
                              item['target'])
        return dict(target=item['target'], file=published)

    def legacy_repair(self, scope):
        self.check(scope)
        item = scope.intent
        if (item['stage'] != repair_stage(self.session, self.instance,
                item['slot'] + '.legacy') or item['resize_filesystem'] is not
                CONF.resize_fs_using_block_device):
            common.conflict()
        for path in (item['source'], item['target'], item['stage']):
            validate_local_path(path)
        action = scope.grant['phase'].split(':', 1)[0]
        if action == 'ordinary_legacy_copy':
            expected = item['source_file']
            if expected is None:
                expected = common.output(self.session.record,
                    'ordinary_image_publish:' + item['slot'])['file']
            if file_identity(item['source']) != expected:
                common.conflict()
            if not CONF.workarounds.disable_deep_image_inspection:
                inspector = scope.native_call(images.get_image_format,
                                              item['source'])
                scope.native_call(inspector.safety_check)
            info = scope.native_call(images.qemu_img_info, item['source'])
            if info.file_format not in ('raw', 'qcow2') or info.backing_file:
                common.conflict()
            with scope.native_call(open, item['stage'], 'xb'):
                pass
            scope.native_call(utils.copy_image, item['source'], item['stage'])
            actual = file_identity(item['stage'])
            if any(actual[key] != expected[key] for key in ('size', 'sha256')):
                common.conflict()
            return dict(file=actual, format=info.file_format,
                        virtual_size=int(info.virtual_size))
        copied = common.output(self.session.record,
                               'ordinary_legacy_copy:' + item['slot'])
        if action == 'ordinary_legacy_extend':
            if file_identity(item['stage']) != copied['file']:
                common.conflict()
            if copied['virtual_size'] < item['size']:
                scope.native_call(processutils.execute, 'qemu-img', 'resize',
                    '-f', copied['format'], item['stage'], item['size'],
                    attempts=1, raise_timeout=True)
            info = scope.native_call(images.qemu_img_info, item['stage'])
            if (info.file_format != copied['format'] or info.backing_file or
                    info.virtual_size != max(item['size'],
                                              copied['virtual_size'])):
                common.conflict()
            return dict(file=file_identity(item['stage']),
                format=info.file_format, virtual_size=int(info.virtual_size))
        if action.startswith('ordinary_legacy_fs_'):
            return self.legacy_filesystem(scope, action, item, copied)
        if action != 'ordinary_legacy_publish':
            common.conflict()
        extended = common.output(self.session.record,
            ('ordinary_legacy_fs_restore:' if item['resize_filesystem'] else
             'ordinary_legacy_extend:') + item['slot'])
        published_stage = extended.get('path', item['stage'])
        if file_identity(published_stage) != extended['file']:
            common.conflict()
        with lockutils.lock(os.path.basename(item['target']), external=True,
                lock_path=os.path.join(CONF.instances_path, 'locks')):
            actual = scope.native_call(publish_image, published_stage,
                item['target'], extended['file'])
            scope.native_call(imagebackend._update_utime_ignore_eacces,
                              item['source'])
        return dict(target=item['target'], file=actual)

    def legacy_filesystem(self, scope, action, item, copied):
        read = lambda name: common.output(self.session.record,
            'ordinary_legacy_' + name + ':' + item['slot'])
        extended = read('extend')
        growth = copied['virtual_size'] < item['size']
        if action == 'ordinary_legacy_fs_prepare':
            path, image_format = item['stage'], copied['format']
            if file_identity(path) != extended['file']:
                common.conflict()
            if growth and copied['format'] == 'qcow2':
                path, image_format = path + '.fs.raw', 'raw'
                convert_private(scope, item['stage'], path, 'qcow2', 'raw',
                                extended['virtual_size'])
            return dict(file=file_identity(path), path=path, format=image_format,
                virtual_size=extended['virtual_size'], prepared=growth)
        prepared = read('fs_prepare')
        if action == 'ordinary_legacy_fs_restore':
            checked, resized = read('fs_check'), read('fs_resize')
            if file_identity(resized['path']) != resized['file']:
                common.conflict()
            if copied['format'] == 'qcow2' and checked['sent']:
                path = item['stage'] + '.fs.restored'
                convert_private(scope, resized['path'], path, 'raw', 'qcow2',
                                extended['virtual_size'])
            else:
                path = item['stage']
                expected = resized if copied['format'] == 'raw' else extended
                if file_identity(path) != expected['file']:
                    common.conflict()
            info = scope.native_call(images.qemu_img_info, path)
            if (info.file_format != copied['format'] or info.backing_file or
                    info.virtual_size != extended['virtual_size']):
                common.conflict()
            with scope.native_call(open, path, 'rb') as stream:
                scope.native_call(os.fsync, stream.fileno())
            return dict(file=file_identity(path), path=path,
                        format=copied['format'], virtual_size=int(info.virtual_size))
        if action == 'ordinary_legacy_fs_probe':
            before, sent, command = prepared, growth, ['e2label']
        elif action == 'ordinary_legacy_fs_check':
            before = read('fs_probe')
            sent, command = before['applicable'], ['e2fsck', '-fp']
        elif action == 'ordinary_legacy_fs_resize':
            before = read('fs_check')
            sent = before['sent'] and before['exit_code'] in (0, 1, 2)
            command = ['resize2fs']
        else:
            common.conflict()
        path = before['path']
        if file_identity(path) != before['file']:
            common.conflict()
        code = (scope.native_call(settled_image_command, command + [path])
                if sent else None)
        result = dict(file=file_identity(path), path=path, sent=sent,
                      exit_code=code)
        if action == 'ordinary_legacy_fs_probe':
            result.update(applicable=sent and code == 0, superblock=None)
            if sent and code != 0:
                # A utility failure is not a filesystem classification.
                # Require independent complete reads from the same inode.
                result['superblock'] = scope.native_call(no_primary_ext_superblock,
                    path, before['file'])
        return result

    def serial_allocate(self, scope):
        self.check(scope)
        entry = scope.intent
        port = lifecycle_serial.acquire(scope, entry)
        return dict(slot=entry['slot'], host=entry['host'], port=port,
                    incarnation=entry['incarnation'], frontend=entry['frontend'])

    def serial_release(self, scope):
        self.check(scope)
        current = self.observe_source()
        if current is not None and current['active']:
            common.conflict()
        scope.native_call(lifecycle_serial.release, scope, scope.intent)
        return dict(endpoint=scope.intent, outcome='released')

    def serial_current(self):
        if lifecycle_serial.configuration() != self.plan['serial_config']:
            common.conflict()
        for entry in self.plan['serials']:
            phase = 'ordinary_serial:' + entry['slot']
            if phase not in self.session.record['phase_results']:
                continue
            value = common.output(self.session.record, phase)
            lifecycle_serial.current(self.instance.uuid, value['host'],
                                     value['port'], value['incarnation'])

    def define(self, scope):
        self.check(scope)
        self.tpm.ready()
        self.tpm.current(scope)
        scope.native_call(self.check_pmem)
        self.check_nfs_graphs(scope)
        self.prepared.frontend = contract.realized_frontend(self.session.record)
        self.replacement = scope.native_call(guest.Guest.create,
            self.prepared.frontend, self.driver._host)
        return dict(uuid=self.replacement.uuid,
            xml=scope.native_call(self.replacement.get_xml_desc,
                                  dump_inactive=True),
            active=bool(scope.native_call(self.replacement.is_active)))

    def run_identity(self):
        target = self.replacement
        xml = target.get_xml_desc()
        live_id = target.id
        contract.ordinary_xml.identity(xml, target.uuid, live_id)
        config_xml = target.get_xml_desc(dump_inactive=True)
        contract.ordinary_xml.identity(config_xml, target.uuid)
        return dict(uuid=target.uuid, raw=target._domain.info()[0],
            active=bool(target.is_active()), live_id=live_id,
            storage_ids=contract.ordinary_xml.storage_ids(xml, config_xml))

    def launch(self, scope):
        self.check(scope)
        self.tpm.ready()
        self.tpm.current(scope)
        scope.native_call(self.check_pmem)
        self.check_nfs_graphs(scope)
        target = self.replacement
        if (target is None or scope.native_call(target.is_active) or
                scope.native_call(target._domain.hasManagedSaveImage, 0) or
                not contract.ordinary_xml.matches(
                    self.prepared.frontend, scope.native_call(target.get_xml_desc,
                    dump_inactive=True), self.plan['cpu'])):
            common.conflict()
        scope.native_call(target.launch, pause=bool(self.plan['network']['events']))
        return scope.native_call(self.run_identity)

    def vifs(self, scope):
        from nova.virt.libvirt import network_adapters
        self.check(scope)
        driver = network_adapters.driver_for_interface(self.driver, scope)
        if scope.grant['phase'] == 'ordinary_unplug':
            driver.unplug_vifs(self.instance, self.network)
        else:
            driver.plug_vifs(self.instance, self.network)
        return dict(network_sha256=common.digest(self.network))

    def event_error(self, event, instance):
        self.event_failed = True
        if self.plan['network']['fatal']:
            raise exception.VirtualInterfaceCreateException()

    def register_events(self, scope):
        self.check(scope)
        self.event_failed = False
        self.event_waiter = self.driver.virtapi.wait_for_instance_event(
            self.instance, [tuple(event) for event in scope.intent['events']],
            deadline=scope.intent['timeout'], error_callback=self.event_error)
        scope.native_call(self.event_waiter.__enter__)
        return dict(events=scope.intent['events'], registered=True)

    def wait_events(self, scope):
        self.check(scope)
        if scope.native_call(self.run_identity) != common.output(
                self.session.record, 'ordinary_launch'):
            common.conflict()

        def wait():
            outcome = 'completed'
            try:
                self.event_waiter.__exit__(None, None, None)
                if self.event_failed:
                    outcome = 'nonfatal_failure'
            except eventlet.timeout.Timeout:
                outcome = ('fatal_timeout' if scope.intent['fatal'] else
                           'nonfatal_timeout')
            except exception.VirtualInterfaceCreateException:
                if not scope.intent['fatal']:
                    raise
                outcome = 'fatal_failure'
            return dict(outcome=outcome)
        return scope.native_call(wait)

    def resume(self, scope):
        self.check(scope)
        if (common.output(self.session.record, 'ordinary_events_wait')['outcome']
                not in ('completed', 'nonfatal_failure', 'nonfatal_timeout') or
                scope.native_call(self.run_identity) != common.output(
                    self.session.record, 'ordinary_launch')):
            common.conflict()
        scope.native_call(self.replacement.resume)
        return scope.native_call(self.run_identity)

    def observe(self, scope):
        self.check(scope)
        value = dict(run=scope.native_call(self.run_identity),
            live=scope.native_call(self.replacement.get_xml_desc),
            config=scope.native_call(self.replacement.get_xml_desc,
                                     dump_inactive=True))
        if scope.native_call(self.run_identity) != value['run']:
            common.conflict()
        return value

    def metadata(self, scope):
        self.check(scope)
        expected = common.output(self.session.record, 'ordinary_observe')['run']
        if scope.native_call(self.run_identity) != expected:
            common.conflict()
        macs = {address: scope.native_call(metadata_pci_mac, address)
                for address in contract.ordinary_metadata.pci_keys(self.session.record)}
        value = contract.ordinary_metadata.project(self.session.record, macs,
                                                    driver=self.driver)
        if scope.native_call(self.run_identity) != expected:
            common.conflict()
        return dict(device_metadata=value, pci_macs=macs)

    def execute(self):
        if self.executed or self.prepared is None:
            common.conflict()
        self.executed = True
        self.check_cpu()
        self.check_pmem()
        self.check_nfs_graphs()
        self.tpm.current()
        self.check_shares()
        for volume in self.plan['volumes']:
            if volume['crypto'] is not None:
                ordinary_storage.revalidate_crypto(self.driver, self.session,
                                                    volume['crypto'])
        helpers = dict(ordinary_stop=self.stop, ordinary_save=self.save,
            ordinary_cpu_down=self.cpu_power, ordinary_cpu_up=self.cpu_power,
            ordinary_retain=self.retain, ordinary_directory=self.directory,
            ordinary_define=self.define, ordinary_launch=self.launch,
            ordinary_observe=self.observe, ordinary_metadata=self.metadata,
            ordinary_unplug=self.vifs,
            ordinary_plug=self.vifs, ordinary_events_register=self.register_events,
            ordinary_events_wait=self.wait_events, ordinary_resume=self.resume)
        for index in range(len(contract.phases(self.session.record))):
            phase, intent = contract.phases(self.session.record)[index]
            self.check()
            if self.retained_mdevs() != self.plan['mdevs']:
                common.conflict()
            if (self.cpu_power_plan() != self.plan['cpu_down'] or
                    self.cpu_power_plan(True) != self.plan['cpu_up']):
                common.conflict()
            if (jsonutils.loads(jsonutils.dumps(self.network)) !=
                    self.plan['network']['data'] or
                    list(CONF.workarounds.wait_for_vif_plugged_event_during_hard_reboot) !=
                    self.plan['network']['hard_vnic_types'] or
                    (CONF.vif_plugging_timeout, CONF.vif_plugging_is_fatal) !=
                    (self.plan['network']['timeout'], self.plan['network']['fatal'])):
                common.conflict()
            if phase in ('ordinary_stop', 'ordinary_define', 'ordinary_launch'):
                self.tpm.current()
                self.check_shares()
                self.check_pmem()
                self.check_cpu()
            self.serial_current()
            self.prepared.cache.current(self.driver)
            if phase in cache_contract.PHASES:
                helper = self.prepared.cache.execute
            elif phase.startswith('ordinary_serial_release:'):
                helper = self.serial_release
            elif phase.startswith('ordinary_serial:'):
                helper = self.serial_allocate
            elif phase.startswith('ordinary_pmem:'):
                helper = self.retain_pmem
            elif phase.startswith('share_directory:'):
                helper = share_mount.create_directory
            elif phase.startswith('mount:'):
                mapping = next(item for item in self.shares if 'mount:' + item.uuid == phase)
                helper = share_mount.mount_helper(self.driver, self.session.context,
                    self.instance, mapping, intent)
            elif phase.startswith(('ordinary_md_directory:', 'ordinary_md_alias:')):
                helper = self.md_alias
            elif phase.startswith('ordinary_md_'):
                helper = self.md_setup
            elif phase.startswith('ordinary_mount:'):
                helper = lambda scope: ordinary_storage.mount_nfs(
                    self.driver, self.instance, scope)
            elif phase.startswith('ordinary_nfs_graph:'):
                helper = self.nfs_graph
            elif phase.startswith('ordinary_connect:'):
                helper = lambda scope: ordinary_storage.connect_nvme(
                    self.driver, scope)
            elif phase.startswith('ordinary_scsi_connect:'):
                helper = lambda scope: ordinary_storage.connect_scsi(
                    self.driver, scope)
            elif phase.startswith('ordinary_tpm_'):
                helper = self.tpm.execute
            elif phase.startswith('ordinary_secret_'):
                ordinary_storage.revalidate_crypto(self.driver, self.session, intent)
                helper = {'ordinary_secret_header': self.secret_header,
                          'ordinary_secret_define': self.secret_define,
                          'ordinary_secret_value': self.secret_value}[
                              phase.split(':', 1)[0]]
            elif phase.startswith('ordinary_crypto_'):
                ordinary_storage.revalidate_crypto(self.driver, self.session, intent)
                helper = {'ordinary_crypto_header': self.crypto_header,
                          'ordinary_crypto_open': self.crypto_open,
                          'ordinary_crypto_unlink': self.crypto_link,
                          'ordinary_crypto_link': self.crypto_link}[phase.split(':', 1)[0]]
            elif phase.startswith('ordinary_crypto:'):
                ordinary_storage.revalidate_crypto(self.driver, self.session,
                                                    intent)
                helper = lambda scope: ordinary_storage.retain_crypto(
                    self.driver, scope)
            elif phase.startswith('ordinary_volume:'):
                helper = self.volume
            elif phase.startswith('ordinary_legacy_'):
                helper = self.legacy_repair
            elif phase.startswith('ordinary_image_'):
                helper = self.image_repair
            else:
                helper = self.disk if phase.startswith('ordinary_disk:') else (
                    helpers[phase])
            outcome = self.session.native(phase, intent, helper, self.instance)
            if (phase == 'ordinary_events_wait' and
                    outcome['outcome'].startswith('fatal_')):
                raise exception.VirtualInterfaceCreateException()
        self.check()
        return self.session.action('finish_start')

    def check_cpu(self):
        current = selected_cpu(self.connection, self.plan['frontend'])
        if current != self.plan['cpu']:
            common.conflict()
        value = self.plan['cpu_default']
        if value is not None and value['source'] == 'query' and (
                observe_cpu_default(self.connection, self.session.record['id'],
                    value['selected'], current['capabilities']) != value['default']):
            common.conflict()


class RetainedDownload:
    """Keep the supplied exclusive file on a rejected signature or timeout.

    Passing data (no dest_path) selects Glance's streaming/verifier path and
    prevents direct-download handlers from replacing or deleting the stage.
    """
    def __init__(self, stream):
        self.stream = stream

    def write(self, data):
        return self.stream.write(data)

    def truncate(self, size):
        # Glance requests truncation on InvalidSignature. The caller raises
        # that error and retains the rejected bytes under its unresolved owner.
        return self.stream.tell()


def file_identity(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, 'rb') as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            common.conflict()
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
        after = os.fstat(stream.fileno())
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
            after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
        common.conflict()
    return dict(dev=after.st_dev, ino=after.st_ino, size=after.st_size,
                sha256=digest.hexdigest())


def repair_stage(session, instance, slot):
    return os.path.join(utils.get_instance_path(instance),
        'ordinary-' + session.record['id'] + '-' + str(
            session.owner['generation']) + '-' + slot + '.stage')


def project_disk(driver, instance, session, name, image_type, mapping,
                 unit, boot, cache_mode):
    backend = driver.image_backend.backend(image_type)
    if backend not in (imagebackend.Flat, imagebackend.Qcow2):
        selected, frontend = driver.image_backend.guest_projection(instance,
            name, image_type, mapping, cache_mode,
            instance.flavor.extra_specs, unit, boot)
        return selected, frontend, None, None
    path = os.path.join(utils.get_instance_path(instance), name)
    info = images.qemu_img_info(path)
    if info.file_format not in ('raw', 'qcow2'):
        common.conflict()
    projection = object.__new__(backend)
    projection.disk_name = name
    imagebackend.Image.__init__(projection, path, 'file', info.file_format,
                                disk_info_mapping=mapping)
    projection.driver_io = ('native' if CONF.preallocate_images == 'space'
                            else None)
    frontend = projection.libvirt_info(cache_mode,
        instance.flavor.extra_specs, disk_unit=unit, boot_order=boot)
    repair, legacy = None, None
    if info.file_format == 'qcow2' and info.backing_file is not None:
        backing = os.path.abspath(os.path.join(os.path.dirname(path),
                                              info.backing_file))
        if not os.path.exists(backing) and session.context.auth_token is not None:
            cache = os.path.abspath(os.path.join(CONF.instances_path,
                                      CONF.image_cache.subdirectory_name))
            expected = os.path.join(cache, nova_utils.get_hash_str(
                instance.image_ref))
            base = expected
            if name != 'disk':
                raise exception.DeviceMutationUnsupported()
            if backing != base:
                prefix, separator, suffix = backing.rpartition('_')
                if (prefix != base or not separator or not suffix.isdigit() or
                        str(int(suffix)) != suffix or int(suffix) <= 0):
                    common.conflict()
                legacy = dict(slot=name, source=base, target=backing,
                    stage=repair_stage(session, instance, name + '.legacy'),
                    size=int(suffix) * 1024 ** 3,
                    resize_filesystem=CONF.resize_fs_using_block_device,
                    source_file=file_identity(base) if os.path.exists(base)
                    else None)
                if legacy['resize_filesystem'] and ('?' in legacy['stage'] or
                        not os.path.isabs(legacy['stage'])):
                    raise exception.DeviceMutationUnsupported()
                for target in (base, backing, legacy['stage']):
                    validate_local_path(target)
            if not os.path.exists(base):
                image = preflight_image(session.context, instance.image_ref,
                                        instance.trusted_certs)
                repair = dict(slot=name, image_id=instance.image_ref,
                    image=image, target=base,
                    stage=repair_stage(session, instance, name),
                    backing_file=info.backing_file,
                    disk_path=path, virtual_size=int(info.virtual_size))
    return ('flat' if backend is imagebackend.Flat else 'qcow2', frontend,
            repair, legacy)



def metadata_pci_mac(address):
    """A definite missing net directory is absence; permission/I/O is not."""
    path = '/sys/bus/pci/devices/' + address + '/physfn/net'
    try:
        names = os.listdir(path)
    except FileNotFoundError:
        return None
    if not names:
        return None
    name = names[-1]
    if not name or name in ('.', '..') or '/' in name:
        common.conflict()
    target = os.path.join(path, name, 'address')
    with open(target) as stream:
        before = os.fstat(stream.fileno())
        mac = stream.read(4096).strip().lower()
        after = os.stat(target)
    if ((before.st_dev, before.st_ino) != (after.st_dev, after.st_ino) or
            os.listdir(path) != names):
        common.conflict()
    return mac


def publish_image(source, target, expected):
    """EEXIST is a definite no-send outcome, never an ambiguous retry."""
    try:
        os.link(source, target)
    except FileExistsError:
        pass
    actual = file_identity(target)
    if any(actual[key] != expected[key] for key in ('size', 'sha256')):
        common.conflict()
    return actual


def preflight_image(context, image_id, trusted_certs):
    """Read required metadata and certificate capabilities before power effects.

    Download still performs its own verifier and validates the actual stream.
    This early read cannot authorize publishing unverified downloaded bytes.
    """
    image = images.IMAGE_API.get(context, image_id)
    if (image.get('id') != image_id or
            not isinstance(image.get('disk_format'), str) or
            type(image.get('size')) is not int or image['size'] < 0):
        common.conflict()
    if (trusted_certs or CONF.glance.verify_glance_signatures or
            CONF.glance.enable_certificate_validation and
            CONF.glance.default_trusted_certificate_ids):
        service, ident = images.IMAGE_API._get_session_and_image_id(
            context, image_id)
        service._get_verifier(context, ident, trusted_certs)
    return image


def validate_repair_paths(session, instance, item):
    if item['stage'] != repair_stage(session, instance, item['slot']):
        common.conflict()
    if item['slot'] in ('kernel', 'ramdisk'):
        expected = os.path.join(utils.get_instance_path(instance), item['slot'])
        image_id = getattr(instance, item['slot'] + '_id')
    elif item['slot'] == 'disk':
        expected = os.path.join(CONF.instances_path,
            CONF.image_cache.subdirectory_name,
            nova_utils.get_hash_str(instance.image_ref))
        image_id = instance.image_ref
        if item['disk_path'] != os.path.join(
                utils.get_instance_path(instance), 'disk'):
            common.conflict()
    else:
        common.conflict()
    if item['target'] != os.path.abspath(expected) or item['image_id'] != image_id:
        common.conflict()
    for path in (item['target'], item['stage'], item['stage'] + '.converted'):
        validate_local_path(path)


def validate_local_path(path):
    """Configured instance root is authority; symlink children are not."""
    root = os.path.abspath(CONF.instances_path)
    path = os.path.abspath(path)
    if os.path.commonpath((root, path)) != root or path == root:
        common.conflict()
    current = root
    parts = os.path.relpath(path, root).split(os.sep)
    for index, part in enumerate(parts):
        current = os.path.join(current, part)
        try:
            observed = os.lstat(current)
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(observed.st_mode) or (index < len(parts) - 1 and
                not stat.S_ISDIR(observed.st_mode)):
            common.conflict()


def settled_image_command(argv):
    try:
        processutils.execute(*argv, attempts=1, raise_timeout=True,
                             check_exit_code=[0])
    except processutils.ProcessExecutionError as exc:
        if type(exc.exit_code) is not int or not 0 <= exc.exit_code <= 255:
            raise
        return exc.exit_code
    return 0


def convert_private(scope, source, target, input_format, output_format, size):
    validate_local_path(target)
    if input_format not in ('raw', 'qcow2') or output_format not in ('raw', 'qcow2'):
        common.conflict()
    with scope.native_call(open, target, 'xb'):
        pass
    scope.native_call(processutils.execute, 'qemu-img', 'convert', '-t',
        'writeback', '-O', output_format, '-f', input_format, source, target,
        attempts=1, raise_timeout=True)
    with scope.native_call(open, target, 'rb') as stream:
        scope.native_call(os.fsync, stream.fileno())
    info = scope.native_call(images.qemu_img_info, target)
    if (info.file_format != output_format or info.backing_file or
            info.virtual_size != size or (info.format_specific or {}).get(
                'data', {}).get('data-file') is not None):
        common.conflict()


def no_primary_ext_superblock(path, expected):
    """Witness absence of this probe's primary magic, not all ext backups."""
    if not os.path.isabs(path) or '?' in path:
        common.conflict()
    if file_identity(path) != expected:
        common.conflict()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        selected = os.fstat(fd)
        if (not stat.S_ISREG(selected.st_mode) or selected.st_dev != expected[
                'dev'] or selected.st_ino != expected['ino']):
            common.conflict()
        data = os.pread(fd, 1024, 1024)
        if len(data) != 1024 or data[56:58] == b'\x53\xef':
            common.conflict()
        result = dict(offset=1024, length=1024,
            sha256=hashlib.sha256(data).hexdigest(), magic=data[56:58].hex())
    finally:
        os.close(fd)
    if file_identity(path) != expected:
        common.conflict()
    return result
