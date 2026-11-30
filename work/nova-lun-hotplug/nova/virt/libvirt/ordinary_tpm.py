# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Ordinary vTPM secret leaves; persistent TPM state is never reset."""
from nova import crypto
from nova import exception
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_tpm as contract
from nova.keymgr import conf_key_mgr
from nova.virt.libvirt import host
from nova.virt.libvirt import ordinary_secret


def identity(secret, intent, call):
    if (secret is None or call(secret.UUIDString) != intent['secret_uuid'] or
            call(secret.usageID) != intent['usage_id'] or
            call(secret.usageType) != host.libvirt.VIR_SECRET_USAGE_TYPE_VTPM or
            contract.xml_value(call(secret.XMLDesc, 0)) != contract.xml_value(intent['secret_xml'])):
        common.conflict()


def lookup(connection, intent, call=lambda function, *args: function(*args)):
    secret = call(ordinary_secret.lookup, connection.secretLookupByUUIDString, intent['secret_uuid'])
    usage = call(ordinary_secret.lookup, connection.secretLookupByUsage,
        host.libvirt.VIR_SECRET_USAGE_TYPE_VTPM, intent['usage_id'])
    if secret is None and usage is None:
        return None
    identity(secret, intent, call)
    identity(usage, intent, call)
    return secret


class Preparation:
    def __init__(self, start):
        self.start = start
        self.value = None
        self.intent = contract.declared(start.session.record, start.prepared.frontend,
            start.before, host.CONF.libvirt.swtpm_enabled)
        if self.intent is not None:
            self.intent['mode'] = ('absent' if lookup(start.connection, self.intent) is None else 'retained')

    def fetch(self):
        if self.intent is None:
            return
        try:
            backend = crypto._get_key_manager()
            identifier = self.intent['secret_uuid']
            key = backend.get(self.start.session.context, identifier)
            if (key.id != identifier and not (
                    key.id is None and type(backend) is conf_key_mgr.ConfKeyManager and
                    identifier == backend.key_id == '00000000-0000-0000-0000-000000000000')):
                common.conflict()
            value = key.get_encoded()
            if not isinstance(value, bytes) or not value:
                common.conflict()
            self.value = value
        except Exception:
            raise exception.DeviceMutationConflict() from None

    def current(self, scope=None):
        if self.intent is None:
            return None
        if host.CONF.libvirt.swtpm_enabled is not True:
            common.conflict()
        call = scope.native_call if scope is not None else lambda function, *args: function(*args)
        secret = lookup(self.start.connection, self.intent, call)
        phases = self.start.session.record['phases']
        released = phases.get('ordinary_tpm_release', {}).get('state') == 'CONFIRMED'
        defined = phases.get('ordinary_tpm_define', {}).get('state') == 'CONFIRMED'
        expected = not released and (self.intent['mode'] == 'retained' or defined)
        if (secret is not None) != expected:
            common.conflict()
        return secret

    def execute(self, scope):
        self.start.check(scope)
        if scope.intent != self.intent:
            common.conflict()
        phase = scope.grant['phase']
        secret = self.current(scope)
        if phase == 'ordinary_tpm_define':
            if self.intent['mode'] != 'absent' or secret is not None:
                common.conflict()
            secret = scope.native_call(self.start.connection.secretDefineXML, self.intent['secret_xml'])
            identity(secret, self.intent, scope.native_call)
            lookup(self.start.connection, self.intent, scope.native_call)
            return dict(secret_uuid=self.intent['secret_uuid'], usage_id=self.intent['usage_id'],
                        xml=self.intent['secret_xml'], outcome='defined')
        if phase == 'ordinary_tpm_value':
            if self.intent['mode'] == 'absent':
                contract.result(self.start.session.record, 'ordinary_tpm_define', self.intent,
                    common.output(self.start.session.record, 'ordinary_tpm_define'))
            if self.value is None or secret is None:
                common.conflict()
            scope.native_call(ordinary_secret.set_value, secret, self.value)
            self.value = None
            return dict(secret_uuid=self.intent['secret_uuid'], outcome='initialized')
        if phase != 'ordinary_tpm_release':
            common.conflict()
        self.ready()
        expected = common.output(self.start.session.record, 'ordinary_observe')['run']
        if scope.native_call(self.start.run_identity) != expected or expected['raw'] != 1:
            common.conflict()
        acknowledged = scope.native_call(secret.undefine)
        if (type(acknowledged) is not int or acknowledged != 0 or
                lookup(self.start.connection, self.intent, scope.native_call) is not None or
                scope.native_call(self.start.run_identity) != expected):
            common.conflict()
        return dict(secret_uuid=self.intent['secret_uuid'], outcome='undefined', run=expected)

    def ready(self):
        if self.intent is not None:
            contract.result(self.start.session.record, 'ordinary_tpm_value', self.intent,
                common.output(self.start.session.record, 'ordinary_tpm_value'))
