# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""One retained stop invocation for the qualified libvirt10/QEMU8.2 profile.

The live XML ID is an observation, NOT atomic destroy-if-incarnation. Task7
must qualify installed/vendor behavior and exclude/drain every other lifecycle
writer for the entire invocation. A file lock or operator Boolean cannot prove
that property. Omitted lock failure means the stock nop/lockd/sanlock
no-respawn default family, not a claim that the actual action is poweroff or
that a particular lock manager is installed. Vendor hooks require Task7
qualification. No missing-domain/error result becomes stop success here.
"""
import time

from lxml import etree

from nova.compute import device_mutation_contract as common
from nova.compute import local_power_contract as contract
from nova.compute import lun_local_power
from nova.compute import lun_startup
from nova.virt.libvirt import lifecycle_serial
from nova import exception
import nova.conf
from nova.virt.libvirt import lun_boot
from nova.virt.libvirt import lun_hotplug
from nova.virt.libvirt import lun_topology


CONF = nova.conf.CONF


def _live_devices_digest(xml):
    """Ignore only documented QGA live target state, never backend sources.

    libvirt's virtio channel target state is output-only in active XML since
    1.2.11. Persistent XML uses the unmodified full fingerprint separately.
    """
    root = lun_hotplug._parse(xml)
    for target in root.findall(
            './devices/channel/target[@type="virtio"]'):
        if (target.get('name') == 'org.qemu.guest_agent.0' and
                target.get('state') in ('connected', 'disconnected')):
            del target.attrib['state']
    return lun_hotplug._devices_digest(
        etree.tostring(root, encoding='unicode'))


class _RetainedAdapter(lun_hotplug.NativeAdapter):
    def __init__(self, driver, instance, guest):
        super().__init__(driver, instance)
        self.retained = guest

    def _guest(self):
        return self.retained


class Stop:
    def __init__(self, driver, instance, session):
        if not isinstance(session, lun_local_power.LocalPowerSession):
            common.conflict()
        self.driver, self.instance, self.session = driver, instance, session
        self.connection = driver._host.get_connection()
        self.guest = driver._host.get_guest(instance)
        self.check_authority()
        self.before = self.observe()

    def observe(self):
        """Fresh server observations on the original target, never Guest.id."""
        if self.driver._host.get_connection() is not self.connection:
            common.conflict()
        guest = self.guest
        if (guest.uuid != self.instance.uuid or
                not guest.has_persistent_configuration()):
            common.conflict()
        xml = guest.get_xml_desc()
        inactive = guest.get_xml_desc(dump_inactive=True)
        root = etree.fromstring(xml.encode())
        configured = etree.fromstring(inactive.encode())
        if (root.get('type') != 'kvm' or
                root.find('os/type').get('arch') not in ('x86_64', 'i686')):
            raise exception.DeviceMutationUnsupported()
        # Omitted values are the selected QEMU driver defaults. Restarting
        # lock recovery and unqualified recovery/watchdog extensions refuse.
        policies = []
        for tree in (root, configured):
            if (tree.findall('./devices/watchdog') or tree.find('on_reboot') is
                    not None and len(tree.findall('on_reboot')) != 1):
                common.conflict()
            if any(len(tree.findall(k)) > 1 for k in (
                    'on_poweroff', 'on_crash', 'on_lockfailure')):
                common.conflict()
            acpi = tree.find('./features/acpi')
            agent = tree.findall(
                './devices/channel/target[@name="org.qemu.guest_agent.0"]')
            policies.append(dict(
                poweroff=tree.findtext('on_poweroff', 'destroy'),
                reboot=tree.findtext('on_reboot', 'restart'),
                crash=tree.findtext('on_crash', 'destroy'),
                lockfailure=tree.findtext(
                    'on_lockfailure', 'stock_default_no_respawn'),
                autostart=bool(guest._domain.autostart()),
                no_shutdown_method=(acpi is None and not agent)))
        if policies[0] != policies[1]:
            common.conflict()
        topology = self.session.topology
        if topology:
            _RetainedAdapter(self.driver, self.instance, guest
                             )._ready_snapshots(topology)
            for binding in self.session.bindings:
                common.uuid(binding['uuid'])
                if (binding['source_type'] != 'volume' or
                        binding['destination_type'] != 'volume' or
                        not isinstance(binding['device_name'], str)):
                    common.conflict()
                target = binding['device_name'].removeprefix('/dev/')
                for tree in (root, configured):
                    disks = [d for d in tree.findall('./devices/disk')
                             if d.find('target') is not None and
                             d.find('target').get('dev') == target]
                    if (len(disks) != 1 or disks[0].get('device') !=
                            (binding['device_type'] or 'disk') or
                            binding['disk_bus'] is not None and
                            disks[0].find('target').get('bus') !=
                            binding['disk_bus']):
                        common.conflict()
                allocation = topology['allocations'].get(binding['volume_id'])
                if allocation is None:
                    if binding['device_type'] == 'lun':
                        common.conflict()
                    continue
                if allocation['bdm_uuid'] != binding['uuid']:
                    common.conflict()
                ci = binding['connection_info']
                authorization = lun_hotplug.connection_identity(ci)
                for tree in (root, configured):
                    node, unused = lun_hotplug._saved_device(
                        list(tree.find('devices')), allocation)
                    self.inspect_original_source(
                        node.find('source').get('dev'), authorization,
                        allocation['wwid'])
                    self.inspect_original_source(ci['data']['device_path'],
                                                 authorization, allocation[
                                                     'wwid'])
        snapshots = [lun_topology._snapshot(x) for x in (xml, inactive)]
        if topology:
            allowed = {d['identity'] for d in topology['preserved_devices']}
            for selector in (topology['controllers'] +
                             list(topology['allocations'].values())):
                node, unused = lun_hotplug._saved_device(
                    list(root.find('devices')), selector)
                allowed.add(lun_topology._identity(node))
            if set(snapshots[0][1]) != allowed:
                common.conflict()

        if (snapshots[0][0] != snapshots[1][0] or
                not lun_topology._same_devices(snapshots[0][1],
                                               snapshots[1][1]) or
                snapshots[0][2:] != snapshots[1][2:]):
            common.conflict()
        live_id = root.get('id')
        value = dict(uuid=guest.uuid, live_id=int(live_id) if live_id is not
                     None and live_id != '-1' else None,
                     raw=guest._domain.info()[0],
                     active=bool(guest.is_active()),
                     persistent=True, policy=policies[0],
                     layout_hash=common.digest(dict(layout=snapshots,
                         backends=[_live_devices_digest(xml),
                                   lun_hotplug._devices_digest(inactive)],
                         boot=[lun_boot.observe(t) for t in
                               (root, configured)])))
        contract.observation(value)
        return value

    def inspect_original_source(self, path, authorization, wwid):
        lun_hotplug.identity.inspect_device(path, authorization, wwid)

    def prepare(self, timeout, retry_interval, shares):
        before = self.before
        clean = self.session.record['request']['clean_shutdown']
        decision = ('already_off' if contract.off(before) else
                    'explicit_nonclean' if not clean else
                    'shutdown_disabled_by_timeout' if timeout == 0 else
                    'no_shutdown_method' if before['policy'][
                        'no_shutdown_method'] else 'clean')
        # Endpoints come from verified original XML; never fetch replacement
        # XML after a stop to discover ports that can now be released.
        xml = self.guest.get_xml_desc()
        root = etree.fromstring(xml.encode())
        sources = root.findall("./devices/serial[@type='tcp']/source")
        if not sources:
            sources = root.findall("./devices/console[@type='tcp']/source")
        endpoints = [dict(host=s.get('host'), port=int(s.get('service')))
                     for s in sources if s.get('mode') == 'bind']
        plan = dict(profile=contract.NATIVE_PROFILE, before=before,
            timeout=timeout, retry_interval=retry_interval, decision=decision,
            serial=endpoints, cpu=self.driver.cpu_api.stop_plan(self.instance,
                self.session.record['action_receipts']['stop_inputs']['numa']),
            shares=shares)
        contract.stop_plan(self.session.record, plan)
        if self.observe() != before:
            common.conflict()
        return plan

    def _scope(self, scope):
        if (not isinstance(scope, lun_startup.Invocation) or
                scope.session is not self.session):
            common.conflict()
        scope.check_native()
        self.check_authority()

    def check_authority(self):
        # Repository/OVO reads stay on the owner, outside native subcalls.
        self.session.action('check')
        if self.session.topology:
            lun_boot.current_bindings(self.session.topology,
                self.session.context, self.instance.uuid)

    def check_off(self):
        self.check_authority()
        return self.observe_off()

    def observe_off(self):
        current = self.observe()
        if (not contract.off(current) or any(current[k] != self.before[k]
                for k in ('uuid', 'persistent', 'policy', 'layout_hash'))):
            common.conflict()
        return current

    def run(self, scope):
        self._scope(scope)
        intent = scope.intent
        if (scope.grant['phase'] != 'stop_domain' or
                intent['before'] != self.before or self.observe() !=
                self.before):
            common.conflict()
        decision = intent['decision']
        sent = decision != 'already_off'
        acknowledged = None
        deadline = time.monotonic() + intent['timeout']
        if sent:
            method = (self.guest._domain.shutdown if decision == 'clean'
                      else self.guest._domain.destroy)
            acknowledged = scope.native_call(method)
            if type(acknowledged) is not int or acknowledged != 0:
                common.conflict()
        while True:
            if decision == 'clean' and time.monotonic() >= deadline:
                common.conflict()
            self._scope(scope)
            current = scope.native_call(self.observe)
            # Both owner RPC and native reads may block past the deadline.
            # A first late off witness cannot authorize clean completion.
            if decision == 'clean' and time.monotonic() >= deadline:
                common.conflict()
            if any(current[k] != self.before[k] for k in (
                    'uuid', 'persistent', 'policy', 'layout_hash')):
                common.conflict()
            if contract.off(current):
                break
            if (current['live_id'] != self.before['live_id'] or
                    decision != 'clean' or time.monotonic() >= deadline):
                common.conflict()
            time.sleep(min(1, max(0, deadline - time.monotonic())))
        mode = ('already_off_no_send' if not sent else
                'clean_observed_off' if decision == 'clean' else
                'destroy_returned_off')
        return dict(mode=mode, sent=sent, acknowledged=acknowledged,
                    before=self.before, after=current)

    def child(self, scope, helper):
        self._scope(scope)
        scope.native_call(self.observe_off)
        result = helper()
        self._scope(scope)
        scope.native_call(self.observe_off)
        return result

    def release_serial(self, scope):
        endpoint = scope.intent

        def release():
            scope.native_call(lifecycle_serial.release, scope, endpoint)
            return dict(endpoint=endpoint, outcome='released')
        return self.child(scope, release)

    def cpu(self, scope):
        return self.child(scope, lambda: self.driver.cpu_api.stop_owned(
            self.instance, scope))


class StartSource(Stop):
    """Captured original domain for an explicit start/HARD preparation.

    Inherited observations use the original Guest and connection, including the
    full ordinary/managed source comparison. They do not look up a replacement.
    This object has no destroy or create grant.
    """
    def __init__(self, driver, instance, session):
        if session.record['kind'] not in ('lifecycle_start',
                                           'lifecycle_reboot_hard'):
            common.conflict()
        self.driver, self.instance, self.session = driver, instance, session
        self.connection = driver._host.get_connection()
        self.check_authority()
        try:
            self.guest = driver._host.get_guest(instance)
        except exception.InstanceNotFound:
            self.guest = None
            if session.topology is None or session.topology[
                    'schema_version'] != 2:
                common.conflict()
        self.before = self.observe() if self.guest is not None else None
        self.prepared = False

    def inspect_original_source(self, path, authorization, wwid):
        # After original OFF has settled, reconnection may replace its host
        # pathname. The original handle still proves OFF/configuration; only
        # confirmed connection results may prove the replacement's WWID.
        phase = self.session.record['phases'].get('start_stop', {})
        if phase.get('state') == 'CONFIRMED':
            result = common.output(self.session.record, 'start_stop')
            contract.start_result(self.session.record, 'start_stop',
                dict(source=self.session.record['action_receipts'][
                    'local_power_source']), result)
        else:
            super().inspect_original_source(path, authorization, wwid)

    def prepare(self):
        if self.prepared:
            common.conflict()
        self.check_original()
        xmls = (dict(live=self.guest.get_xml_desc(),
                     config=self.guest.get_xml_desc(dump_inactive=True))
                if self.guest is not None else None)
        source_context = lun_hotplug.NativeAdapter(
            self.driver, self.instance)._local_source_context()
        self.check_original()
        self.session.action('prepare_source', self.before, xmls,
            source_context)
        self.prepared = True
        self.session.source_native = self
        self.check_original()
        return self

    def check_original(self, native_only=False):
        if not native_only:
            self.check_authority()
        if self.guest is None:
            if self.driver._host.get_connection() is not self.connection:
                common.conflict()
            try:
                self.driver._host.get_guest(self.instance)
            except exception.InstanceNotFound:
                return
            common.conflict()
        if self.session.record['phases'].get('start_stop', {}).get(
                'state') == 'CONFIRMED':
            self.observe_off()
        elif self.observe() != self.before:
            common.conflict()


class Start:
    """Finite retained-resource explicit start/HARD executor."""
    def __init__(self, driver, instance, session):
        self.driver, self.instance, self.session = driver, instance, session
        self.source = StartSource(driver, instance, session).prepare()
        self.prepared = None
        self.replacement = None
        self.executed = False

    def prepare(self, network, bdi, shares):
        import copy
        from oslo_serialization import jsonutils
        from nova.virt.libvirt import blockinfo
        from nova.virt.libvirt import network_adapters
        from nova.virt.libvirt import share_mount
        self.source.check_original()
        self.network, self.bdi, self.shares = network, bdi, shares
        if (self.instance.flavor.extra_specs.get('resources:VGPU') or
                self.instance.flavor.extra_specs.get('hw:pmem')):
            raise exception.DeviceMutationUnsupported()
        if network:
            network_adapters.qualify_network(network)
        mounts = [share_mount.prepare_lifecycle(self.driver, self.instance, mapping,
                    'mount', context=self.session.context) for mapping in shares]
        view = self.session.record['action_receipts']['local_power_source'][
            'view']
        image = lun_topology.pin_image_meta(self.instance.image_meta, view)
        disk_info = blockinfo.get_disk_info('kvm', self.instance, image,
                                             copy.deepcopy(bdi))
        self.prepared = self.driver._prepare_guest_config(self.instance,
            network, image, disk_info, block_device_info=bdi,
            context=self.session.context, share_info=shares,
            lun_session=self.session)
        connections = {}
        from nova.virt.libvirt import storage_adapters
        for binding in self.session.bindings:
            intent = lun_startup.prepare_connection(
                self.driver, self.instance, self.session, binding)
            if 'encryption' in intent:
                storage_adapters.validate_encryption(intent['encryption'])
            connections[binding['uuid']] = intent
        numa = self.session.record['action_receipts']['guest_inputs']['numa']
        cpu_down = self.driver.cpu_api.stop_plan(self.instance,
            jsonutils.loads(numa) if numa is not None else None)
        cpu_up = dict(cpu_down, governor=CONF.libvirt.cpu_power_governor_high)
        serials = []
        if self.source.guest is not None:
            root = etree.fromstring(self.source.guest.get_xml_desc().encode())
            endpoints = root.findall("./devices/serial[@type='tcp']/source")
            if not endpoints:
                endpoints = root.findall(
                    "./devices/console[@type='tcp']/source")
            serials = [dict(host=n.get('host'), port=int(n.get('service')))
                       for n in endpoints if n.get('mode') == 'bind']
        self.plan = dict(source_sha256=common.digest(self.session.record[
            'action_receipts']['local_power_source']),
            guest_sha256=common.digest(self.prepared.plan), serial=serials,
            cpu_down=cpu_down, cpu_up=cpu_up, network_sha256=common.digest(
                network),
            shares=mounts, connections=connections)
        share_mount.check_prepared(self.driver, self.instance, self.session, self.shares, mounts)
        self.session.action('prepare_start', self.plan)
        self.source.check_original()

    def _check(self):
        from nova.virt.libvirt import share_mount
        self.session.action('check')
        share_mount.check_prepared(self.driver, self.instance, self.session,
                                  self.shares, self.plan['shares'])
        if common.digest(self.network) != self.plan['network_sha256']:
            common.conflict()
        if self.replacement is None:
            self.source.check_original()
        elif self.driver._host.get_connection() is not self.source.connection:
            common.conflict()

    def _native_check(self, scope):
        if scope.session is not self.session:
            common.conflict()
        scope.check_native()
        if common.digest(self.network) != self.plan['network_sha256']:
            common.conflict()
        if self.replacement is None:
            self.source.check_original(native_only=True)
        elif self.driver._host.get_connection() is not self.source.connection:
            common.conflict()

    def release_serial(self, scope):
        self._native_check(scope)
        endpoint = scope.intent
        scope.native_call(lifecycle_serial.release, scope, endpoint)
        self._native_check(scope)
        return dict(endpoint=endpoint, outcome='released')

    def stop(self, scope):
        self._native_check(scope)
        before = self.source.before
        if before is None:
            return dict(mode='absent_no_send', acknowledged=None,
                        before=None, after=None)
        acknowledged = None
        if not contract.off(before):
            acknowledged = scope.native_call(self.source.guest._domain.destroy)
            if type(acknowledged) is not int or acknowledged != 0:
                common.conflict()
        after = scope.native_call(self.source.observe_off)
        return dict(mode='already_off_no_send' if contract.off(before) else
            'destroy_returned_off', acknowledged=acknowledged,
            before=before, after=after)

    def save(self, scope):
        self._native_check(scope)
        if self.source.guest is None:
            return dict(mode='absent_domain', acknowledged=None,
                        present_after=False)
        domain = self.source.guest._domain
        saved = scope.native_call(domain.hasManagedSaveImage, 0)
        if type(saved) is not int or saved not in (0, 1):
            common.conflict()
        acknowledged = None
        if saved:
            acknowledged = scope.native_call(domain.managedSaveRemove, 0)
            if type(acknowledged) is not int or acknowledged != 0:
                common.conflict()
        self._native_check(scope)
        if scope.native_call(domain.hasManagedSaveImage, 0) != 0:
            common.conflict()
        return dict(
            mode='removed_saved_memory' if saved else 'no_saved_memory',
                    acknowledged=acknowledged, present_after=False)

    def cpu(self, scope):
        from oslo_serialization import jsonutils
        from nova.virt.libvirt.cpu import core
        self._native_check(scope)
        raw = self.session.record['action_receipts']['guest_inputs']['numa']
        expected = self.driver.cpu_api.stop_plan(self.instance,
            jsonutils.loads(raw) if raw is not None else None)
        up = scope.grant['phase'] == 'start_cpu_up'
        if up:
            expected['governor'] = CONF.libvirt.cpu_power_governor_high
        if expected != scope.intent:
            common.conflict()
        results = []
        for cpu in expected['targets']:
            self._native_check(scope)
            if expected['strategy'] == 'cpu_state':
                returned = scope.native_call(core.set_online if up else
                                             core.set_offline, cpu)
                observed = scope.native_call(core.get_online, cpu)
            else:
                returned = scope.native_call(core.set_governor, cpu,
                                               expected['governor'])
                observed = scope.native_call(core.get_governor, cpu)
            results.append(dict(cpu=cpu, returned=returned, observed=observed))
        return dict(outcome='completed_best_effort' if results else
                    'not_required', targets=results)

    def vifs(self, scope):
        from nova.virt.libvirt import network_adapters
        self._native_check(scope)
        driver = network_adapters.driver_for_interface(self.driver, scope
            ) if self.network else self.driver
        if scope.grant['phase'] == 'start_unplug':
            driver.unplug_vifs(self.instance, self.network)
        else:
            driver.plug_vifs(self.instance, self.network)
        self._native_check(scope)
        return {'completed': True}

    def define(self, scope):
        from nova.virt.libvirt import guest
        self._native_check(scope)
        self.prepared.require_ready(self.driver, self.session, self.instance,
                                    current=False)
        self.replacement = scope.native_call(guest.Guest.create,
            self.prepared.to_xml(), self.driver._host)
        xml = scope.native_call(self.replacement.get_xml_desc,
            dump_inactive=True)
        active = bool(scope.native_call(self.replacement.is_active))
        return dict(uuid=self.replacement.uuid, xml=xml,
                    config_sha256=common.digest(xml), active=active)

    def launch(self, scope):
        self._native_check(scope)
        if self.replacement is None:
            common.conflict()
        definition = common.output(self.session.record, 'start_define')
        configured = scope.native_call(self.replacement.get_xml_desc,
                                       dump_inactive=True)
        if (self.replacement.uuid != definition['uuid'] or
                common.digest(configured) != definition['config_sha256'] or
                scope.native_call(self.replacement.is_active) or
                scope.native_call(self.replacement._domain.info)[0] != 5 or
                scope.native_call(
                    self.replacement._domain.hasManagedSaveImage, 0) != 0):
            common.conflict()
        scope.native_call(self.replacement.launch)
        return scope.native_call(self.run_identity)

    def run_identity(self):
        guest = self.replacement
        root = etree.fromstring(guest.get_xml_desc().encode())
        live_id = root.get('id')
        return dict(uuid=guest.uuid, live_id=int(
            live_id) if live_id is not None
                    else None, raw=guest._domain.info()[0],
                    active=bool(guest.is_active()))

    def observations(self, scope):
        from oslo_utils import uuidutils
        self._native_check(scope)
        launch = common.output(self.session.record, 'start_launch')
        if scope.native_call(self.run_identity) != launch:
            common.conflict()
        binding = dict(token_id=self.session.record['id'],
            owner_generation=self.session.record['owner_generation'],
            topology_revision=self.session.topology['revision'],
            instance_uuid=self.instance.uuid, live_id=launch['live_id'])
        records = {}
        for view, inactive in (('live', False), ('config', True)):
            xml = scope.native_call(self.replacement.get_xml_desc,
                                    dump_inactive=inactive)
            records[view] = dict(view=view, read_id=uuidutils.generate_uuid(),
                                binding=binding, xml=xml)
        scope.native_call(lun_startup.validate_connected_sources,
                           self.replacement, self.session)
        if scope.native_call(self.run_identity) != launch:
            common.conflict()
        return records

    def execute(self):
        if self.prepared is None or self.executed:
            common.conflict()
        self.executed = True
        for index in range(len(contract.start_phases(self.session.record))):
            phase, intent = contract.start_phases(self.session.record)[index]
            if phase.startswith('guest_cache_'):
                self.prepared.resolve_cache(self.driver)
                continue
            if phase.startswith(('guest_disk:', 'guest_serial:', 'connect:')):
                if not self.prepared.ready:
                    self.driver._materialize_guest_config(self.prepared,
                                                          self.session)
                continue
            self._check()
            if phase == 'start_define':
                self.prepared.require_ready(
                    self.driver, self.session, self.instance)
            if phase == 'start_launch':
                from nova.virt.libvirt import lun_firmware
                current = lun_firmware.observe(self.prepared.firmware_topology,
                    self.instance, self.session.owner, self.session.record[
                        'id'],
                    'local_power')
                if not lun_firmware.same(current, self.prepared.firmware):
                    common.conflict()
            if phase.startswith('stop_serial:'):
                helper = self.release_serial
            elif phase.startswith('share_directory:'):
                from nova.virt.libvirt import share_mount
                helper = share_mount.create_directory
            elif phase.startswith('mount:'):
                from nova.virt.libvirt import share_mount
                mapping = next(s for s in self.shares if 'mount:' + s.uuid == phase)
                helper = share_mount.mount_helper(self.driver, self.session.context,
                                                 self.instance, mapping, intent)
            else:
                helper = {'start_stop': self.stop, 'start_save': self.save,
                    'start_cpu_down': self.cpu, 'start_cpu_up': self.cpu,
                    'start_unplug': self.vifs, 'start_plug': self.vifs,
                    'start_define': self.define, 'start_launch': self.launch,
                    'start_observe': self.observations}[phase]
            self.session.native(phase, intent, helper, self.instance)
        self._check()
        return self.session.action('finish_start')
