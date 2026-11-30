# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Startup consumers. A saved dispatch is evidence, never a new invocation."""

import copy
import contextlib
import os

from lxml import etree
from oslo_concurrency import lockutils
from oslo_log import log as logging
from oslo_utils import uuidutils

from nova.compute import device_mutation
from nova.compute import mutation_native
from nova.compute import power_state
from nova.compute import storage_contract
from nova.compute import volume_secret_contract as secrets
import nova.conf
from nova import exception
from nova import objects
from nova.virt.libvirt import lun_topology

CONF = nova.conf.CONF
EXECUTOR = uuidutils.generate_uuid()
LOG = logging.getLogger(__name__)


class Invocation(mutation_native.NativeControl):
    def __init__(self, session, grant, intent):
        super().__init__()
        self.session = session
        self.grant = copy.deepcopy(grant)
        self.intent = copy.deepcopy(intent)
        self._owner_thread = mutation_native.patcher.original('_thread').get_ident()

    def run(self, helper):
        with self._lock:
            if self._started:
                raise exception.DeviceMutationConflict()
            self._started = True
            self._workers = 1
        result = self._run_native_helper(helper)
        self.require_settled()
        return result


class Session:
    invocation_class = Invocation

    def __init__(self, context, instance, host, action):
        self._owner_thread = mutation_native.patcher.original('_thread').get_ident()
        self._owner_pid = os.getpid()
        self.context = context
        self.record = objects.InstanceDeviceMutation.startup_admit(
            context,
            uuidutils.generate_uuid(),
            instance.uuid,
            instance.project_id,
            host,
            EXECUTOR,
            action,
            CONF.compute.device_mutation_enabled,
        )
        self.owner = (
            device_mutation.owner(self.record) if self.record else None
        )

    @property
    def topology(self):
        return self.record['request']['topology']

    @property
    def source_binding(self):
        return self.record['request']['binding']

    @property
    def bindings(self):
        return self.record['request']['bindings']

    def check_binding(self, instance, binding):
        if (self.record['instance_uuid'] != instance.uuid or
                self.record['admitted_host'] != CONF.host or
                self.source_binding['host'] != instance.host or
                self.source_binding['node'] != instance.node or
                binding not in self.bindings):
            raise exception.DeviceMutationConflict()

    def action(self, name, *args):
        from nova.compute import ordinary_md_runtime as md_runtime
        from nova.compute import ordinary_md_reservations as md_reservations
        from nova.compute import ordinary_nvme_consumer
        with (md_runtime.gate(self.record['admitted_host'])
              if name == 'prepare_md_consumers' else contextlib.nullcontext()):
            if name == 'prepare_md_consumers':
                reader = md_runtime.Reader(self.context, self.record['admitted_host'])
                reader.refresh()
                candidate = dict(self.record, action_receipts=dict(self.record['action_receipts'],
                    md_consumers=ordinary_nvme_consumer.template(self.record), md_cell=reader.cell_uuid))
                md_runtime.STATE.require_available(self.record['admitted_host'], md_reservations.pending(candidate))
            with (mount_gate(self.record['admitted_host'])
                  if name == 'prepare_shares' and args[0] else contextlib.nullcontext()):
                result = getattr(objects.InstanceDeviceMutation, 'startup_' + name)(
                    self.context, self.record['id'], self.record['revision'],
                    self.owner, *args)
        if name == 'dispatch':
            self.record, grant = result
            return grant
        self.record = result
        return result

    def instance(self):
        instance = objects.Instance.get_by_uuid(
            self.context,
            self.record['instance_uuid'],
            expected_attrs=['system_metadata', 'info_cache'],
        )
        instance.obj_reset_changes(recursive=True)
        self.action('check')
        return instance

    def native(self, phase, intent, helper, instance):
        from nova.compute import ordinary_md_reservations as md_reservations
        from nova.compute import ordinary_md_runtime as md_runtime
        resources = secrets.dispatch_resources(self.record, phase, intent)
        md_values = md_reservations.pending(self.record)
        # Local resources belong to the executing owner. For a destination
        # grant, admitted_host still identifies the source (or is None).
        host = self.owner['host']
        with secrets.gate(host, resources):
            with md_runtime.gate(host) if md_values else contextlib.nullcontext():
                if md_values:
                    md_runtime.STATE.require_available(host, md_values)
                return self._native_mount(phase, intent, helper, instance)

    def _native_mount(self, phase, intent, helper, instance):
        if phase.startswith(('mount:', 'ordinary_mount:', 'share_directory:')):
            with mount_gate(self.owner['host']):
                from nova.virt.libvirt.volume import mount
                if phase.startswith('share_directory:'):
                    from nova.compute import ceph_directory_contract
                    ceph_directory_contract.validate_creation(intent['creation'])
                    path = intent['creation']['recipe']['missing'][intent['creation']['index']]
                else:
                    path = intent['mountpoint']
                mount.get_manager().refresh_reservations(
                    self.owner['host'], path, self.record)
                return self._native(phase, intent, helper, instance)
        return self._native(phase, intent, helper, instance)

    def _native(self, phase, intent, helper, instance):
        if phase == 'resume':
            from nova.virt.libvirt import lun_firmware
            lun_firmware.check_retained(self, instance)
        from nova.compute import ordinary_nvme_consumer
        md_owned = phase.startswith('ordinary_md_') or (phase == 'resume' and bool(ordinary_nvme_consumer.selected(self.record)))
        grant = self.action('dispatch', phase, intent)
        invocation = self.invocation_class(self, grant, intent)
        instance._startup_invocation = invocation
        try:
            if md_owned:
                from nova.compute import ordinary_md_runtime
                if phase == 'resume':
                    guard = getattr(self, '_ordinary_nvme_guard', None)
                    if guard is None:
                        raise exception.DeviceMutationConflict()
                    invocation._ordinary_nvme_permit = guard.issue(invocation)
                ordinary_md_runtime.STATE.register(self.owner['host'], self.record, invocation)
            result = invocation.run(lambda: helper(invocation))
            self.action('confirm', grant, result)
            if md_owned:
                ordinary_md_runtime.STATE.acknowledge(self.owner['host'],
                                                     self.record, invocation, result)
            if phase.startswith('share_directory:'):
                from nova.virt.libvirt.volume import mount
                mount.get_manager().acknowledge_directory(invocation, self.record, result)
            elif phase.startswith(('mount:', 'ordinary_mount:')):
                from nova.virt.libvirt.volume import mount
                mount.settle(invocation, self.record, result)
            return result
        except BaseException as error:
            invocation.mark_incomplete()
            try:
                self.action('unknown', grant)
            except Exception:
                # The saved DISPATCHED grant remains authoritative on reply
                # loss or ownership change. Never compensate or re-dispatch.
                pass
            if md_owned:
                from nova.virt.libvirt.ordinary_nvme_native import Uncertain
                if isinstance(error, Uncertain):
                    # The private sentinel only bypasses legacy catch/retry.
                    # Convert after retaining UNKNOWN, on the original owner.
                    raise exception.DeviceMutationConflict() from None
            raise
        finally:
            del instance._startup_invocation

    def finish(self, metadata=None):
        return self.action('finish', metadata)


