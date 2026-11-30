# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Fixed PVS requests. Local boot policy never describes current guest XML."""
from nova.compute import device_mutation_contract as common

SHARES = frozenset(('share_allow', 'share_deny'))
KINDS = SHARES | {'boot_order_replace'}
MAPPING_FIELDS = ('uuid', 'instance_uuid', 'share_id', 'status', 'tag',
                  'export_location', 'share_proto')


def mapping(value):
    common.exact(value, MAPPING_FIELDS)
    for key in ('uuid', 'instance_uuid', 'share_id'):
        common.uuid(value[key])
    for key in ('tag', 'export_location'):
        if not isinstance(value[key], str) or not value[key]:
            common.conflict()
    if value['share_proto'] not in (
        'NFS',
        'CEPHFS') or value['status'] not in (
        'attaching',
        'detaching',
        'active',
        'inactive',
            'error'):
        common.conflict()


def mapping_value(obj):
    return {key: getattr(obj, key) for key in MAPPING_FIELDS}


def order(value):
    if not isinstance(value, list):
        common.conflict()
    seen = set()
    for device in value:
        common.exact(device, ('device_type', 'device_id'))
        if device['device_type'] not in ('disk', 'cdrom', 'network'):
            common.conflict()
        common.identity(device['device_id'])
        identity = (device['device_type'], device['device_id'])
        if identity in seen:
            common.conflict()
        seen.add(identity)


def request(kind, value):
    if kind in SHARES:
        common.exact(value, ('version', 'mapping'))
        mapping(value['mapping'])
        if type(value['version']) is not int or value['version'] != 1:
            common.conflict()
        if kind == 'share_allow' and value['mapping']['status'] != 'attaching':
            common.conflict()
        return
    common.exact(value, ('version', 'order'))
    if type(value['version']) is not int or value['version'] not in (1, 2):
        common.conflict()
    order(value['order'])


def validate_intent(record, name, args):
    if record['kind'] in SHARES and name == 'share_mapping_prepare':
        if args != record['request']['mapping']:
            common.conflict()
        return
    if record['kind'] in SHARES:
        common.exact(
            args,
            ('mapping',
             'access_type',
             'access_to',
             'rule_before',
             'references',
             'qualification'))
        if args['mapping'] != common.output(record, 'share_mapping_prepare'):
            common.conflict()
        if args['access_type'] not in ('ip', 'cephx'):
            common.conflict()
        common.identity(args['access_to'])
        common.exact(args['references'], ('mappings', 'unsettled'))
        if (not isinstance(args['references']['mappings'], list) or
                not isinstance(args['references']['unsettled'], list)):
            common.conflict()
        seen = set()
        for ref in args['references']['mappings']:
            mapping(ref)
            if (
                ref['uuid'] in seen or
                ref['uuid'] == args['mapping']['uuid'] or
                ref['share_id'] != args['mapping']['share_id'] or
                ref['status'] not in ('active', 'inactive')
            ):
                common.conflict()
            seen.add(ref['uuid'])
        if args['references']['unsettled']:
            common.conflict()
        if args['qualification'] is not None:
            value = args['qualification']
            common.exact(value, ('contract', 'cell_uuid', 'host', 'node',
                'compute_id', 'compute_uuid', 'access_to'))
            common.uuid(value['cell_uuid'])
            common.uuid(value['compute_uuid'])
            if (value['contract'] != 'exclusive_host_nfs_v1' or
                    value['access_to'] != args['access_to'] or
                    value['host'] != record['admitted_host'] or
                    type(value['compute_id']) is not int or
                    args['mapping']['share_proto'] != 'NFS'):
                common.conflict()
        if args['rule_before'] is not None:
            validate_rule(args, args['rule_before'])
        return
    keys = ('before', 'binding', 'devices', 'pending_power_cycle')
    if record['request']['version'] == 2:
        keys += ('boot_context',)
        common.exact(args.get('boot_context'), ('version', 'topology'))
        if type(args['boot_context']['version']) is not int or (
                args['boot_context']['version'] != 1):
            common.conflict()
    common.exact(args, keys)
    if type(args['pending_power_cycle']) is not bool:
        common.conflict()
    if not isinstance(args['before'], list) or not isinstance(
            args['binding'], list) or not isinstance(args['devices'], list):
        common.conflict()
    devices = []
    seen = set()
    for index, device in enumerate(args['devices']):
        common.exact(device, ('uuid', 'device_type',
                     'device_id', 'boot_index'))
        common.uuid(device['uuid'])
        if device['uuid'] in seen or device['boot_index'] != index:
            common.conflict()
        seen.add(device['uuid'])
        devices.append({k: device[k] for k in ('device_type', 'device_id')})
    if devices != record['request']['order']:
        common.conflict()
    common.canonical(args)


