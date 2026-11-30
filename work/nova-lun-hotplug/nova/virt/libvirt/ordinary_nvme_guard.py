# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Private owned NVMe consumer bridge; durable authority stays in the journal."""
import copy
import contextlib
import os

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md_reservations as reservations
from nova.compute import ordinary_md_runtime as runtime
from nova.compute import ordinary_nvme_consumer as consumer


class Guard:
    def __init__(self, host, context, local_host, *, driver=None):
        from nova.virt.libvirt.host import Host
        if not isinstance(host, Host) or not context.is_admin:
            common.conflict()
        self.native_host, self.host = host, local_host
        self._driver = driver
        self.reader = runtime.Reader(context, local_host)

    def require_driver(self, driver=None):
        from nova.virt.libvirt.driver import LibvirtDriver
        if (type(self._driver) is not LibvirtDriver or
                self._driver._host is not self.native_host or
                getattr(self.native_host, '_ordinary_nvme_guard', None) is not self or
                driver is not None and driver is not self._driver):
            common.conflict()

    def qualify(self, driver=None):
        """Original control owner only; this observation is not a permit."""
        from nova.compute import device_mutation_repository, device_mutation_wire
        from nova import exception
        try:
            self.require_driver(driver)
            context = self.reader.context
            return device_mutation_wire.ordinary_nvme_reply(
                device_mutation_repository.require_ordinary_nvme(context, self.host),
                self.host, self.reader.cell_uuid or getattr(context, 'cell_uuid', None))
        except BaseException:
            raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def consumer(self, instance, ci, action, arguments, *, initialization=None, driver=None):
        return LegacyCall(self, instance, ci, action, arguments,
                          initialization=initialization, driver=driver)

    def attach(self, context, driver, instance, bdm, volume_api):
        from nova.virt.libvirt.ordinary_nvme_attach import AttachCall
        return AttachCall(self, context, driver, instance, bdm, volume_api)

    def swap(self, context, driver, instance, bdm, new_volume, new_attachment_id,
             resize_to, is_cinder_migration, volume_api):
        from nova.virt.libvirt.ordinary_nvme_swap import SwapCall
        return SwapCall(self, context, driver, instance, bdm, new_volume,
                        new_attachment_id, resize_to, is_cinder_migration, volume_api)

    def issue(self, scope):
        """Owner only, inside Session.native's existing external host gate."""
        from nova.compute.lun_startup import Invocation
        if (not isinstance(scope, Invocation) or scope._owner_thread != runtime.THREAD.get_ident() or
                scope._started or scope.uncertain or scope.grant['phase'] != 'resume'):
            common.conflict()
        record = scope.session.record
        if record['admitted_host'] != self.host or consumer.prepared(record) is None:
            common.conflict()
        state, grant = consumer.resume_state(record)
        if state != 'DISPATCHED' or grant != scope.grant or scope.intent != {}:
            common.conflict()
        self.reader.refresh()
        if self.reader.cell_uuid != record['action_receipts']['md_cell']:
            common.conflict()
        expected = reservations.pending(record)
        own = [value for value in self.reader.values if value['operation_id'] == record['id']]
        if not expected or own != expected:
            common.conflict()
        runtime.STATE.require_available(self.host, expected)
        for value in self.reader.values:
            if value['operation_id'] != record['id'] and any(reservations.overlap(value, wanted) for wanted in expected):
                common.conflict()
        return Permit(self, scope, consumer.selected(record))


class Permit:
    def __init__(self, guard, scope, bindings):
        self.guard, self.scope, self.pid = guard, scope, os.getpid()
        self.grant = copy.deepcopy(scope.grant)
        self.instance_uuid = scope.session.record['instance_uuid']
        self.bindings = copy.deepcopy(bindings)
        self.realized = []
        self._connections = []

    def check(self, host, instance, ci, action):
        self.scope.check_native()
        if (host is not self.guard.native_host or os.getpid() != self.pid or
                instance.uuid != self.instance_uuid or self.scope.grant != self.grant or
                action not in ('connect', 'disconnect')):
            common.conflict()
        if ci not in [binding['connection_info'] for binding in self.bindings] + self.realized:
            common.conflict()

    def connected(self, host, instance, before, after, result=None):
        self.check(host, instance, before, 'connect')
        if not isinstance(after, dict) or not isinstance(after.get('data'), dict):
            common.conflict()
        projected = copy.deepcopy(after)
        path = projected['data'].pop('device_path', None)
        original = copy.deepcopy(before)
        original['data'].pop('device_path', None)
        if projected != original:
            common.conflict()
        from nova.virt.libvirt import ordinary_nvme_native
        if ordinary_nvme_native.connected_path(self.scope, before['data'], result) != path:
            common.conflict()
        if after not in self.realized:
            if len(self.realized) >= len(self.bindings):
                common.conflict()
            self.realized.append(copy.deepcopy(after))
        self._connections.append((copy.deepcopy(before), copy.deepcopy(after), result))

    def realization(self, host, instance, ci):
        return _realization(self, host, instance, ci)