def invocation(instance, phase):
    scope = getattr(instance, '_startup_invocation', None)
    if not isinstance(scope, Invocation) or scope.grant['phase'] != phase:
        return None
    if scope.session.record['instance_uuid'] != instance.uuid:
        raise exception.DeviceMutationConflict()
    scope.check_native()
    return scope


def metadata(driver, context, instance):
    with lockutils.lock(
        instance.uuid, lock_file_prefix='nova-', external=True
    ):
        session = Session(context, instance, CONF.host, 'metadata')
        if session.record is None:
            return False
        owned = session.instance()
        topology = session.topology
        before = copy.deepcopy(owned.system_metadata)
        if topology:
            lun_topology.pin_image_meta(owned.image_meta, topology)
            if 'image_hw_machine_type' not in before:
                owned.system_metadata['image_hw_machine_type'] = topology[
                    'machine'
                ]['type']
        else:
            driver._infer_instance_details(context, owned)
        additions = {
            k: v for k, v in owned.system_metadata.items() if k not in before
        }
        session.finish(additions)
        instance.system_metadata = owned.system_metadata
        instance.obj_reset_changes(['system_metadata'])
        return True


def _resume(compute, context, instance, network_info, session, plug=False):
    if not eligible_resume(instance):
        return
    block_device_info = compute._get_instance_block_device_info(
        context, instance
    )
    validate_existing(compute.driver, instance, session)
    shares = compute._get_share_info(context, instance)
    prepare_resume(compute.driver, instance, session, network_info,
                   shares, block_device_info)
    if plug:
        session.native('plug_vifs', {},
            lambda scope: plug_vifs(compute.driver, instance, network_info,
                                     scope), instance)
    execute_shares(compute.driver, instance, session, shares)
    materialize_resume(compute.driver, instance, session)
    session.native(
        'resume',
        {},
        lambda scope: _completed(
            compute.driver.resume_state_on_host_boot,
            context,
            instance,
            network_info,
            shares,
            block_device_info,
        ),
        instance,
    )


