# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Private identity sequence belonging to one live incoming AttachCall.

No caller boolean/UUID grants creation. Original compute observations and the
os-brick worker are separate origins. Every fixed leaf belongs to the same
retained Invocation; this helper never confirms or acknowledges its parent.
"""
import copy
import ipaddress

from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_identity as identity
from os_brick.privileged import ordinary_connector_fc as fc

from nova import exception
import nova.conf
from nova.privsep import ordinary_connector as values
from nova.privsep import ordinary_connector_network as network
from nova.virt.libvirt import ordinary_connector_resolver as resolver
from nova.compute import device_mutation_contract as common
from nova.compute import lun_startup, ordinary_md_runtime as runtime
from nova.compute import ordinary_nvme_attach as contract
from nova.virt.libvirt import ordinary_connector_program as program
from nova.virt.libvirt import ordinary_nvme_attach, ordinary_scoped_attach
from nova.virt.libvirt import ordinary_detach_connector


class Owned:
    def __init__(self, call):
        self.call = call
        try:
            if type(call) not in (ordinary_nvme_attach.AttachCall, ordinary_scoped_attach.ScopedCall, ordinary_detach_connector.DetachCall):
                common.conflict()
            call._active()
            if call._discovered or getattr(call, '_connector_identity', None) is not None:
                common.conflict()
            self.scope = call.scope
            self.grant = copy.deepcopy(self.scope.grant)
            self.intent = copy.deepcopy(self.scope.intent if type(call) is ordinary_nvme_attach.AttachCall else
                                        self.scope.snapshot['phases'][self.scope._phase]['intent'])
            self.used = set()
            self._system = self._version = None
            self._consumed = False
            call._connector_identity = self
            self._check()
            self.compute = self._invoke('compute_origin')
            origin.validate_origin(self.compute)
            if self.compute['origin'] != 'compute':
                common.conflict()
            self.worker = self._invoke('worker_origin')
            origin.validate_origin(self.worker)
            if self.worker['origin'] != 'osbrick':
                common.conflict()
        except BaseException:
            self._fail()

    def _fail(self):
        if type(self.call) in (ordinary_scoped_attach.ScopedCall, ordinary_detach_connector.DetachCall):
            self.call._failed()
        if type(self.call) is ordinary_nvme_attach.AttachCall and self.call.scope is not None:
            self.call.scope.mark_incomplete()
        raise exception.OrdinaryNVMeConsumerIncomplete() from None

    def _check(self):
        call = self.call
        call._active()
        if (call._discovered or call.scope is not self.scope or
                getattr(call, '_connector_identity', None) is not self or self.scope.grant != self.grant):
            common.conflict()
        if type(call) is ordinary_nvme_attach.AttachCall:
            if (type(self.scope) is not lun_startup.Invocation or self.scope.session is not call or
                    self.scope.intent != self.intent or contract.state(call.record) != ('DISPATCHED', self.grant)):
                common.conflict()
        elif type(call) is ordinary_scoped_attach.ScopedCall:
            record = runtime.STATE.check_scoped(call.guard.host, self.scope)
            if record['phases'][self.scope._phase]['intent'] != self.intent:
                common.conflict()
        elif type(call) is ordinary_detach_connector.DetachCall:
            call._registered()
            if self.scope.snapshot['phases'][self.scope._phase]['intent'] != self.intent:
                common.conflict()
        else:
            common.conflict()
        with runtime.STATE.lock:
            entry = runtime.STATE.pending.get((call.guard.host, self.grant['id']))
            matched = entry is not None and entry.get('invocation') is self.scope and entry['grant'] == self.grant
        if not matched:
            common.conflict()

    def _native(self, step, args):
        # Closed fixed native wrapper. No DB/OVO/caller callback here. Context
        # is checked at this leaf entry AFTER the owner's yielding current RPC.
        self.scope.check_native()
        functions = dict(compute_origin=origin.observe_compute_origin,
            worker_origin=origin.observe_origin,
            system_uuid=origin.read_system_uuid, read=identity.read_identity,
            worker_read=origin.observe_identity, mkdir=origin.mkdir_identity,
            create=origin.create_identity, initiator=origin.read_initiator,
            fc=fc.fc_names, overlay=origin.root_overlay, flag=values.compute_flag,
            resolve=resolver.resolve, head=network.transport,
            interfaces=values.interface_addresses)
        if step != 'compute_origin':
            origin.require_origin(self.compute, origin.observe_compute_origin())
        self.scope.check_native()
        result = functions[step](*args)
        if step != 'compute_origin':
            origin.require_origin(self.compute, origin.observe_compute_origin())
        self.scope.check_native()
        return result

    def _version_on_owner(self):
        # Explicit ORIGINAL-OWNER coordinator, not a native-only leaf. The
        # registration here preserves the existing owner origin observations;
        # execute separately registers/launches its retained native worker.
        # Its current OVO/rendezvous stays on this owner, never that worker.
        self.call._owner()
        self.scope.check_native()
        origin.require_origin(self.compute, origin.observe_compute_origin())
        self.scope.check_native()
        result = program.nvme_version(self)
        origin.require_origin(self.compute, origin.observe_compute_origin())
        self.scope.check_native()
        return result

    def _invoke(self, step, *args):
        self._check()
        # Current durable owner/binding observation on the original owner,
        # outside the native worker and State lock. This refuses known drift;
        # it is not a lifetime fence against independent later DB writers.
        self.call._current()
        if step == 'version':
            if args:
                common.conflict()
            result = self.scope.native_call(self._version_on_owner)
        else:
            result = self.scope.native_call(self._native, step, copy.deepcopy(args))
        self._check()
        self.call._current()
        self._check()
        return copy.deepcopy(result)

    def _begin(self, step):
        self._check()
        if step in self.used:
            common.conflict()
        self.used.add(step)  # Consumed before dispatch, including lost replies.
        origin.require_origin(self.compute, self._invoke('compute_origin'))

    def system_uuid(self):
        try:
            self._begin('system_uuid')
            if self._version is not None:
                common.conflict()
            result = self._invoke('system_uuid', self.worker)
            common.exact(result, ('version', 'purpose', 'origin', 'kind', 'value'))
            if (type(result['version']) is not int or result['version'] != 1 or
                    result['purpose'] != 'system_uuid' or result['kind'] != 'read'):
                common.conflict()
            origin.require_origin(self.worker, result['origin'])
            identity._value('hostid', result['value'])
            self._system = result['value']
            return self._system
        except BaseException:
            self._fail()

    def nvme_present(self):
        try:
            self._begin('version')
            if self._system is None:
                common.conflict()
            result = self._invoke('version')
            common.exact(result, ('version', 'origin', 'present'))
            if type(result['version']) is not int or result['version'] != 1 or type(result['present']) is not bool:
                common.conflict()
            origin.require_origin(self.compute, result['origin'])
            self._version = result  # Only the fixed producer above supplies it.
            return result['present']
        except BaseException:
            self._fail()

    def _snapshot(self, step, expected, name):
        result = self._invoke(step, expected, name)
        identity.validate(result)
        origin.require_origin(expected, result['origin'])
        if result['name'] != name:
            common.conflict()
        return result

    def identity(self, role):
        try:
            self._begin(role)
            names = dict(nvme_nqn='hostnqn', nvme_hostid='hostid', lightos_nqn='hostnqn')
            if role not in names or self._version is None:
                common.conflict()
            if role != 'lightos_nqn' and not self._version['present']:
                common.conflict()
            if role == 'nvme_hostid' and 'nvme_nqn' not in self.used:
                common.conflict()
            if role == 'lightos_nqn' and self._version['present'] and 'nvme_hostid' not in self.used:
                common.conflict()
            if role != 'lightos_nqn' and 'lightos_nqn' in self.used:
                common.conflict()
            name = names[role]
            before = self._snapshot('read', self.compute, name)
            if before['kind'] != 'present':
                if role == 'lightos_nqn' or self._system is None:
                    # The original LightOS-only getter has no supplied UUID;
                    # its show/gen fallback is a separate required profile.
                    common.conflict()
                before = self._create(before, name)
            origin.require_origin(self.compute, self._invoke('compute_origin'))
            return before['file']['value']
        except BaseException:
            self._fail()

    def _create(self, before, name):
        remote = self._snapshot('worker_read', self.worker, name)
        identity.missing_target(before, remote)
        if before['kind'] == 'directory_absent':
            created = self._invoke('mkdir', self.worker, before, remote)
            identity.validate(created)
            origin.require_origin(self.worker, created['origin'])
            if (created['name'] != name or created['kind'] != 'file_absent' or
                    any(created['parents'][key] != remote['parents'][key] for key in ('root', 'etc')) or
                    created['parents']['nvme']['mode'] != 0o40755 or
                    created['parents']['nvme']['gid'] != 0):
                common.conflict()
            origin.require_origin(self.worker, self._invoke('worker_origin'))
            before = self._snapshot('read', self.compute, name)
            identity.missing_target(before, created)
            remote = created
        if before['kind'] != 'file_absent':
            common.conflict()
        expected_bytes = identity.creation(name, self._system)
        result = self._invoke('create', self.worker, before, remote, self._system)
        identity.validate(result)
        origin.require_origin(self.worker, result['origin'])
        if (result['kind'] != 'present' or result['name'] != name or
                result['parents'] != remote['parents'] or
                result['file']['value'] != expected_bytes.decode('ascii').strip() or
                result['file']['identity']['size'] != len(expected_bytes) or
                result['file']['identity']['mode'] != 0o100644 or
                result['file']['identity']['gid'] != 0):
            common.conflict()
        origin.require_origin(self.worker, self._invoke('worker_origin'))
        current = self._snapshot('read', self.compute, name)
        if (current['kind'] != 'present' or current['parents'] != result['parents'] or
                current['file'] != result['file']):
            common.conflict()
        return current

    @staticmethod
    def _configuration():
        conf = nova.conf.CONF
        return dict(host=conf.host, ip=conf.my_block_storage_ip,
                    multipath=conf.libvirt.volume_use_multipath)

    def collect(self):
        """Finite Linux/x86_64 composition; no generic protocol getter calls.

        Fixed retained version dispatch is implemented. Target image, loader,
        environment and native-thread acceptance remain runtime qualification;
        fake process tests do not establish them. This result grants neither
        Cinder discovery nor parent completion by itself.
        """
        try:
            self._check()
            if self.used:
                common.conflict()
            self._begin('collect')
            configuration = self._configuration()
            values._token(configuration['host'], 255)
            ipaddress.ip_address(configuration['ip'])
            if (configuration['host'] != self.call.guard.host or
                    type(configuration['multipath']) is not bool):
                common.conflict()
            initiator = self._invoke('initiator', self.worker)
            common.exact(initiator, ('version', 'purpose', 'origin', 'kind', 'value'))
            if (type(initiator['version']) is not int or initiator['version'] != 1 or
                    initiator['purpose'] != 'initiator' or initiator['kind'] not in ('read', 'absent') or
                    initiator['kind'] == 'absent' and initiator['value'] is not None):
                common.conflict()
            origin.require_origin(self.worker, initiator['origin'])
            if initiator['value'] is not None:
                values._token(initiator['value'])
            wwpns = self._invoke('fc', self.compute, 'wwpns')
            wwnns = self._invoke('fc', self.compute, 'wwnns')
            for names in (wwpns, wwnns):
                if (type(names) is not list or len(names) > 256 or
                        any(type(name) is not str or len(name) != 16 or
                            any(c not in '0123456789abcdefABCDEF' for c in name) for name in names)):
                    common.conflict()
            overlay = self._invoke('overlay', self.worker)
            common.exact(overlay, ('version', 'kind', 'origin'))
            if type(overlay['version']) is not int or overlay['version'] != 1 or overlay['kind'] != 'overlay':
                common.conflict()
            origin.require_origin(self.worker, overlay['origin'])
            system = self.system_uuid()
            present = self.nvme_present()
            nqn = self.identity('nvme_nqn') if present else None
            hostid = self.identity('nvme_hostid') if present else None
            multipath = self._invoke('flag', 'native_multipath')
            if type(multipath) is not bool:
                common.conflict()
            lightos = self.identity('lightos_nqn')
            candidates = self._invoke('resolve', self.compute)
            found = self._invoke('head', self.compute['namespaces']['net'], candidates)
            if type(found) is not str or found not in ('', 'found'):
                common.conflict()
            ipv6 = self._invoke('flag', 'ipv6')
            if type(ipv6) is not bool:
                common.conflict()
            ips = self._invoke('interfaces', self.compute, ipv6)
            result = values.properties(dict(initiator=initiator['value'], wwpns=wwpns, wwnns=wwnns,
                root_uuid=None, system_uuid=system, nvme_present=present, nvme_nqn=nqn,
                hostid=hostid, native_multipath=multipath, lightos_nqn=lightos,
                found_dsc=found, host_ips=ips), **configuration)
            origin.require_origin(self.worker, self._invoke('worker_origin'))
            origin.require_origin(self.compute, self._invoke('compute_origin'))
            # Last equality checks occur after every yielding origin/native/DB
            # observation. Known drift refuses; this is not an atomic fence.
            # Never refill a missing/changed cache during final validation.
            from os_brick.initiator.connectors import nvmeof
            from oslo_utils import netutils
            if (nvmeof.NVMeOFConnector.native_multipath_supported is not multipath or
                    netutils._IS_IPV6_ENABLED is not ipv6 or self._configuration() != configuration):
                common.conflict()
            self._collection_configuration = configuration
            self._collection_caches = (multipath, ipv6)
            self._collected = copy.deepcopy(result)
            return result
        except BaseException:
            self._fail()

    def consume(self):
        """No supplied connector/proof. Bind export to this completed owner."""
        try:
            self._check()
            if (self._consumed or not hasattr(self, '_collected') or
                    getattr(self.call, '_discovery_collector', None) is not self):
                common.conflict()
            self._consumed = True  # Before any yielding check or export.
            origin.require_origin(self.worker, self._invoke('worker_origin'))
            origin.require_origin(self.compute, self._invoke('compute_origin'))
            from os_brick.initiator.connectors import nvmeof
            from oslo_utils import netutils
            multipath, ipv6 = self._collection_caches
            if (nvmeof.NVMeOFConnector.native_multipath_supported is not multipath or
                    netutils._IS_IPV6_ENABLED is not ipv6 or
                    self._configuration() != self._collection_configuration):
                common.conflict()
            return copy.deepcopy(self._collected)
        except BaseException:
            self._fail()

    def require_consumed(self):
        self._check()
        if (not self._consumed or getattr(self.call, '_discovery_collector', None) is not self or
                getattr(self.call, '_collector_result', None) != getattr(self, '_collected', None)):
            common.conflict()