def owned(host, instance, ci, action):
    """Check a live owned consumer before any backend/crypto leaf.

    Absence requires the fixed upper driver entry to publish a LegacyCall;
    readonly refresh alone never protects an unscoped effect's lifetime.
    """
    if ci.get('driver_volume_type') != 'nvmeof':
        return None
    scope = getattr(instance, '_startup_invocation', None)
    legacy = getattr(instance, '_ordinary_nvme_invocation', None)
    if scope is not None and legacy is not None: common.conflict()
    if legacy is not None:
        permit = getattr(legacy, '_ordinary_nvme_permit', None)
        if type(permit) not in (LegacyPermit, SwapPermit, AttachPermit, ScopedAttachPermit) or permit.scope is not legacy: common.conflict()
        permit.check(host, instance, ci, action)
        return permit
    if scope is None:
        return None
    permit = getattr(scope, '_ordinary_nvme_permit', None)
    if not isinstance(permit, Permit) or permit.scope is not scope:
        common.conflict()
    permit.check(host, instance, ci, action)
    return permit


class LegacyPermit:
    def __init__(self, guard, scope, instance, ci, action, initialization=None):
        self.initialization = initialization
        self.guard, self.scope, self.pid = guard, scope, os.getpid()
        self.grant, self.instance_uuid = copy.deepcopy(scope.grant), instance.uuid
        self.inputs, self.realized, self.action = [copy.deepcopy(ci)], [], action
        self._connections = []
        self._extension = None
        self.frontend = copy.deepcopy(scope.intent['request']['arguments'].get('frontend'))

    def check(self, host, instance, ci, action):
        self.scope.check_native()
        if (host is not self.guard.native_host or os.getpid() != self.pid or
                instance.uuid != self.instance_uuid or self.scope.grant != self.grant or
                action != self.action or ci not in self.inputs + self.realized):
            common.conflict()

    def connected(self, host, instance, before, after, result=None):
        self.check(host, instance, before, 'connect')
        if not isinstance(after, dict) or not isinstance(after.get('data'), dict): common.conflict()
        projected, original = copy.deepcopy(after), copy.deepcopy(before)
        path = projected['data'].pop('device_path', None); original['data'].pop('device_path', None)
        from nova.virt.libvirt import ordinary_nvme_native
        if (projected != original or self.realized and self.realized != [after] or
                ordinary_nvme_native.connected_path(self.scope, before['data'], result) != path):
            common.conflict()
        self.realized = [copy.deepcopy(after)]
        self._connections.append((copy.deepcopy(before), copy.deepcopy(after), result))

    def realization(self, host, instance, ci):
        if self.action == 'extend':
            from nova.virt.libvirt import ordinary_nvme_native
            self.check(host, instance, ci, 'extend')
            return ordinary_nvme_native.extended_path(self.scope, ci['data'], self._extension)
        return _realization(self, host, instance, ci)

    def extended(self, host, instance, ci, result):
        from nova.virt.libvirt import ordinary_nvme_native
        self.check(host, instance, ci, 'extend')
        ordinary_nvme_native.extended_path(self.scope, ci['data'], result)
        if self._extension is not None: common.conflict()
        self._extension = result


class AttachPermit(LegacyPermit):
    """One incoming connection, reusable only during its fixed lower/upper call."""
    def __init__(self, call, initialization):
        super().__init__(call.guard, call.scope, call.instance, call.connection,
                         'connect', initialization)
        self.call = call

    def check(self, host, instance, ci, action):
        self.scope.check_native()
        call = self.call
        if (host is not self.guard.native_host or os.getpid() != self.pid or
                instance is not call.instance or call.scope is not self.scope or
                self.scope.grant != self.grant or call.finished or
                not call._connecting or call._connected or action != 'connect' or
                ci not in self.inputs + self.realized):
            common.conflict()