def plug_vifs(driver, instance, network_info, scope):
    if network_info:
        from nova.virt.libvirt import network_adapters

        driver = network_adapters.driver_for_interface(driver, scope)
    driver.plug_vifs(instance, network_info)
    return {'completed': True}


def _completed(function, *args):
    function(*args)
    return {'completed': True}


def resume(compute, context, instance, network_info):
    with lockutils.lock(
        instance.uuid, lock_file_prefix='nova-', external=True
    ):
        session = Session(context, instance, compute.host, 'resume')
        if session.record is None:
            return False
        owned = session.instance()
        _resume(compute, context, owned, network_info, session)
        session.finish()
        return True


def initialize(compute, context, instance):
    with lockutils.lock(
        instance.uuid, lock_file_prefix='nova-', external=True
    ):
        session = Session(context, instance, compute.host, 'startup')
        if session.record is None:
            return False
        owned = session.instance()
        validate_existing(compute.driver, owned, session)
        network_info = owned.get_network_info()
        current = compute._get_power_state(owned)
        if (eligible_resume(owned) and current != power_state.RUNNING):
            _resume(compute, context, owned, network_info, session, plug=True)
        else:
            session.native('plug_vifs', {},
                lambda scope: plug_vifs(compute.driver, owned, network_info,
                                         scope), owned)
        session.finish()
        return True


def validate_existing(driver, instance, session):
    """Canonical frontend is necessary, but never sufficient storage proof."""
    topology = session.topology
    if topology is None:
        return None
    from nova.virt.libvirt import lun_boot
    lun_boot.current_bindings(topology,
        getattr(session, 'context', None) or instance._context, instance.uuid)
    return _existing_guest(driver, instance, session)


def _existing_guest(driver, instance, session):
    """Native observations only; authoritative checks precede dispatch."""
    topology = session.topology
    try:
        guest = driver._host.get_guest(instance)
    except exception.InstanceNotFound:
        return None
    if guest.uuid != instance.uuid:
        raise exception.LunHotplugConflict()
    from nova.virt.libvirt import lun_hotplug as native

    adapter = native.NativeAdapter(driver, instance)
    snapshots = []
    for inactive in (False, True):
        xml = guest.get_xml_desc(dump_inactive=inactive)
        restored = lun_topology.restore_xml(xml, topology, observation=True)
        nodes = list(etree.fromstring(xml.encode()).find('devices'))
        for controller in topology['controllers']:
            unused, descriptor = native._saved_device(nodes, controller)
            expected = native._descriptor(
                adapter.controller_config(controller).format_dom(), controller
            )
            if descriptor != expected:
                raise exception.LunHotplugConflict()
        for allocation in topology['allocations'].values():
            unused, descriptor = native._saved_device(nodes, allocation)
            expected = dict(
                type='drive',
                **{
                    k: str(allocation[k])
                    for k in ('controller', 'bus', 'target', 'unit')
                }
            )
            if (
                descriptor['kind'] != 'disk' or
                descriptor['address'] != expected
            ):
                raise exception.LunHotplugConflict()
        before = lun_topology._snapshot(xml, adapter._local_source_context())
        # Compare each actual source with the persisted association. Comparing
        # live/config or their logical restore alone accepts a consistent swap.
        for saved in topology['preserved_devices']:
            if not lun_topology._same_device(
                    before[1].get(saved['identity']), saved):
                raise exception.LunHotplugConflict()
        snapshots.append(before)
        # Logical restore is not an observed-source witness.
        after = lun_topology._snapshot(restored)
        if (
            before[0] != after[0] or
            not lun_topology._same_devices(before[1], after[1]) or
            not lun_topology._same_ports(before[2], after[2]) or
            not lun_topology._same_ports(before[3], after[3])
        ):
            raise exception.LunHotplugConflict()
    if snapshots[0][0] != snapshots[1][0] or not lun_topology._same_devices(
        snapshots[0][1], snapshots[1][1]
    ):
        raise exception.LunHotplugConflict()
    return guest


