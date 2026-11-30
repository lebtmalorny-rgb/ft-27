# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Invocation-owned Manila requests and exact access-rule completion."""
from importlib import metadata
import inspect
import time

from openstack import proxy as sdk_proxy
from openstack import resource
from openstack import exceptions as sdk_exc
from openstack.shared_file_system.v2 import _proxy
from openstack.shared_file_system.v2 import share_access_rule

from nova.compute import device_mutation_contract as common
import nova.conf
from nova import exception
from nova import objects
from nova.share import manila


def qualify():
    if (metadata.version('openstacksdk') != '4.4.1' or
            metadata.version('keystoneauth1') != '5.10.0' or
            tuple(inspect.signature(sdk_proxy.Proxy.request).parameters) != (
                'self', 'url', 'method', 'error_message', 'raise_exc',
                'connect_retries', 'global_request_id', 'args', 'kwargs')):
        raise exception.DeviceMutationUnsupported()


class _AccessRule(share_access_rule.ShareAccessRule):
    # SDK4.4.1 declares this Manila string as bool. Preserve the actual Nova
    # payload without changing the installed class used by other clients.
    lock_reason = resource.Body('lock_reason', type=str)


class _Proxy(_proxy.Proxy):
    def create_access_rule(self, share_id, **attrs):
        return self._create(_AccessRule,
            base_path='/shares/%s/action' % share_id, **attrs)

    def request(self, url, method, *args, **kwargs):
        kwargs['skip_cache'] = True
        if method.upper() in ('GET', 'HEAD', 'OPTIONS'):
            return super().request(url, method, *args, **kwargs)
        if self._scope is None:
            common.conflict()
        kwargs.update(connect_retries=0, status_code_retries=0,
                      allow_reauth=False, redirect=False, log=False)
        with self._scope.worker():
            response = super().request(url, method, *args, **kwargs)
            if not 200 <= response.status_code < 300:
                self._scope.mark_incomplete()
                common.conflict()
            return response


def owned_proxy(context, scope=None):
    qualify()
    original = manila._manilaclient(context, admin=True)
    if type(original) is not _proxy.Proxy:
        raise exception.DeviceMutationUnsupported()
    owned = object.__new__(_Proxy)
    owned.__dict__.update(original.__dict__)
    owned._scope = scope
    return owned


def rule_value(rule, mapping):
    common.uuid(rule.id)
    if (rule.share_id != mapping.share_id or
            rule.access_type != mapping.access_type or
            rule.access_to != mapping.access_to or rule.access_level != 'rw'):
        common.conflict()
    return dict(id=rule.id, share_id=rule.share_id,
                access_type=rule.access_type, access_to=rule.access_to,
                access_level=rule.access_level, state=rule.state)


def find_rule(proxy, mapping):
    matches = [r for r in proxy.access_rules(mapping.share_id)
               if r.access_type == mapping.access_type and
               r.access_to == mapping.access_to]
    if len(matches) > 1:
        common.conflict()
    return rule_value(matches[0], mapping) if matches else None


def allow(context, mapping, scope):
    proxy = owned_proxy(context, scope)
    args = scope.snapshot['phases'][scope._phase]['intent']['arguments']
    before = find_rule(proxy, mapping)
    if before != args['rule_before']:
        common.conflict()
    created = before is None
    if created:
        rule = proxy.create_access_rule(mapping.share_id,
            access_type=mapping.access_type, access_to=mapping.access_to,
            access_level='rw', lock_visibility=True, lock_deletion=True,
            lock_reason='Lock by nova')
        before = rule_value(rule, mapping)
    rule_id = before['id']
    for attempt in range(
            max(1, nova.conf.CONF.manila.share_apply_policy_timeout)):
        current = rule_value(proxy.get_access_rule(rule_id), mapping)
        if current['id'] != rule_id:
            common.conflict()
        if current['state'] == 'active':
            return dict(rule=current, outcome='rule_created' if created else
                        'rule_reused')
        if current['state'] not in ('queued_to_apply', 'applying'):
            common.conflict()
        time.sleep(1)
    scope.mark_incomplete()
    common.conflict()


def qualify_final_deny(context, instance, compute_host, mapping):
    """Bind a finite operator declaration; this is not settlement evidence."""
    conf = nova.conf.CONF
    if (conf.manila.share_access_nfs_scope != 'exclusive-host' or
            mapping.share_proto != 'NFS' or mapping.access_type != 'ip' or
            mapping.access_to != conf.my_shared_fs_storage_ip or
            instance.host != compute_host or compute_host != conf.host):
        return None
    common.identity(mapping.access_to)
    im = objects.InstanceMapping.get_by_instance_uuid(context, instance.uuid)
    hm = objects.HostMapping.get_by_host(context, compute_host)
    node = objects.ComputeNode.get_by_id(context, instance.compute_id)
    if (im.cell_mapping.uuid != hm.cell_mapping.uuid or
            (context.cell_uuid is not None and
             context.cell_uuid != im.cell_mapping.uuid) or
            node.host != compute_host or
            node.hypervisor_hostname != instance.node):
        common.conflict()
    return dict(
        contract='exclusive_host_nfs_v1',
        cell_uuid=im.cell_mapping.uuid,
        host=compute_host,
        node=instance.node,
        compute_id=node.id,
        compute_uuid=node.uuid,
        access_to=mapping.access_to)


def deny(context, instance, mapping, scope, compute_host):
    proxy = owned_proxy(context, scope)
    args = scope.snapshot['phases'][scope._phase]['intent']['arguments']
    before = find_rule(proxy, mapping)
    if before != args['rule_before']:
        common.conflict()
    refs = objects.InstanceDeviceMutation.pvs_share_references(
        context, mapping.share_id, scope.snapshot['id'], mapping.uuid)
    if refs != args['references'] or refs['unsettled']:
        common.conflict()
    if refs['mappings']:
        if before is None or before['state'] != 'active':
            common.conflict()
        return dict(rule=before, outcome='rule_retained_in_use')
    qualification = qualify_final_deny(
        context, instance, compute_host, mapping)
    if qualification is None or qualification != args['qualification']:
        common.conflict()
    if before is None:
        return dict(rule=None, outcome='rule_already_absent')
    rule_id = before['id']
    response = proxy.delete_access_rule(rule_id, mapping.share_id,
        ignore_missing=False, unrestrict=True)
    if response.status_code != 202:
        common.conflict()
    for attempt in range(
            max(1, nova.conf.CONF.manila.share_apply_policy_timeout)):
        try:
            current = rule_value(proxy.get_access_rule(rule_id), mapping)
        except sdk_exc.NotFoundException:
            return dict(rule=before, outcome='rule_revoked')
        if current['id'] != rule_id or current['state'] == 'error':
            common.conflict()
        time.sleep(1)
    scope.mark_incomplete()
    common.conflict()