class ScopedAttachPermit:
    """Exact original typed attach owner; no legacy request/session surrogate."""
    def __init__(self, call, initialization):
        from nova.virt.libvirt import ordinary_nvme_initialization
        from nova.virt.libvirt.ordinary_scoped_attach import ScopedCall
        if type(call) is not ScopedCall:
            common.conflict()
        call._owner()
        if (not getattr(call, '_nvme_context_active', False) or
                getattr(call, '_nvme_permit', None) is not None or
                type(initialization) is not ordinary_nvme_initialization._Claim or
                initialization.context is not call._initialization or
                initialization is not call._initialization_claim):
            common.conflict()
        initialization.check(call.driver, call.instance, call.scope)
        self.call, self.guard, self.scope = call, call.guard, call.scope
        self.initialization = initialization
        self.grant = copy.deepcopy(call.scope.grant)
        self._connections = []

    def check(self, host, instance, ci, action):
        from nova.virt.libvirt.ordinary_scoped_attach import require_driver
        call = self.call
        call._owner()  # Reject fork/thread changes before touching scope locks.
        if (getattr(call, '_nvme_permit', None) is not self or
                getattr(self.scope, '_ordinary_nvme_permit', None) is not self or
                getattr(instance, '_ordinary_nvme_invocation', None) is not self.scope or
                not call._nvme_context_active or call.scope is not self.scope or
                instance is not call.instance or ci is not call.connection or
                self.initialization is not call._initialization_claim or
                action != 'connect' or not getattr(call, '_connecting', False) or
                getattr(call, '_connect_complete', False)):
            common.conflict()
        binding = require_driver(self.scope)
        if host is not binding.owned_host or self.scope.grant != self.grant:
            common.conflict()
        call._continuation_record()
        self.initialization.check(call.driver, instance, self.scope)

    def before_connect(self, backend, ci):
        call = self.call
        self.check(backend.host, call.instance, ci, 'connect')
        if (backend is not call._volume_backend or backend.connector is not call._connector or
                getattr(call, '_lower_started', False)):
            common.conflict()
        call._lower_started = True
        self._before = copy.deepcopy(ci)
        call.scope.incoming_current(call.before, continuation=call)

    def original_driver(self, driver, instance, ci):
        """Resolve only this factory's owned copy to its original caller."""
        from nova.virt.libvirt.ordinary_scoped_attach import require_driver
        self.check(driver._host, instance, ci, 'connect')
        binding = require_driver(self.scope)
        if driver is not binding.driver or driver is not self.call._continuation_driver:
            common.conflict()
        return self.call.driver

    def connected(self, host, instance, before, after, result=None):
        from nova.virt.libvirt import ordinary_nvme_native
        call = self.call
        self.check(host, instance, call.connection, 'connect')
        if (not getattr(call, '_lower_started', False) or self._connections or
                before != self._before or call.connection != before):
            common.conflict()
        expected = copy.deepcopy(before)
        expected['data']['device_path'] = ordinary_nvme_native.connected_path(
            self.scope, before['data'], result)
        if after != expected:
            common.conflict()
        call._lower_result = result
        call._lower_result_snapshot = copy.deepcopy(dict(result))
        self._raw_path = result._raw_path
        self._connections.append((copy.deepcopy(before), copy.deepcopy(after), result))

    def realization(self, host, instance, ci):
        return _realization(self, host, instance, ci)


class SwapPermit(LegacyPermit):
    """Exact old/new roles of one private swap; no format/extend authority."""
    def __init__(self, call):
        super().__init__(call.guard, call.scope, call.instance, call.new, 'connect')
        self.call, self.old = call, copy.deepcopy(call.old)

    def check(self, host, instance, ci, action):
        self.scope.check_native()
        if (host is not self.guard.native_host or os.getpid() != self.pid or
                instance.uuid != self.instance_uuid or self.scope.grant != self.grant or
                self.call.scope is not self.scope or self.call.finished):
            common.conflict()
        if action == 'connect':
            if self.call._connected or self.call._switched or ci not in self.inputs + self.realized:
                common.conflict()
        elif action == 'disconnect':
            if not self.call._switched or self.call._disconnected or ci != self.old:
                common.conflict()
        else:
            common.conflict()