def validate_attachment(driver, instance, session, binding):
    """Fresh Cinder mapping read outside the cell transaction."""
    from nova.compute import lun_hotplug
    from nova.volume import cinder

    session.action('check')
    from nova.virt.libvirt import lun_hotplug as native

    mapping = (native.connection_identity if binding['device_type'] == 'lun'
               else storage_contract.connection_mapping)
    api = cinder.API()
    attachment_id = binding['attachment_id']
    if attachment_id is None:
        # Legacy Nova BDMs can omit the identifier while Cinder still has a
        # named attachment for this server. Read it; never initialize a new
        # connection or rewrite the legacy BDM to discover one.
        if binding['device_type'] == 'lun':
            raise exception.LunHotplugConflict()
        volume = api.get(session.context, binding['volume_id'])
        if volume.get('id') != binding['volume_id']:
            raise exception.LunHotplugConflict()
        attachment_id = volume.get('attachments', {}).get(
            session.record['instance_uuid'], {}).get('attachment_id')
        if not attachment_id:
            raise exception.LunHotplugConflict()
    raw_attachment = api.attachment_get(session.context, attachment_id)
    attachment = lun_hotplug.attachment_record(raw_attachment)
    if (attachment['id'] != attachment_id or
            attachment['volume_id'] != binding['volume_id'] or
            attachment['instance'] != session.record['instance_uuid'] or
            attachment['status'] not in ('attached', 'attaching') or
            mapping(attachment['connection_info']) !=
            mapping(binding['connection_info'])):
        raise exception.LunHotplugConflict()
    for source in (attachment['connection_info'],
                   attachment['connection_info'].get('data', {})):
        for key in ('serial', 'volume_id'):
            if source.get(key) not in (None, binding['volume_id']):
                raise exception.LunHotplugConflict()
    local = storage_contract.connector_evidence(
        driver.get_lun_connector(instance), session.owner['host'])
    identity = storage_contract.connector_identity(
        binding, local, session.owner['host'])
    connectors = [source['connector'] for source in (
        raw_attachment, attachment['connection_info'])
        if 'connector' in source]
    if not connectors:
        raise exception.DeviceMutationConflict()
    for connector in connectors:
        observed = storage_contract.connector_evidence(
            connector, session.owner['host'])
        if storage_contract.connector_identity(
                binding, observed, session.owner['host']) != identity:
            raise exception.DeviceMutationConflict()
    from nova.compute import device_mutation_contract as contract
    provenance = dict(
        version=1, instance_uuid=instance.uuid, bdm_uuid=binding['uuid'],
        volume_id=binding['volume_id'],
        binding_sha256=contract.digest(binding),
        binding_attachment_id=binding['attachment_id'],
        attachment_id=attachment_id, owner=copy.deepcopy(session.owner),
        connector=identity)
    session.action('connection', binding['uuid'], provenance)
    return provenance


