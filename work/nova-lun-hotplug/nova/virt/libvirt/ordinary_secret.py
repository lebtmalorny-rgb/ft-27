# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Separate native secret effects; no adopt, overwrite, cleanup or retry."""
import binascii

from nova.compute import device_mutation_contract as common
from nova.compute import volume_secret_contract as contract
from nova import exception
from nova.keymgr import conf_key_mgr
from nova.virt.libvirt import host


def lookup(function, *args):
    try:
        secret = function(*args)
    except host.libvirt.libvirtError as error:
        if error.get_error_code() == host.libvirt.VIR_ERR_NO_SECRET:
            return None
        raise
    # Only the documented NO_SECRET error is absence authority.
    if secret is None:
        common.conflict()
    return secret


def absent(connection, intent, call=lambda function, *args: function(*args)):
    for function, args in (
        (connection.secretLookupByUsage,
         (host.libvirt.VIR_SECRET_USAGE_TYPE_VOLUME, intent['usage_id'])),
        (connection.secretLookupByUUIDString, (intent['secret_uuid'],))):
        if call(lookup, function, *args) is not None:
            common.conflict()


def identity(secret, intent, call):
    if (secret is None or call(secret.UUIDString) != intent['secret_uuid'] or
            call(secret.usageID) != intent['usage_id'] or
            call(secret.usageType) != host.libvirt.VIR_SECRET_USAGE_TYPE_VOLUME or
            contract.canonical_xml(call(secret.XMLDesc, 0)) !=
            contract.canonical_xml(intent['secret_xml'])):
        common.conflict()


def fetch(context, intent):
    from nova.virt.libvirt import driver
    # This runs in owner context, outside SQL and every native worker.
    try:
        identifier = intent['encryption']['encryption_key_id']
        backend = driver.key_manager.API(driver.CONF)
        key = backend.get(context, identifier)
        if (key.id != identifier and not (
                key.id is None and type(backend) is conf_key_mgr.ConfKeyManager and
                identifier == backend.key_id == '00000000-0000-0000-0000-000000000000')):
            common.conflict()
        value = key.get_encoded()
        if not isinstance(value, bytes) or not value:
            common.conflict()
        return binascii.hexlify(value).decode('ascii')
    except Exception:
        # Do not propagate a key-manager exception containing key material.
        raise exception.DeviceMutationConflict() from None


def set_value(secret, value):
    try:
        result = secret.setValue(value)
    except Exception:
        # The enclosing invocation becomes UNKNOWN, without a secret-bearing
        # exception reaching manager logging. No cleanup or second send.
        raise exception.DeviceMutationConflict() from None
    if type(result) is not int or result != 0:
        common.conflict()


def define(connection, scope):
    intent, call = scope.intent, scope.native_call
    absent(connection, intent, call)
    secret = call(connection.secretDefineXML, intent['secret_xml'])
    identity(secret, intent, call)
    return dict(secret_uuid=intent['secret_uuid'], usage_id=intent['usage_id'],
                xml=intent['secret_xml'], outcome='defined')


def value(connection, scope, passphrase):
    intent, call = scope.intent, scope.native_call
    secret = call(lookup, connection.secretLookupByUUIDString,
                  intent['secret_uuid'])
    identity(secret, intent, call)
    by_usage = call(lookup, connection.secretLookupByUsage,
                   host.libvirt.VIR_SECRET_USAGE_TYPE_VOLUME, intent['usage_id'])
    identity(by_usage, intent, call)
    call(set_value, secret, passphrase)
    return dict(secret_uuid=intent['secret_uuid'], outcome='native_initialized')