def validate_result(record, name, result):
    if record['kind'] in SHARES and name == 'share_mapping_prepare':
        expected = dict(record['request']['mapping'])
        if record['kind'] == 'share_deny':
            expected['status'] = 'detaching'
        if result != expected:
            common.conflict()
        return
    args = record['phases'][name]['intent']['arguments']
    if record['kind'] in SHARES:
        common.exact(result, ('rule', 'outcome'))
        if record['kind'] == 'share_deny':
            if result['rule'] != args['rule_before']:
                common.conflict()
            if args['references']['mappings']:
                if (result['outcome'] != 'rule_retained_in_use' or
                        result['rule'] is None or
                        result['rule']['state'] != 'active'):
                    common.conflict()
            elif (args['qualification'] is None or result['outcome'] != (
                    'rule_already_absent' if result['rule'] is None else
                    'rule_revoked')):
                common.conflict()
            return
        validate_rule(args, result['rule'])
        expected = (
            'rule_created' if args['rule_before'] is None else 'rule_reused'
        )
        if (record['kind'] != 'share_allow' or result['outcome'] != expected or
                result['rule']['state'] != 'active' or
                (args['rule_before'] is not None and result['rule']['id'] !=
                 args['rule_before']['id'])):
            common.conflict()
        return
    if result != dict(devices=args['devices'],
                      pending_power_cycle=args['pending_power_cycle']):
        common.conflict()


def boot_binding(instance, bdms, vifs, requested):
    """Exact selected attached identities from authoritative cell rows."""
    available = {}
    if instance.image_ref and not any(not b.no_device and b.boot_index == 0
                                      for b in bdms):
        available[('disk', 'root')] = dict(image_ref=instance.image_ref)
    for bdm in bdms:
        if bdm.no_device or bdm.device_type not in (
                None, 'disk', 'lun', 'cdrom'):
            continue
        kind = 'cdrom' if bdm.device_type == 'cdrom' else 'disk'
        available[(kind, bdm.uuid)] = {k: getattr(bdm, k) for k in (
            'uuid', 'volume_id', 'attachment_id', 'device_name', 'device_type',
            'source_type', 'destination_type', 'image_id', 'snapshot_id')}
    for vif in vifs:
        available[('network', vif.uuid)] = {k: getattr(vif, k) for k in (
            'uuid', 'address', 'network_id')}
    result = []
    for device in requested:
        key = (device['device_type'], device['device_id'])
        if key not in available:
            common.conflict()
        result.append(dict(device=device, identity=available[key]))
    return result


def validate_rule(args, rule):
    common.exact(rule, ('id', 'share_id', 'access_type', 'access_to',
                        'access_level', 'state'))
    common.uuid(rule['id'])
    if (
        rule['share_id'] != args['mapping']['share_id'] or
        rule['access_type'] != args['access_type'] or
        rule['access_to'] != args['access_to'] or
        rule['access_level'] != 'rw' or
        not isinstance(rule['state'], str)
    ):
        common.conflict()