def prepare_connection(driver, instance, session, binding):
    """Read and seal an existing attachment; no connector/crypto effect."""
    from nova.virt.libvirt import lun_hotplug as native

    if not isinstance(session, Session):
        raise exception.DeviceMutationConflict()
    session.action('check')
    session.check_binding(instance, binding)
    topology = session.topology
    from nova.virt.libvirt import lun_boot
    lun_boot.current_bindings(topology, session.context, instance.uuid)
    lun_boot.require_local_resources(topology, instance, CONF.host)
    allocation = topology['allocations'].get(binding['volume_id'])
    if allocation:
        if (not allocation.get('wwid') or
                allocation['bdm_uuid'] != binding['uuid'] or
                binding['device_type'] != 'lun' or
                binding['disk_bus'] != 'scsi' or
                binding['delete_on_termination']):
            raise exception.LunHotplugConflict()
    elif binding['device_type'] not in (None, 'disk', 'cdrom'):
        raise exception.LunHotplugConflict()
    provenance = validate_attachment(driver, instance, session, binding)
    ci = copy.deepcopy(binding['connection_info'])
    adapter = native.NativeAdapter(driver, instance)
    if allocation:
        intent = adapter.connection_intent(
            'connect', binding['uuid'], binding['attachment_id'], ci,
            encrypted=False, multiattach=False)
    else:
        intent = dict(
            version=1, action='connect', instance_uuid=instance.uuid,
            bdm_uuid=binding['uuid'], attachment_id=binding['attachment_id'],
            volume_id=binding['volume_id'], connection_sha256=native._hash(ci),
            connection_identity=storage_contract.connection_mapping(ci),
            encryption=driver._get_volume_encryption(session.context, ci))
        session.action('check')

    return dict(intent, version=2, provenance=provenance)


def connect_volume(driver, instance, session, binding, configure=None):
    """Connect once using the real owner grant and its atomic CI writer."""
    from nova.virt.libvirt import lun_hotplug as native
    intent = prepare_connection(driver, instance, session, binding)
    if session.record['kind'] in ('lifecycle_start', 'lifecycle_reboot_hard'):
        prepared = session.record['action_receipts']['start']['connections']
        if intent != prepared[binding['uuid']]:
            raise exception.DeviceMutationConflict()
    provenance = intent['provenance']
    ci = copy.deepcopy(binding['connection_info'])
    allocation = session.topology['allocations'].get(binding['volume_id'])
    adapter = native.NativeAdapter(driver, instance)
    native_intent = {k: v for k, v in intent.items() if k != 'provenance'}
    native_intent['version'] = 1

    def connect(scope):
        from nova.virt.libvirt import storage_adapters

        if allocation:
            adapter.execute_connection(
                native_intent, ci, bdm_uuid=binding['uuid'],
                attachment_id=binding['attachment_id'], scope=scope)
            observed = adapter.observe_connected(
                ci, allocation, intent['connection_identity'],
                allocation['wwid'])
            if (observed['state'] != 'CONNECTED' or
                    observed['identity']['wwid'] != allocation['wwid']):
                raise exception.LunHotplugConflict()
            result = dict(connection_info=ci, identity=observed['identity'])
        else:
            owned = storage_adapters.driver_for_attach(driver, scope)
            owned._connect_volume(session.context, ci, instance,
                                  encryption=intent['encryption'])
            result = dict(connection_info=ci)
        if configure is not None:
            owned = storage_adapters.driver_for_attach(driver, scope)
            configure(owned, ci)
        return result

    # Re-observe local identity after metadata/receipt work, immediately before
    # obtaining a native dispatch grant. No mismatch has native effects.
    current = storage_contract.connector_evidence(
        driver.get_lun_connector(instance), session.owner['host'])
    if (storage_contract.connector_identity(
            binding, current, session.owner['host']) !=
            provenance['connector']):
        raise exception.DeviceMutationConflict()
    result = session.native(
        'connect:' + binding['uuid'], intent, connect, instance)
    return result['connection_info']


def restore_connections(driver, instance, session):
    if session.topology is None:
        return
    validate_existing(driver, instance, session)
    for binding in session.bindings:
        connect_volume(driver, instance, session, binding)