def _realization(permit, host, instance, ci):
    from nova.virt.libvirt import ordinary_nvme_native
    permit.check(host, instance, ci, 'connect')
    selected = [(before, result) for before, after, result in permit._connections if after == ci]
    if len(selected) != 1: common.conflict()
    before, result = selected[0]
    if ordinary_nvme_native.connected_path(permit.scope, before['data'], result) != ci['data']['device_path']:
        common.conflict()
    return result._raw_path


class LegacyCall:
    """Original-owner context for one fixed call, never a worker-RPC wrapper."""
    def __init__(self, guard, instance, ci, action, arguments, *, initialization=None, driver=None):
        self.guard, self.instance = guard, instance
        self.initialization, self.driver = initialization, driver
        self.ci, self.action, self.arguments = copy.deepcopy(ci), action, copy.deepcopy(arguments)
        self.thread, self.pid = runtime.THREAD.get_ident(), os.getpid()
        self.record = self.scope = self._gate = None
        self._entered = False

    def _owner(self):
        if self.thread != runtime.THREAD.get_ident() or self.pid != os.getpid(): common.conflict()

    def _unknown(self):
        from nova import objects
        from nova.compute import device_mutation
        if self.record is None: return
        try:
            self.record = objects.InstanceDeviceMutation.ordinary_nvme_unknown(
                self.guard.reader.context, self.record['id'], self.guard.host, self.guard.reader.cell_uuid,
                self.record['request']['consumer'], self.record['revision'], device_mutation.owner(self.record),
                self.record['phases']['legacy_nvme_' + self.action]['grant'])
        except Exception:
            pass  # DISPATCHED or a committed/lost CONFIRMED reply remains authoritative.

    def __enter__(self):
        from nova import exception
        try:
            return self._enter()
        except BaseException:
            if self.scope is not None and getattr(self.instance, '_ordinary_nvme_invocation', None) is self.scope:
                del self.instance._ordinary_nvme_invocation
            raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def _enter(self):
        from oslo_utils import uuidutils
        from nova import objects
        from nova.compute import lun_startup, ordinary_nvme_legacy
        self._owner()
        if self._entered or getattr(self.instance, '_startup_invocation', None) is not None or getattr(self.instance, '_ordinary_nvme_invocation', None) is not None:
            common.conflict()
        self._entered = True
        capability = self.guard.qualify(self.driver)
        if self.initialization is not None:
            from nova.virt.libvirt import ordinary_nvme_initialization
            if (type(self.initialization) is not ordinary_nvme_initialization._Claim or
                    self.action != 'connect' or self.arguments != {} or
                    self.driver is None or self.driver._host is not self.guard.native_host):
                common.conflict()
            self.arguments = dict(initialization=self.initialization.prepare(
                self.driver, self.instance, self.ci))
        elif 'initialization' in self.arguments:
            common.conflict()  # Public audit is not a live caller capability.
        if 'frontend' in self.arguments:
            common.conflict()  # Only the fixed current reader can supply this association.
        self._gate = contextlib.ExitStack()
        try:
            from nova.compute import volume_secret_contract as secrets
            volume = ordinary_nvme_legacy.volume_id(self.ci)
            if volume is not None:
                self._gate.enter_context(secrets.gate(self.guard.host, {volume}))
            # Nullable volume exclusion is durable host-wide, not a fake lock
            # identity. Existing owned resume already holds its outer gates.
            self._gate.enter_context(runtime.gate(self.guard.host))
            self.guard.reader.refresh()
            if self.guard.reader.cell_uuid != capability['cell_uuid']:
                common.conflict()
            runtime.STATE.require_host_available(self.guard.host)
            # Every such call carries the shared-parent potential-effect key.
            if self.guard.reader.values: common.conflict()
            expected_binding = None
            if self.action == 'extend' and volume is not None:
                from nova.compute import ordinary_nvme_swap, storage_contract
                from nova import exception
                try:
                    bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(
                        self.guard.reader.context, volume, self.instance.uuid)
                except exception.VolumeBDMNotFound:
                    bdm = None
                if bdm is not None:
                    binding = storage_contract.bdm_binding(bdm)
                    reply = objects.InstanceDeviceMutation.ordinary_swap_frontend(
                        self.guard.reader.context, self.guard.host, self.guard.reader.cell_uuid,
                        self.instance.project_id, binding)
                    common.exact(reply, ('version', 'host', 'cell_uuid', 'instance_uuid', 'reference'))
                    if (type(reply['version']) is not int or reply['version'] != 1 or
                            reply['host'] != self.guard.host or reply['cell_uuid'] != self.guard.reader.cell_uuid or
                            reply['instance_uuid'] != self.instance.uuid):
                        common.conflict()
                    if reply['reference'] is not None:
                        ordinary_nvme_swap.frontend_reference(reply['reference'])
                        if (binding['connection_info'] != self.ci or
                                not ordinary_nvme_swap.matches_frontend(reply['reference']['frontend'], binding)):
                            common.conflict()
                        expected_binding = copy.deepcopy(binding)
                        self.arguments['frontend'] = copy.deepcopy(reply['reference'])
            request = ordinary_nvme_legacy.request(self.action, self.instance.uuid,
                self.instance.project_id, self.guard.reader.cell_uuid, self.ci, self.arguments)
            self.record = objects.InstanceDeviceMutation.ordinary_nvme_publish(
                self.guard.reader.context, uuidutils.generate_uuid(), self.guard.host,
                self.guard.reader.cell_uuid, uuidutils.generate_uuid(), request,
                **({'expected_binding': expected_binding} if expected_binding is not None else {}))
            if self.record['request'] != request:
                common.conflict()
            status, grant = ordinary_nvme_legacy.state(self.record)
            if status != 'DISPATCHED': common.conflict()
            self.scope = lun_startup.Invocation(self, grant, ordinary_nvme_legacy.intent(self.record))
            if self.initialization is not None:
                self.initialization.bind(self.driver, self.instance, self.ci, self.scope)
            self.scope._ordinary_nvme_permit = LegacyPermit(self.guard, self.scope,
                self.instance, self.ci, self.action, self.initialization)
            runtime.STATE.register(self.guard.host, self.record, self.scope)
            self.instance._ordinary_nvme_invocation = self.scope
            with self.scope._lock:
                self.scope._started, self.scope._workers = True, 1
            return self
        except BaseException:
            try:
                self._unknown()
            finally:
                self._gate.__exit__(None, None, None)
            raise

    def __exit__(self, exc_type, error, traceback):
        from nova import exception
        try:
            result = self._exit(exc_type, error, traceback)
        except BaseException:
            raise exception.OrdinaryNVMeConsumerIncomplete() from None
        if error is not None:
            raise exception.OrdinaryNVMeConsumerIncomplete() from None
        return result

    def _exit(self, exc_type, error, traceback):
        from nova import objects
        from nova.compute import device_mutation
        from nova.virt.libvirt import ordinary_nvme_native
        self._owner()
        try:
            if getattr(self.instance, '_ordinary_nvme_invocation', None) is not self.scope:
                self.scope.mark_incomplete()
            with self.scope._lock:
                if error is not None: self.scope._uncertain = True
                if error is None and not self.scope._uncertain and self.scope._workers == 1:
                    self.scope._settled = True
                self.scope._workers -= 1
            if error is not None:
                self._unknown()
                if isinstance(error, ordinary_nvme_native.Uncertain):
                    common.conflict()
                return False
            self.scope.require_settled()
            output = dict(version=1, completed=True, action=self.action)
            self.record = objects.InstanceDeviceMutation.ordinary_nvme_confirm(
                self.guard.reader.context, self.record['id'], self.guard.host, self.guard.reader.cell_uuid,
                self.record['request']['consumer'], self.record['revision'], device_mutation.owner(self.record),
                self.scope.grant, output)
            runtime.STATE.acknowledge(self.guard.host, self.record, self.scope, output)
            return False
        except BaseException:
            self.scope.mark_incomplete()
            self._unknown()
            raise
        finally:
            if getattr(self.instance, '_ordinary_nvme_invocation', None) is self.scope:
                del self.instance._ordinary_nvme_invocation
            self._gate.__exit__(None, None, None)
