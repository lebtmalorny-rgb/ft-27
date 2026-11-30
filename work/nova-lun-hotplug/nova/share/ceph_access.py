# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Private read-only Manila credentials; only rule identity may be persisted."""
from types import SimpleNamespace

from openstack.shared_file_system.v2 import _proxy

from nova.compute import device_mutation_contract as common
from nova import exception
from nova.share import manila
from nova.share import mutation


class _CredentialProxy(_proxy.Proxy):
    def request(self, url, method, *args, **kwargs):
        if method != 'GET':
            common.conflict()
        kwargs.update(skip_cache=True, log=False, redirect=False,
                      connect_retries=0, status_code_retries=0, allow_reauth=False)
        return super().request(url, method, *args, **kwargs)


def proxy(context):
    mutation.qualify()
    original = manila._manilaclient(context, admin=True)
    if type(original) is not _proxy.Proxy:
        raise exception.DeviceMutationUnsupported()
    private = object.__new__(_CredentialProxy)
    private.__dict__.update(original.__dict__)
    return private


def validate(value, share_id):
    common.exact(value, ('id', 'share_id', 'access_type', 'access_to',
                         'access_level', 'state'))
    common.uuid(value['id'])
    common.uuid(share_id)
    if value != dict(id=value['id'], share_id=share_id, access_type='cephx',
                     access_to='nova', access_level='rw', state='active'):
        common.conflict()


def read(context, mapping, expected=None):
    """Return public rule and ephemeral key from the same exact-ID response.

    Call only outside SQL and native workers. Same active rule key rotation is
    allowed; no fingerprint, remote write or mutation of mapping/OVO fields.
    """
    try:
        if mapping.share_proto != 'CEPHFS':
            common.conflict()
        public_mapping = SimpleNamespace(share_id=mapping.share_id,
                                        access_type='cephx', access_to='nova')
        if expected is not None:
            validate(expected, mapping.share_id)
        client = proxy(context)
        selected = None
        for count, item in enumerate(client.access_rules(mapping.share_id)):
            if count >= 4096:
                common.conflict()
            if item.access_type != 'cephx' or item.access_to != 'nova':
                continue
            if selected is not None:
                common.conflict()
            selected = mutation.rule_value(item, public_mapping)
            validate(selected, mapping.share_id)
        if selected is None or (expected is not None and selected != expected):
            common.conflict()
        current = client.get_access_rule(selected['id'])
        public = mutation.rule_value(current, public_mapping)
        validate(public, mapping.share_id)
        if public != selected:
            common.conflict()
        key = current.access_key
        if not isinstance(key, str) or not key or len(key) > 256:
            common.conflict()
        return public, key
    except Exception:
        # SDK/Keystone errors may contain private response bodies. Never log or
        # forward them, even when metadata validation failed after receipt.
        raise exception.DeviceMutationConflict() from None