def prepare_resume(driver, instance, session, network_info, shares, bdi):
    from nova.virt.libvirt import share_mount
    from nova.compute import ordinary_nvme_consumer
    if ordinary_nvme_consumer.selected(session.record):
        from nova.virt.libvirt.ordinary_nvme_guard import Guard
        if (session._owner_thread != mutation_native.patcher.original('_thread').get_ident() or
                session._owner_pid != os.getpid() or
                getattr(instance, '_startup_invocation', None) is not None):
            raise exception.OrdinaryNVMeConsumerIncomplete()
        guard = getattr(driver._host, '_ordinary_nvme_guard', None)
        if not isinstance(guard, Guard) or guard.native_host is not driver._host or guard.host != session.record['admitted_host']:
            raise exception.DeviceMutationConflict()
        # Already-admitted resume has its own immutable pending projection.
        # Do not classify that row as an unowned caller or mint a nested call.
        guard.qualify(driver)
        session._ordinary_nvme_guard = guard
        if ordinary_nvme_consumer.prepared(session.record) is None:
            session.action('prepare_md_consumers')
    session.resume_shares = list(shares)
    if shares:
        if 'share_plan' in session.record['action_receipts']:
            templates = session.record['action_receipts']['share_plan']
        else:
            templates = [share_mount.prepare_lifecycle(driver, instance, mapping, 'mount',
                context=session.context) for mapping in shares]
            share_mount.check_prepared(driver, instance, session, shares, templates)
            session.action('prepare_shares', templates)
        share_mount.check_prepared(driver, instance, session, shares, templates)
    if session.topology is None:
        return
    existing = validate_existing(driver, instance, session)
    if existing is not None:
        if existing.get_power_state(driver._host) not in (
                power_state.RUNNING, power_state.SUSPENDED,
                power_state.NOSTATE, power_state.PAUSED):
            from nova.virt.libvirt import lun_firmware
            lun_firmware.prepare_retained(session, instance)
        return
    from nova.virt.libvirt import blockinfo

    copied_instance = instance.obj_clone()
    image = lun_topology.pin_image_meta(
        copied_instance.image_meta, session.topology)
    disk_info = blockinfo.get_disk_info(
        CONF.libvirt.virt_type, copied_instance, image, copy.deepcopy(bdi))
    session.prepared_guest = driver._prepare_guest_config(
        instance, network_info, image, disk_info, block_device_info=bdi,
        context=session.context, share_info=shares, lun_session=session)


def execute_shares(driver, instance, session, shares):
    from nova.virt.libvirt import share_mount
    templates = session.record['action_receipts'].get('share_plan', [])
    if len(shares) != len(templates):
        raise exception.DeviceMutationConflict()
    for mapping, template in zip(shares, templates):
        count = len(share_mount.children(session.record, template))
        for index in range(count):
            share_mount.check_prepared(driver, instance, session, shares, templates)
            phase, intent = share_mount.children(session.record, template)[index]
            if intent is None:
                raise exception.DeviceMutationConflict()
            helper = (share_mount.create_directory if phase.startswith('share_directory:') else
                share_mount.mount_helper(driver, session.context, instance, mapping, intent))
            session.native(phase, intent, helper, instance)
    share_mount.complete(session.record, templates)


def materialize_resume(driver, instance, session):
    from nova.virt.libvirt import share_mount
    templates = session.record['action_receipts'].get('share_plan', [])
    if templates:
        share_mount.complete(session.record, templates)
        share_mount.check_prepared(driver, instance, session, session.resume_shares, templates)
    if session.topology is None:
        return
    prepared = getattr(session, 'prepared_guest', None)
    if prepared is None:
        from nova.virt.libvirt import lun_firmware
        lun_firmware.check_retained(session, instance)
        restore_connections(driver, instance, session)
    else:
        driver._materialize_guest_config(prepared, session)
        prepared.require_ready(driver, session, instance)


