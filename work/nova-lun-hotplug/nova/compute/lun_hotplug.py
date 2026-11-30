# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Once-only compute execution. No automatic recovery, rollback or takeover.

The external UUID lock MUST have the same lock_path and underlying mount in
all compute/recovery containers on a host. Lock release is not remote fencing.
Protected sealed payloads are internal cell data, never public response data.
"""
import copy
import hashlib
import os
import re

from eventlet import patcher
from oslo_concurrency import lockutils
from oslo_serialization import jsonutils
from oslo_utils import uuidutils

from nova.compute import lun_hotplug_repository as repository
from nova.compute import mutation_native
from nova.compute import task_states
import nova.conf
from nova import exception
from nova import objects
from nova.virt.libvirt import lun_topology

CONF = nova.conf.CONF
_PROCESS_IDENTITY = (None, None)
FLOW_VERSION = 1
ATTACH_FLOW = (
    'bdm_create', 'attachment_create', 'bdm_link', 'controller_live',
    'controller_config', 'attachment_update', 'bdm_prepare', 'connect',
    'bdm_connected', 'disk_live', 'disk_config', 'attachment_complete')

DETACH_FLOW = ('disk_live', 'disk_config', 'disconnect',
               'attachment_delete', 'bdm_destroy', 'allocation_release')


def executor_identity():
    """Initialize in each process incarnation, including prefork workers."""
    global _PROCESS_IDENTITY
    pid = os.getpid()
    if _PROCESS_IDENTITY[0] != pid:
        _PROCESS_IDENTITY = (pid, uuidutils.generate_uuid())
    return '%s:%s' % (_PROCESS_IDENTITY[1], pid)


def digest(value):
    return hashlib.sha256(jsonutils.dumps(
        value, sort_keys=True, separators=(',', ':'), allow_nan=False,
        default=None).encode()).hexdigest()


def request_contract(request):
    """Task4 supplies exactly this v1 shape; no client authority is accepted.

    device is None or an exact /dev/sd[a-z]+ name, tag is currently None.
    Non-null tags are unsupported until guest metadata semantics are wired.
    """
    if (not isinstance(request, dict) or set(request) != {
            'version', 'device_type', 'disk_bus', 'delete_on_termination',
            'device', 'tag'} or type(request['version']) is not int or
            request['version'] != 1 or request['device_type'] != 'lun' or
            request['disk_bus'] != 'scsi' or
            request['delete_on_termination'] is not False or
            request['tag'] is not None or
            (request['device'] is not None and (
                not isinstance(request['device'], str) or
                not re.fullmatch(r'/dev/sd[a-z]+', request['device'])))):
        raise exception.LunHotplugUnsupported()
    return copy.deepcopy(request)


def attachment_record(record):
    """Normalize actual Nova-translated Cinder records without losing origin.

    Reserved rows have top-level metadata; mapped rows carry it inside CI.
    Conflicting copies are rejected, never silently preferred.
    """
    if not isinstance(record, dict):
        raise exception.LunHotplugConflict()
    ci = record.get('connection_info')
    if not isinstance(ci, dict):
        raise exception.LunHotplugConflict()
    result = {'connection_info': copy.deepcopy(ci)}
    for key in ('id', 'volume_id', 'instance', 'status'):
        values = [source[key] for source in (record, ci)
                  if key in source and source[key] is not None]
        if not values or any(v != values[0] for v in values):
            raise exception.LunHotplugConflict()
        result[key] = values[0]
    if not uuidutils.is_uuid_like(result['id']):
        raise exception.LunHotplugConflict()
    return result


def semantic_topology(topology):
    result = {key: copy.deepcopy(topology[key]) for key in (
        'instance_uuid', 'schema_version', 'controllers', 'allocations',
        'machine', 'preserved_devices')}
    result['boot_policy_anchor'] = copy.deepcopy(
        topology.get('boot_policy_anchor'))
    return result


def bdm_binding(bdm):
    return {key: getattr(bdm, key) for key in (
        'uuid', 'instance_uuid', 'volume_id', 'attachment_id', 'device_name',
        'device_type', 'disk_bus', 'source_type', 'destination_type',
        'delete_on_termination', 'boot_index', 'connection_info')}


def observe_detach_devices(adapter, intents):
    """Pure per-scope observations; no inferred settlement of prior effects."""
    return {scope: adapter.observe_device(intents[scope])['state']
            for scope in ('live', 'config')}


def observe_attachment_absent(context, volume_api, attachment_id, volume_id):
    """Only a named 404 plus complete empty volume reservation list proves it.

    Other read failures propagate as unknown to the caller, never as absence.
    """
    try:
        volume_api.attachment_get(context, attachment_id)
    except exception.VolumeAttachmentNotFound:
        return volume_api.attachment_get_all(
            context, volume_id=volume_id) == []
    return False


def observe_bdm_absent(context, instance_uuid, volume_id, bdm_uuid):
    rows = objects.BlockDeviceMappingList.get_by_instance_uuid(
        context, instance_uuid)
    return not any(b.uuid == bdm_uuid or b.volume_id == volume_id
                   for b in rows)


class XMLSnapshot:
    """Dispatch uses the exact sealed XML, never rebuilt mutable arguments."""
    def __init__(self, xml):
        self.xml = xml

    def to_xml(self):
        return self.xml


class _ConnectionInvocation(mutation_native.NativeControl):
    """Live winning-dispatch capability, never reconstructed from a row."""

    def __init__(self, execution):
        super().__init__()
        self._execution = execution
        self._owner_thread = patcher.original('_thread').get_ident()
        self._dispatch = execution._dispatch
        self._owner = copy.deepcopy(execution.owner)
        self._binding = self._identity()
        self._removal = False

    def _identity(self):
        op = self._execution.op
        return {key: copy.deepcopy(op[key]) for key in (
            'id', 'instance_uuid', 'project_id', 'host', 'executor_id',
            'generation', 'phase', 'revision', 'native_intents')}

    def check_authority(self):
        if patcher.original('_thread').get_ident() != self._owner_thread:
            self.mark_incomplete()
            raise exception.LunHotplugConflict()
        execution = self._execution
        execution.check_guard()
        if (execution._dispatch != self._dispatch or
                execution.owner != self._owner or
                self._identity() != self._binding):
            self.mark_incomplete()
            raise exception.LunHotplugConflict()
        if self._dispatch[0] == 'connect':
            execution.connection()
        else:
            execution.detach_send_guard()

    def run_helper(self, helper):
        self.check_authority()
        if self._dispatch[0] == 'disconnect':
            self._execution.detach_send_guard()
            self._removal = True
        with self._lock:
            self._ready()
            if self._started:
                raise exception.LunHotplugConflict()
            self._started, self._workers = True, 1
        return self._run_native_helper(helper)

    def require_removal(self):
        # The exact sealed removal prerequisites were checked by the owner
        # while this unrevokeable dispatch was held. Workers do no RPC.
        self.check_native()
        if not self._removal:
            self.mark_incomplete()
            raise exception.LunHotplugConflict()

    def verify(self):
        self.require_settled()
        self.check_authority()


class Executor:
    def __init__(self, manager):
        self.manager = manager
        self.executor_id = executor_identity()

    @staticmethod
    def observe(operation):
        # Deliberately no claims, phase transitions or inferred settlement.
        return dict(version=1, operation_id=operation['id'],
                    status=operation['status'], phase=operation['phase'],
                    reason_code=operation['reason_code'])

    def execute(self, context, operation_id, instance):
        with lockutils.lock(instance.uuid, lock_file_prefix='nova-',
                            external=True):
            execution = _Execution(self, context, operation_id, instance)
            execution.check_guard(claimed=False)
            if (execution.op['executor_id'] or
                    execution.op['status'] in repository.TERMINAL):
                return self.observe(execution.op)
            execution.op = repository.claim(
                context, operation_id, execution.op['revision'],
                self.manager.host, self.executor_id)
            execution.owner = dict(host=self.manager.host,
                                   executor_id=self.executor_id, generation=1)
            try:
                if execution.op['kind'] == 'attach':
                    execution.attach()
                elif execution.op['kind'] == 'detach':
                    execution.detach()
                else:
                    raise exception.LunHotplugUnsupported()
            except BaseException as exc:
                # Exception text may contain secrets/XML: never journal it.
                if not isinstance(exc, Exception):
                    try:
                        execution.fail()
                    except BaseException:
                        # Preserve the original cancellation even if durable
                        # recording fails. DISPATCHED remains held on restart.
                        pass
                    raise
                execution.fail()
            return self.observe(execution.op)


class _Execution:
    def __init__(self, executor, context, operation_id, instance):
        self.executor = executor
        self.manager = executor.manager
        self.context = context
        self.operation_id = operation_id
        self.supplied = instance
        self.owner = None
        self.adapter = None
        self.original_topology = None
        self.flow = ()
        self._dispatch = None

    def refresh(self):
        self.op = repository.get_operation(self.context, self.operation_id)
        return self.op

    def topology(self):
        return repository.get_topology(self.context, self.op['instance_uuid'])

    def check_guard(self, claimed=True):
        # Native reads may block. Finish the gate with fresh durable ownership
        # reads, so a host/owner change during RUNNING inspection cannot send.
        if self.adapter is not None:
            self.adapter.check_running()
        op = self.refresh()
        current = objects.Instance.get_by_uuid(
            self.context, self.supplied.uuid,
            expected_attrs=['system_metadata'])
        if (op['instance_uuid'] != current.uuid or
                op['project_id'] != current.project_id or
                op['project_id'] != self.supplied.project_id or
                op['host'] != self.manager.host or
                current.host != op['host'] or
                self.supplied.host != current.host):
            raise exception.LunHotplugConflict()
        if op['status'] not in repository.TERMINAL:
            if (current.vm_state != 'active' or
                    current.task_state != task_states.VOLUME_HOTPLUG or
                    op['task_state'] != task_states.VOLUME_HOTPLUG or
                    self.topology()['active_operation_id'] != op['id']):
                raise exception.LunHotplugConflict()
        if claimed and (not self.owner or
                        op['executor_id'] != self.owner['executor_id'] or
                        op['generation'] != self.owner['generation']):
            raise exception.LunHotplugConflict()
        if self._dispatch is not None:
            phase, revision = self._dispatch
            if (op['revision'] != revision or op['phase'] != phase or
                    op['phases'].get(phase) != 'DISPATCHED'):
                raise exception.LunHotplugConflict()
        self.instance = current
        if claimed and op['kind'] == 'attach' and (
                'bdm_create' in op['native_intents']):
            self.check_plan()
            if (self._dispatch is not None and
                    self._dispatch[0] in ('disk_live', 'disk_config')):
                reference = self.sealed(self._dispatch[0])['intent'][
                    'identity']['connection_ref']
                bdm = self.bdm()
                if (bdm.attachment_id != op['attachment_id'] or
                        reference['bdm_uuid'] != bdm.uuid or
                        reference['volume_id'] != bdm.volume_id or
                        reference['connection_sha256'] != digest(
                            jsonutils.loads(bdm.connection_info))):
                    raise exception.LunHotplugConflict()
        if claimed and op['kind'] == 'detach' and (
                'disk_live' in op['native_intents']):
            self.detach_plan()
            if op['phase'] not in ('bdm_destroy', 'allocation_release'):
                self.detach_bdm()
        return op

    def check_plan(self):
        """Never reinterpret a reserved address/name from mutable DB state."""
        plan = self.sealed('bdm_create')['plan']
        if plan != self.plan:
            raise exception.LunHotplugConflict()
        actual, expected = self.topology(), plan['topology']
        for key in ('controllers', 'machine', 'preserved_devices',
                    'boot_policy_anchor'):
            if actual[key] != expected[key]:
                raise exception.LunHotplugConflict()
        allocations = copy.deepcopy(actual['allocations'])
        if self.op['volume_id'] in allocations:
            allocation = allocations[self.op['volume_id']]
            # First identity is sealed before the atomic CI/WWID write. Only
            # that not-yet-confirmed write may still have no durable WWID.
            if ('wwid' in allocation or
                    self.op['phases'].get('bdm_connected') == 'CONFIRMED'):
                self.require_saved_identity(allocation)
            allocation.pop('wwid', None)
        if allocations != expected['allocations']:
            raise exception.LunHotplugConflict()

    def update(self, changes, topology=None):
        self.check_guard()
        self.op = repository.update(
            self.context, self.op['id'], self.op['revision'], changes,
            topology=topology, owner=self.owner)

    def sealed(self, phase):
        seal = self.op['native_intents'][phase]
        payload = seal['payload']
        if (digest(payload) != seal['sha256'] or
                type(payload.get('version')) is not int or
                payload['version'] != FLOW_VERSION or
                payload.get('kind') != self.op['kind'] or
                payload.get('phase') != phase or
                payload.get('flow') != list(self.flow)):
            raise exception.LunHotplugConflict()
        return copy.deepcopy(payload['arguments'])

    def run_phase(self, phase, arguments, send, observe):
        """Reusable sealed-phase primitive; detach supplies its own flow.

        No writer context spans send/observe. Only the dispatching stack can
        send. A restarted executor never enters this method for a claimed op.
        """
        self.check_guard()
        position = self.flow.index(phase)
        if (self.op['phases'].get(phase) != 'NOT_SENT' or
                any(self.op['phases'].get(p) != 'CONFIRMED'
                    for p in self.flow[:position])):
            raise exception.LunHotplugConflict()
        payload = dict(version=FLOW_VERSION, kind=self.op['kind'], phase=phase,
                       flow=list(self.flow), arguments=arguments)
        self.op = repository.seal_native_intent(
            self.context, self.op['id'], self.op['revision'], phase,
            payload, self.owner)
        self.check_guard()
        self.op = repository.dispatch(
            self.context, self.op['id'], self.op['revision'], phase,
            self.owner)
        self._dispatch = (phase, self.op['revision'])
        scope = (_ConnectionInvocation(self)
                 if phase in ('connect', 'disconnect') else None)
        try:
            self.check_guard()
            saved = self.sealed(phase)
            if scope is not None:
                self._connection_scope = scope
                result = scope.run_helper(lambda: send(saved))
                scope.verify()
                observe(saved, result)
                scope.verify()
                self.op = repository.confirm(
                    self.context, self.op['id'], self.op['revision'], phase,
                    self.owner)
                return result
            result = send(saved)
        except BaseException:
            if scope is not None:
                scope.mark_incomplete()
            raise
        finally:
            self._dispatch = None
            self._connection_scope = None
        self.check_guard()
        observe(saved, result)
        self.check_guard()
        self.op = repository.confirm(
            self.context, self.op['id'], self.op['revision'], phase,
            self.owner)
        return result

    def bdm(self):
        rows = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, self.op['instance_uuid'])
        rows = [b for b in rows if b.volume_id == self.op['volume_id']]
        if len(rows) != 1:
            raise exception.LunHotplugConflict()
        bdm = rows[0]
        if (bdm.uuid != self.op['bdm_uuid'] or bdm.device_type != 'lun' or
                (self.op['kind'] == 'detach' and (bdm.boot_index == 0 or
                 (self.instance.root_device_name is not None and
                  bdm.device_name == self.instance.root_device_name))) or
                bdm.disk_bus != 'scsi' or bdm.delete_on_termination or
                bdm.source_type != 'volume' or
                bdm.destination_type != 'volume' or
                bdm.device_name != self.plan['device_name']):
            raise exception.LunHotplugConflict()
        return bdm

    def attachment(self, attachment_id=None):
        ident = attachment_id or self.op['attachment_id']
        record = attachment_record(self.manager.volume_api.attachment_get(
            self.context, ident))
        if (record['id'] != ident or
                record['instance'] != self.op['instance_uuid'] or
                record['volume_id'] != self.op['volume_id']):
            raise exception.LunHotplugConflict()
        return record

    def prepared_ci(self, record):
        ci = copy.deepcopy(record['connection_info'])
        for value in (ci.get('serial'), ci.get('volume_id'),
                      ci.get('data', {}).get('volume_id')):
            if value is not None and value != self.op['volume_id']:
                raise exception.LunHotplugConflict()
        ci.setdefault('serial', self.op['volume_id'])
        return ci

    def write_bdm(self, phase, values, identity=None):
        def send(saved):
            self.op = repository.write_bdm(
                self.context, self.op['id'], self.op['revision'], phase,
                self.owner)

        def observe(saved, result):
            bdm = self.bdm()
            if any(getattr(bdm, k) != v for k, v in saved['values'].items()):
                raise exception.LunHotplugConflict()
            if phase == 'bdm_connected':
                self.require_saved_identity()

        arguments = {'values': values}
        if phase == 'bdm_create':
            arguments['plan'] = self.plan
        elif phase == 'bdm_connected':
            arguments['identity'] = identity
        self.run_phase(phase, arguments, send, observe)

    def require_attachment(self, statuses):
        record = self.attachment()
        if (record['status'] not in statuses or
                self.bdm().attachment_id != record['id']):
            raise exception.LunHotplugConflict()
        return record

    def connection(self):
        bdm = self.bdm()
        self.require_attachment(('attaching', 'attached'))
        ci = jsonutils.loads(bdm.connection_info)
        phase = ('bdm_connected' if self.op['phases'].get('bdm_connected') ==
                 'CONFIRMED' else 'bdm_prepare')
        protected = jsonutils.loads(self.sealed(phase)['values'][
            'connection_info'])
        if ci != protected:
            raise exception.LunHotplugConflict()
        # A freshly read attachment must not silently broaden the original
        # Cinder authorization or substitute a different volume identity.
        current = self.prepared_ci(self.attachment())
        authorization = self.adapter.connection_intent(
            'connect', self.op['bdm_uuid'], self.op['attachment_id'], current,
            encrypted=False, multiattach=False)['connection_identity']
        original = self.sealed('connect')['intent']['connection_identity']
        if authorization != original:
            raise exception.LunHotplugConflict()
        return ci

    def require_saved_identity(self, allocation=None):
        """A later proof cannot rediscover or replace the first physical WWID.

        Native observe_connected already validated/normalized this immutable
        identity before bdm_connected was sealed. Exact equality therefore
        requires the durable WWID to be present and in that normalized form.
        """
        initial = self.sealed('bdm_connected')['identity']
        if allocation is None:
            allocation = self.topology()['allocations'][self.op['volume_id']]
        wwid = initial['wwid']
        if (not isinstance(wwid, str) or not wwid or
                allocation.get('wwid') != wwid):
            raise exception.LunHotplugConflict()
        return initial

    def connected(self):
        ci = self.connection()
        original = self.sealed('connect')['intent']
        allocation = self.topology()['allocations'][self.op['volume_id']]
        initial = self.require_saved_identity(allocation)
        observed = self.adapter.observe_connected(
            ci, allocation, original['connection_identity'],
            saved_wwid=initial['wwid'])
        if (observed.get('state') != 'CONNECTED' or any(
                observed['identity'][key] != initial[key] for key in (
                    'wwid', 'connection_ref', 'protocol',
                    'authorized_paths'))):
            raise exception.LunHotplugConflict()
        return observed['identity']

    def device_phase(self, phase, config, identity=None):
        scope = phase.rsplit('_', 1)[1]
        intent = self.adapter.device_intent('attach', scope, config, identity)

        def before_send():
            # Backing observations may block. Refresh exact storage binding
            # and Cinder authorization, then the committed dispatch guard.
            if identity is not None:
                self.connection()
            self.check_guard()

        def send(saved):
            self.require_attachment(('reserved', 'attaching', 'attached'))
            if self.adapter.observe_device(saved['intent']) != {
                    'state': 'ABSENT'}:
                raise exception.LunHotplugConflict()
            if saved['intent'].get('identity') is not None:
                actual = self.connected()
                if (actual['connection_ref'] != saved['intent']['identity'][
                        'connection_ref'] or actual['wwid'] !=
                        saved['intent']['identity']['wwid']):
                    raise exception.LunHotplugConflict()
            self.adapter.execute_device(
                saved['intent'], XMLSnapshot(saved['xml']),
                before_send=before_send)

        def observe(saved, result):
            if self.adapter.observe_device(saved['intent']) != {
                    'state': 'MATCH'}:
                raise exception.LunHotplugConflict()

        self.run_phase(phase, dict(intent=intent, xml=config.to_xml()),
                       send, observe)

    def available_volume(self):
        volume = self.manager.volume_api.get_lun_volume(
            self.context, self.op['volume_id'])
        if (volume['id'] != self.op['volume_id'] or
                volume['project_id'] != self.op['project_id'] or
                volume['status'] != 'available' or volume['attachments'] or
                volume['encrypted'] is not False or
                volume['multiattach'] is not False or
                volume['volume_type_id'] not in
                CONF.compute.lun_hotplug_allowed_volume_type_ids or
                self.manager.volume_api.attachment_get_all(
                    self.context, volume_id=self.op['volume_id'])):
            raise exception.LunHotplugUnsupported()
        return volume

    def attach(self):
        request = request_contract(self.op['request'])
        if (not CONF.compute.enable_lun_hotplug or
                not CONF.compute.device_mutation_enabled or
                not self.manager.driver.capabilities.get(
                    'supports_lun_hotplug', False)):
            raise exception.LunHotplugUnsupported()
        service = objects.Service.get_by_host_and_binary(
            self.context, self.manager.host, 'nova-compute')
        if service.version < 81 or service.disabled or service.forced_down:
            raise exception.LunHotplugUnsupported()
        for family, version in (('storage', 3), ('network', 1), ('pvs', 1)):
            self.manager.require_device_mutation_contract(
                self.context, family, version)
        api = self.manager.volume_api
        volume = self.available_volume()
        self.volume_type = volume['volume_type_id']
        self.adapter = self.manager.driver.get_lun_hotplug_adapter(
            self.instance)
        self.original_topology = self.topology()
        ready = self.adapter.readiness(self.original_topology)
        if type(ready.get('version')) is not int or ready['version'] != 1:
            raise exception.LunHotplugUnsupported()
        bdms = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, self.instance.uuid)
        if any(b.volume_id == self.op['volume_id'] for b in bdms):
            raise exception.LunHotplugConflict()
        bdm_uuid = uuidutils.generate_uuid()
        candidate = objects.BlockDeviceMapping(
            self.context, uuid=bdm_uuid, device_name=request['device'],
            disk_bus='scsi', device_type='lun', source_type='volume',
            destination_type='volume', volume_id=self.op['volume_id'],
            delete_on_termination=False, boot_index=-1, guest_format=None)
        name = self.manager._get_device_name_for_instance(
            self.instance, bdms, candidate)
        if (not isinstance(name, str) or
                not re.fullmatch(r'/dev/sd[a-z]+', name) or
                (request['device'] is not None and
                 name != request['device']) or
                any(b.device_name == name for b in bdms)):
            raise exception.LunHotplugUnsupported()
        self.op = repository.initial_source_inputs(self.context,
            self.op['id'], self.op['revision'], self.owner)
        xmls, source_context = self.adapter.initial_source()
        self.op = repository.initial_source_candidate(self.context,
            self.op['id'], self.op['revision'], self.owner, xmls,
            source_context)
        source = self.op['observations']['initial_source']['candidate']
        planned, allocation, meta = self.adapter.preflight(
            source, self.op['volume_id'], bdm_uuid)
        from nova.virt.libvirt import lun_firmware
        firmware_owner = dict(role='compute', id=self.owner['executor_id'],
            host=self.owner['host'], generation=self.owner['generation'])
        evidence = lun_firmware.observe(source, self.instance, firmware_owner,
            self.op['id'], purpose='initial_lun_attach')
        fresh, current_context = self.adapter.initial_source()
        if current_context != source_context:
            raise exception.LunHotplugConflict()
        self.op = repository.initial_source_publish(self.context,
            self.op['id'], self.op['revision'], self.owner, fresh, evidence)
        self.original_topology = self.topology()
        planned['revision'] = self.original_topology['revision']
        new = [c for c in planned['controllers']
               if c not in self.original_topology['controllers']]
        self.flow = tuple(p for p in ATTACH_FLOW
                          if new or not p.startswith('controller_'))
        self.plan = dict(device_name=name, bdm_uuid=bdm_uuid,
                         volume_type_id=self.volume_type,
                         topology=semantic_topology(planned))
        self.update({'bdm_uuid': bdm_uuid,
                     'phases': {p: 'NOT_SENT' for p in self.flow}},
                    topology=planned)
        self.write_bdm('bdm_create', dict(
            uuid=bdm_uuid, instance_uuid=self.instance.uuid,
            volume_id=self.op['volume_id'], device_name=name, disk_bus='scsi',
            device_type='lun', source_type='volume', destination_type='volume',
            delete_on_termination=False, boot_index=-1))

        def create(saved):
            self.bdm()
            if self.available_volume()['volume_type_id'] != self.volume_type:
                raise exception.LunHotplugConflict()
            self.check_guard()
            return api.attachment_create_once(self.context, **saved)

        def created(saved, result):
            record = attachment_record(result)
            confirmed = self.attachment(record['id'])
            if confirmed['status'] != 'reserved':
                raise exception.LunHotplugConflict()
            self.update({'attachment_id': record['id']})

        self.run_phase('attachment_create', dict(
            volume_id=self.op['volume_id'], instance_id=self.instance.uuid),
            create, created)
        self.write_bdm('bdm_link', {'attachment_id': self.op['attachment_id']})
        if new:
            config = self.adapter.controller_config(new[0])
            for scope in ('live', 'config'):
                self.device_phase('controller_' + scope, config)
        connector = self.manager.driver.get_volume_connector(self.instance)

        def update_attachment(saved):
            self.require_attachment(('reserved',))
            self.check_guard()
            return api.attachment_update_once(self.context, **saved)

        def updated(saved, result):
            returned = attachment_record(result)
            current = self.require_attachment(('attaching',))
            if returned != current:
                raise exception.LunHotplugConflict()

        self.run_phase('attachment_update', dict(
            attachment_id=self.op['attachment_id'], connector=connector,
            mountpoint=name),
            update_attachment, updated)
        ci = self.prepared_ci(self.require_attachment(('attaching',)))
        # Validate protocol/authorization before connect preparation.
        intent = self.adapter.connection_intent(
            'connect', bdm_uuid, self.op['attachment_id'], ci,
            encrypted=False, multiattach=False)
        self.write_bdm('bdm_prepare', {'connection_info': jsonutils.dumps(ci)})

        def connect(saved):
            current = self.connection()
            if digest(current) != saved['intent']['connection_sha256']:
                raise exception.LunHotplugConflict()
            self.adapter.execute_connection(
                saved['intent'], current, bdm_uuid=self.op['bdm_uuid'],
                attachment_id=self.op['attachment_id'],
                before_send=self._connection_scope.check_authority,
                scope=self._connection_scope)
            return current

        first_identity = {}

        def connected(saved, result):
            proof = self.adapter.observe_connected(
                result, allocation, saved['intent']['connection_identity'])
            if proof.get('state') != 'CONNECTED':
                raise exception.LunHotplugConflict()
            first_identity.update(copy.deepcopy(proof['identity']))

        ci = self.run_phase('connect', {'intent': intent}, connect, connected)
        self.write_bdm('bdm_connected',
                       {'connection_info': jsonutils.dumps(ci)},
                       identity=first_identity)
        verified = self.connected()
        allocation = self.topology()['allocations'][self.op['volume_id']]
        config, identity = self.adapter.disk_config(
            self.connection(), allocation, name[5:], meta,
            saved_wwid=allocation['wwid'])
        if identity['connection_ref'] != verified['connection_ref']:
            raise exception.LunHotplugConflict()
        for scope in ('live', 'config'):
            self.device_phase('disk_' + scope, config, identity)

        def complete(saved):
            self.require_attachment(('attaching',))
            self.connected()
            for phase in ('disk_live', 'disk_config'):
                observed = self.adapter.observe_device(
                    self.sealed(phase)['intent'])
                if observed != {'state': 'MATCH'}:
                    raise exception.LunHotplugConflict()
            self.check_guard()
            api.attachment_complete_once(self.context, **saved)

        self.run_phase('attachment_complete', {
            'attachment_id': self.op['attachment_id']},
            complete,
            lambda a, result: self.require_attachment(('attached',)))
        self.verify_invariant()
        self.update({'observations': {'invariant_verified': True}})
        self.check_guard()
        self.op = repository.finish(self.context, self.op['id'],
                                    self.op['revision'], 'succeeded',
                                    owner=self.owner)

    def verify_invariant(self):
        self.check_guard()
        self.adapter.readiness(self.topology())
        identity = self.connected()
        self.require_attachment(('attached',))
        volume = self.manager.volume_api.get_lun_volume(
            self.context, self.op['volume_id'])
        attachments = volume['attachments']
        if (volume['id'] != self.op['volume_id'] or
                volume['project_id'] != self.op['project_id'] or
                volume['volume_type_id'] != self.volume_type or
                volume['encrypted'] is not False or
                volume['multiattach'] is not False or
                volume['status'] != 'in-use' or len(attachments) != 1 or
                attachments[0].get('attachment_id') !=
                self.op['attachment_id'] or
                attachments[0].get('server_id', self.instance.uuid) !=
                self.instance.uuid):
            raise exception.LunHotplugConflict()
        all_refs = self.manager.volume_api.attachment_get_all(
            self.context, volume_id=self.op['volume_id'])
        if (len(all_refs) != 1 or
                attachment_record(all_refs[0]) != self.attachment()):
            raise exception.LunHotplugConflict()
        for phase in self.flow:
            if phase.startswith(('disk_', 'controller_')):
                intent = self.sealed(phase)['intent']
                observed = self.adapter.observe_device(intent)
                if (observed != {'state': 'MATCH'} or
                        (phase.startswith('disk_') and
                         (intent['identity']['connection_ref'] !=
                          identity['connection_ref'] or
                          intent['identity']['wwid'] != identity['wwid']))):
                    raise exception.LunHotplugConflict()

    def detach_plan(self):
        plan = self.sealed('disk_live')['plan']
        if plan != self.plan:
            raise exception.LunHotplugConflict()
        actual = semantic_topology(self.topology())
        allowed = [plan['topology']]
        if self.op['phases'].get('allocation_release') in (
                'DISPATCHED', 'UNKNOWN', 'CONFIRMED'):
            allowed.append(plan['released_topology'])
        if actual not in allowed:
            raise exception.LunHotplugConflict()
        if (self.op['phases'].get('allocation_release') == 'CONFIRMED' and
                actual != plan['released_topology']):
            raise exception.LunHotplugConflict()
        return plan

    def detach_bdm(self):
        bdm = self.bdm()
        if bdm_binding(bdm) != self.plan['bdm']:
            raise exception.LunHotplugConflict()
        return bdm

    def detach_connection(self):
        ci = jsonutils.loads(self.detach_bdm().connection_info)
        current = self.prepared_ci(self.require_attachment(('attached',)))
        authorized = self.adapter.connection_intent(
            'disconnect', self.op['bdm_uuid'], self.op['attachment_id'],
            current, encrypted=False, multiattach=False)
        if authorized['connection_identity'] != self.plan[
                'connection_intent']['connection_identity']:
            raise exception.LunHotplugConflict()
        if digest(ci) != self.plan['connection_intent']['connection_sha256']:
            raise exception.LunHotplugConflict()
        return ci

    def detach_connected(self):
        ci = self.detach_connection()
        allocation = self.topology()['allocations'][self.op['volume_id']]
        original = self.plan['intents']['live']['identity']
        if allocation.get('wwid') != original['wwid']:
            raise exception.LunHotplugConflict()
        result = self.adapter.observe_connected(
            ci, allocation, self.plan['connection_intent'][
                'connection_identity'], saved_wwid=original['wwid'])
        if (result.get('state') != 'CONNECTED' or any(
                result['identity'][key] != original[key] for key in (
                    'wwid', 'connection_ref', 'protocol',
                    'authorized_paths'))):
            raise exception.LunHotplugConflict()
        return ci

    def detach_topology(self, live, config):
        if self.adapter.observe_detach_topology(
                self.plan['topology_intent'],
                {'live': live, 'config': config}) != {'state': 'MATCH'}:
            raise exception.LunHotplugConflict()

    def detach_send_guard(self):
        """Revalidate bindings and prerequisites after adapter reads."""
        self.detach_connection()
        phase = self._dispatch[0]
        self.detach_topology(phase != 'disk_live', phase == 'disconnect')
        if phase == 'disconnect':
            self.disks_absent()
        elif phase == 'disk_config':
            if self.adapter.observe_device(self.plan['intents']['live']) != {
                    'state': 'ABSENT'}:
                raise exception.LunHotplugConflict()
        self.detach_bdm()
        self.check_guard()

    def disks_absent(self):
        self.detach_topology(True, True)
        if observe_detach_devices(self.adapter, self.plan['intents']) != {
                'live': 'ABSENT', 'config': 'ABSENT'}:
            raise exception.LunHotplugConflict()
        self.adapter.readiness(self.plan['released_topology'])

    def transport_absent(self):
        self.disks_absent()
        if self.adapter.observe_connection(
                self.plan['connection_intent'],
                self.plan['intents']['live']['identity']['wwid']) != {
                    'state': 'ABSENT'}:
            raise exception.LunHotplugConflict()

    def attachment_absent(self):
        if not observe_attachment_absent(
                self.context, self.manager.volume_api,
                self.op['attachment_id'], self.op['volume_id']):
            raise exception.LunHotplugConflict()
        volume = self.manager.volume_api.get_lun_volume(
            self.context, self.op['volume_id'])
        if (volume['id'] != self.op['volume_id'] or
                volume['project_id'] != self.op['project_id'] or
                volume['encrypted'] is not False or
                volume['multiattach'] is not False or
                volume['status'] != 'available' or volume['attachments']):
            raise exception.LunHotplugConflict()

    def bdm_absent(self):
        if not observe_bdm_absent(self.context, self.op['instance_uuid'],
                                  self.op['volume_id'], self.op['bdm_uuid']):
            raise exception.LunHotplugConflict()

    def allocation_released(self):
        if (semantic_topology(self.topology()) !=
                self.plan['released_topology']):
            raise exception.LunHotplugConflict()

    def verify_detach_invariant(self):
        """Pure observations, usable independently of any phase send."""
        self.transport_absent()
        self.attachment_absent()
        self.bdm_absent()
        self.adapter.readiness(self.plan['released_topology'])

    def detach(self):
        request = self.op['request']
        if (not isinstance(request, dict) or set(request) != {'version'} or
                type(request['version']) is not int or
                request['version'] != 1 or
                not self.manager.driver.capabilities.get(
                    'supports_lun_hotplug', False)):
            raise exception.LunHotplugUnsupported()
        api = self.manager.volume_api
        self.adapter = self.manager.driver.get_lun_hotplug_adapter(
            self.instance)
        topology = self.topology()
        allocation = topology['allocations'][self.op['volume_id']]
        rows = objects.BlockDeviceMappingList.get_by_instance_uuid(
            self.context, self.op['instance_uuid'])
        rows = [b for b in rows if b.volume_id == self.op['volume_id']]
        if (len(rows) != 1 or rows[0].uuid != allocation['bdm_uuid'] or
                not rows[0].attachment_id or not allocation.get('wwid')):
            raise exception.LunHotplugConflict()
        bdm = rows[0]
        self.plan = dict(device_name=bdm.device_name, bdm=bdm_binding(bdm))
        self.flow = DETACH_FLOW
        self.update({'bdm_uuid': bdm.uuid, 'attachment_id': bdm.attachment_id})
        self.bdm()
        ci = jsonutils.loads(bdm.connection_info)
        record = self.require_attachment(('attached',))
        volume = api.get_lun_volume(self.context, self.op['volume_id'])
        refs = api.attachment_get_all(self.context,
                                      volume_id=self.op['volume_id'])
        if (volume['id'] != self.op['volume_id'] or
                volume['project_id'] != self.op['project_id'] or
                volume['encrypted'] is not False or
                volume['multiattach'] is not False or
                volume['status'] != 'in-use' or
                len(volume['attachments']) != 1 or
                volume['attachments'][0].get('attachment_id') !=
                bdm.attachment_id or
                volume['attachments'][0].get(
                    'server_id', self.instance.uuid) != self.instance.uuid or
                len(refs) != 1 or
                attachment_record(refs[0]) != record):
            raise exception.LunHotplugConflict()
        configs, intents = self.adapter.detach_preflight(
            topology, ci, bdm_uuid=bdm.uuid, attachment_id=bdm.attachment_id,
            volume_id=self.op['volume_id'], target_dev=bdm.device_name[5:])
        self.plan.update(
            topology_intent=self.adapter.detach_topology_intent(
                topology, self.op['volume_id']),
            topology=semantic_topology(topology),
            released_topology=semantic_topology(
                lun_topology.release_allocation(
                    topology, self.op['volume_id'])), intents=intents,
            connection_intent=self.adapter.connection_intent(
                'disconnect', bdm.uuid, bdm.attachment_id, ci,
                encrypted=False, multiattach=False))
        self.detach_connected()
        self.update({'phases': {p: 'NOT_SENT' for p in self.flow}})
        for scope in ('live', 'config'):
            def send(saved):
                self.detach_connected()
                if scope == 'config' and self.adapter.observe_device(
                        self.plan['intents']['live']) != {'state': 'ABSENT'}:
                    raise exception.LunHotplugConflict()
                if self.adapter.observe_device(saved['intent']) != {
                        'state': 'MATCH'}:
                    raise exception.LunHotplugConflict()
                self.adapter.execute_device(
                    saved['intent'], XMLSnapshot(saved['xml']),
                    before_send=self.detach_send_guard)

            def absent(saved, result):
                observed = (self.adapter.wait_live_absent(saved['intent'])
                            if scope == 'live' else
                            self.adapter.observe_device(saved['intent']))
                if observed != {'state': 'ABSENT'}:
                    raise exception.LunHotplugConflict()
                self.detach_topology(True, scope == 'config')

            args = dict(intent=intents[scope], xml=configs[scope].to_xml())
            if scope == 'live':
                args['plan'] = self.plan
            self.run_phase('disk_' + scope, args, send, absent)

        def disconnect(saved):
            current = self.detach_connected()
            self.disks_absent()
            self.adapter.execute_connection(
                saved['intent'], current, bdm_uuid=self.op['bdm_uuid'],
                attachment_id=self.op['attachment_id'],
                before_send=self.detach_send_guard,
                scope=self._connection_scope)

        self.run_phase(
            'disconnect', {'intent': self.plan['connection_intent']},
            disconnect, lambda a, r: self.transport_absent())

        def delete(saved):
            self.detach_connection()
            self.transport_absent()
            self.detach_bdm()
            self.check_guard()
            api.attachment_delete_once(self.context, **saved)

        self.run_phase('attachment_delete', {
            'attachment_id': self.op['attachment_id']}, delete,
            lambda a, r: self.attachment_absent())

        def local_send(saved):
            self.transport_absent()
            self.attachment_absent()
            self.check_guard()
            self.op = repository.write_detach(
                self.context, self.op['id'], self.op['revision'],
                self.op['phase'], self.owner)

        self.run_phase('bdm_destroy', {'bdm': self.plan['bdm']}, local_send,
                       lambda a, r: self.bdm_absent())

        def release(saved):
            self.verify_detach_invariant()
            local_send(saved)

        self.run_phase('allocation_release', {
            'before': self.plan['topology'],
            'after': self.plan['released_topology']}, release,
            lambda a, r: self.allocation_released())
        self.verify_detach_invariant()
        self.check_guard()
        self.update({'observations': {'invariant_verified': True}})
        self.check_guard()
        self.op = repository.finish(self.context, self.op['id'],
                                    self.op['revision'], 'succeeded',
                                    owner=self.owner)

    def fail(self):
        """Preserve uncertainty even when a read finds a matching row."""
        try:
            self.refresh()
            # Lost Cinder create response: retain a unique attributable ID,
            # but never confirm it or assume there is no delayed duplicate.
            try:
                if (self.op['phase'] == 'attachment_create' and
                        not self.op['attachment_id']):
                    refs = self.manager.volume_api.attachment_get_all(
                        self.context, volume_id=self.op['volume_id'])
                    records = [attachment_record(r) for r in refs]
                    matches = [r for r in records if
                               r['instance'] == self.op['instance_uuid'] and
                               r['volume_id'] == self.op['volume_id']]
                    if len(matches) == 1:
                        self.update({'attachment_id': matches[0]['id']})
            except Exception:
                # Failed discovery cannot turn the prior dispatch back into
                # NOT_SENT, or prevent recording its uncertain outcome.
                pass
            self.refresh()
            dispatched = [p for p, state in self.op['phases'].items()
                          if state == 'DISPATCHED']
            if dispatched:
                self.op = repository.unknown(
                    self.context, self.op['id'], self.op['revision'],
                    dispatched[0], self.owner)
            if any(s != 'NOT_SENT' for s in self.op['phases'].values()):
                self.op = repository.update(
                    self.context, self.op['id'], self.op['revision'],
                    {'status': 'needs_reconciliation',
                     'reason_code': self.op['kind'] + '_uncertain',
                     'observations': {}},
                    owner=self.owner)
            else:
                if (self.original_topology is not None and
                        semantic_topology(self.original_topology) !=
                        semantic_topology(self.topology())):
                    original = dict(self.original_topology,
                                    revision=self.topology()['revision'])
                    self.op = repository.update(
                        self.context, self.op['id'], self.op['revision'], {},
                        topology=original, owner=self.owner)
                self.op = repository.finish(
                    self.context, self.op['id'], self.op['revision'], 'failed',
                    owner=self.owner,
                    reason_code=self.op['kind'] + '_rejected')
        except Exception:
            # A stale owner cannot advance. Leave the durable evidence intact.
            self.refresh()