def driver_resume(driver, context, instance, network_info, shares, bdi):
    scope = invocation(instance, 'resume')
    if scope is not None:
        session = scope.session
        if session.topology is None:
            return False
        guest = scope.native_call(_existing_guest, driver, instance, session)
        if guest is not None and getattr(session, 'prepared_guest',
            None) is not None:
            raise exception.DeviceMutationConflict()
        if guest is not None:
            state = guest.get_power_state(driver._host)
            if state in (
                power_state.RUNNING,
                power_state.SUSPENDED,
                power_state.NOSTATE,
                power_state.PAUSED,
            ):
                return True
        # Confirmed storage receipts belong to this exact startup, not XML.
        bindings = session.bindings
        if any(
            'connect:' + b['uuid'] not in session.record['phase_results']
            for b in bindings
        ):
            raise exception.DeviceMutationConflict()
        if guest is None:
            prepared = getattr(session, 'prepared_guest', None)
            from nova.virt.libvirt import lun_guest
            if type(prepared) is not lun_guest.PreparedGuest:
                raise exception.DeviceMutationConflict()
            prepared.require_ready(driver, session, instance, current=False)
            guest = scope.native_call(
                driver._create_guest, context, prepared.to_xml(), instance)
        else:
            from nova.virt.libvirt import lun_firmware
            lun_firmware.require_retained(session, instance)
            scope.native_call(validate_connected_sources, guest, session)
            scope.native_call(guest._domain.createWithFlags, 0)
        if guest.get_power_state(driver._host) != power_state.RUNNING:
            raise exception.DeviceMutationConflict()
        return True
    with lockutils.lock(
        instance.uuid, lock_file_prefix='nova-', external=True
    ):
        session = Session(context, instance, CONF.host, 'resume')
        if session.record is None:
            return False
        owned = session.instance()
        if not eligible_resume(owned):
            session.finish()
            return True
        validate_existing(driver, owned, session)
        network_info = owned.get_network_info()
        prepare_resume(driver, owned, session, network_info, shares, bdi)
        session.native(
            'plug_vifs',
            {},
            lambda child: plug_vifs(driver, owned, network_info, child),
            owned,
        )
        execute_shares(driver, owned, session, shares)
        materialize_resume(driver, owned, session)
        session.native(
            'resume',
            {},
            lambda child: _completed(
                driver.resume_state_on_host_boot,
                context,
                owned,
                network_info,
                shares,
                bdi,
            ),
            owned,
        )
        session.finish()
        return True


def validate_connected_sources(guest, session):
    """Bind both existing XML scopes to this invocation's confirmed CI."""
    from nova.virt.libvirt import lun_hotplug as native

    topology = session.topology
    for binding in session.bindings:
        allocation = topology['allocations'].get(binding['volume_id'])
        receipt = session.record['phase_results']['connect:' + binding['uuid']]
        ci = receipt['output']['connection_info']
        for inactive in (False, True):
            root = etree.fromstring(
                guest.get_xml_desc(dump_inactive=inactive).encode())
            if allocation:
                node, descriptor = native._saved_device(list(root.find(
                    'devices')), allocation)
                if descriptor['kind'] != 'disk':
                    raise exception.LunHotplugConflict()
            else:
                target = binding['device_name'].removeprefix('/dev/')
                nodes = [n for n in root.findall('./devices/disk')
                         if n.find('target') is not None and
                         n.find('target').get('dev') == target and
                         n.get('device') == (binding['device_type'] or 'disk')]
                if len(nodes) != 1:
                    raise exception.LunHotplugConflict()
                node = nodes[0]
            if (node.find('source') is None or
                    node.find('source').get('dev') !=
                    ci['data']['device_path']):
                raise exception.LunHotplugConflict()
            if allocation:
                native.identity.inspect_device(
                    ci['data']['device_path'], native.connection_identity(ci),
                    allocation['wwid'])


def eligible_resume(instance):
    return (
        instance.vm_state == 'active' and
        instance.power_state == power_state.RUNNING and
        CONF.resume_guests_state_on_host_boot
    )


def mount_gate(host):
    return lockutils.lock(
        'startup-mounts:' + host, lock_file_prefix='nova-', external=True
    )


def restore_mounts(context, host, singleton, native_host):
    with mount_gate(host):
        _restore_mounts(context, host, singleton, native_host)


def _restore_mounts(context, host, singleton, native_host, continuation=None):
    """Fixed readonly reconstruction with the external host gate already held."""
    with singleton.cond:
        if continuation is not None:
            # A copied marker cannot resurrect an actual disconnect. Continue
            # the exact retained object; never replace it with a new recipe.
            if singleton.restore_retry is not continuation or singleton.state is not None:
                raise exception.DeviceMutationConflict()
            retry = continuation
        else:
            # Initial up-event down transition and retry publication are one
            # bookkeeping operation. No RPC/SQL/native work is inside it.
            if singleton.state is not None:
                singleton._host_down()
            retry = (context, host, native_host)
            singleton.restore_retry = retry
        while singleton.use_count:
            singleton.cond.wait()
        if singleton.restore_retry is not retry:
            raise exception.DeviceMutationConflict()
    references = objects.InstanceDeviceMutation.startup_mount_references(context, host)
    singleton.restore_lifecycle(references['current'], references['pending'], host)
    singleton.restore_nfs_swaps(references.get('nfs_swaps', []), host, native_host, restoration=retry)
    singleton.restore_nfs_attaches(references.get('nfs_attaches', []), host, native_host, restoration=retry)
    singleton.bind_reservations(context, host)
    singleton.host_up(native_host, restoration=retry)


def boundary(compute, context, instance, action):
    """Reserve a fixed later lifecycle action; never execute a legacy body.

    Task5e/f/g/h consumers must claim this exact retained action before their
    native body. Admission alone is deliberately not native completion.
    """
    local_host = getattr(compute, 'host', CONF.host)
    from nova.compute import ordinary_md_runtime
    if ordinary_md_runtime.STATE.pending_instance(local_host, instance.uuid):
        raise exception.OrdinaryNVMeConsumerIncomplete()
    try:
        # Admission returns before the native body. Its distinct gate avoids
        # reentering a caller's UUID native-owner lock; the transactional
        # Instance CAS/open-row check remains the authority, not this gate.
        with lockutils.lock(
            'lifecycle-admission:' + instance.uuid,
            lock_file_prefix='nova-', external=True
        ):
            record = Session(
                context, instance, local_host, action
            ).record
            if record is not None:
                LOG.warning(
                    'Managed action %(action)s awaits its owning '
                    'lifecycle consumer',
                    {'action': action},
                    instance=instance,
                )
            return record is not None
    except exception.OrdinaryNVMeConsumerIncomplete:
        raise
    except exception.InstanceNotFound:
        from nova.compute import ordinary_md_runtime
        ordinary_md_runtime.failed_authority(context, local_host, instance.uuid)
        return (
            CONF.compute.device_mutation_enabled or
            objects.InstanceDeviceMutation.startup_protected(
                context, instance.uuid
            )
        )
    except Exception:
        from nova.compute import ordinary_md_runtime
        ordinary_md_runtime.failed_authority(context, local_host, instance.uuid)
        LOG.warning(
            'Managed action %s held: authority unavailable',
            action,
            instance=instance,
        )
        # Failure is instance scoped. No UUID/task/owner is cleared and no
        # ordinary fallback is selected on failure or conflicting authority.
        return True


def protected_boundary(action, instance_arg='instance'):
    import functools
    import inspect

    def decorate(function):
        signature = inspect.signature(function)

        @functools.wraps(function)
        def guarded(*args, **kwargs):
            values = signature.bind(*args, **kwargs).arguments
            instance = values[instance_arg]
            context = values.get('context', instance._context)
            if boundary(values['self'], context, instance, action):
                return
            return function(*args, **kwargs)

        return guarded

    return decorate


def driver_boundary(action):
    """Receiving backstop; refusal must not look like cleanup success."""
    import functools
    import inspect

    def decorate(function):
        signature = inspect.signature(function)

        @functools.wraps(function)
        def guarded(*args, **kwargs):
            values = signature.bind(*args, **kwargs).arguments
            instance = values['instance']
            # Qualified unmanaged resume keeps its legacy body under the live
            # winning grant. Managed resume never uses legacy hard reboot.
            scope = invocation(instance, 'resume')
            if (
                scope is not None and
                scope.session.topology is None
            ):
                return function(*args, **kwargs)
            context = values.get('context', instance._context)
            if boundary(values['self'], context, instance, action):
                raise exception.DeviceMutationConflict()
            return function(*args, **kwargs)

        return guarded

    return decorate
