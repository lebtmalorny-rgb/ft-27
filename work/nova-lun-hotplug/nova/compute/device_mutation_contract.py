# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Fixed internal device flows without DB, native calls or user plans."""

import copy
import hashlib
import re

from oslo_serialization import jsonutils
from oslo_utils import uuidutils

from nova import exception

# Actual module execution retained for the finite firmware observer.
import sys as _firmware_sys
_FIRMWARE_CODE = _firmware_sys._getframe().f_code

TERMINAL = frozenset(('succeeded', 'cancelled', 'failed'))
ACTION_LIMIT = 32
# role, local, predecessors
FLOWS = {
    'lun_adopt': {},
    'network_vif_deleted': {
        'compute_network_vif_deleted': ('compute', False, ())},
    'volume_extended': {'compute_volume_extended': ('compute', False, ())},
    'share_allow': {
        'share_mapping_prepare': ('api', True, ()),
        'compute_share_allow': ('compute', False, ('share_mapping_prepare',))},
    'share_deny': {
        'share_mapping_prepare': ('api', True, ()),
        'compute_share_deny': ('compute', False, ('share_mapping_prepare',))},
    'boot_order_replace': {'boot_order_replace': ('api', True, ())},
    'interface_attach': {
        'compute_interface_attach': ('compute', False, ()),
    },
    'interface_detach': {
        'compute_interface_detach': ('compute', False, ()),
    },
    'fixed_ip_add': {'compute_fixed_ip_add': ('compute', False, ())},
    'fixed_ip_remove': {'compute_fixed_ip_remove': ('compute', False, ())},
    'volume_snapshot_create': {
        'compute_snapshot_create': ('compute', False, ())},
    'volume_snapshot_delete': {
        'compute_snapshot_delete': ('compute', False, ())},
    'volume_swap': {
        'attributes': ('api', True, ()),
        'prepare_swap': ('api', False, ('attributes',)),
        'compute_volume_swap': ('compute', False, ('prepare_swap',)),
    },
    'volume_attributes': {'attributes': ('api', True, ())},
    'volume_attach_legacy_offloaded': {
        'offloaded_legacy_attach': ('api', False, ()),
    },
    'volume_attach_legacy': {
        'compute_volume_attach_legacy': ('compute', False, ()),
    },
    'volume_attach_offloaded': {
        'reserve_bdm': ('api', True, ()),
        'attachment_create': ('api', False, ('reserve_bdm',)),
        'bind_attachment': ('api', True, ('attachment_create',)),
        'offloaded_attach': ('api', False, ('bind_attachment',)),
    },
    'volume_detach_offloaded': {
        'offloaded_detach': ('api', False, ()),
    },
    'volume_detach': {
        'begin_detaching': ('api', False, ()),
        'compute_volume_detach': ('compute', False, ('begin_detaching',)),
    },
    'volume_attach': {
        'reserve_bdm': ('compute', True, ()),
        'attachment_create': ('api', False, ('reserve_bdm',)),
        'bind_attachment': ('api', True, ('attachment_create',)),
        'compute_volume_attach': ('compute', False, ('bind_attachment',)),
    },
    'lifecycle_stop': {'power_off': ('compute', False, ())},
    'lifecycle_start': {},
    'lifecycle_reboot_soft': {},
    'lifecycle_reboot_hard': {},
}
PROTECTED_INSTANCE_FIELDS = frozenset((
    'task_state', 'vm_state', 'host', 'node', 'compute_id', 'deleted',
    'project_id',
    'memory_mb', 'vcpus', 'root_gb', 'ephemeral_gb', 'instance_type_id',
    'image_ref', 'kernel_id', 'ramdisk_id', 'root_device_name',
    'default_ephemeral_device', 'default_swap_device', 'config_drive',
    'architecture', 'vm_mode', 'os_type', 'auto_disk_config',
))


def conflict():
    raise exception.DeviceMutationConflict()


def canonical(value):
    try:
        return jsonutils.dumps(value, sort_keys=True, separators=(',', ':'),
                               allow_nan=False, default=None)
    except (TypeError, ValueError):
        raise exception.DeviceMutationUnsupported()


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def exact(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        conflict()


def uuid(value):
    if not isinstance(value, str) or not uuidutils.is_uuid_like(value):
        conflict()


def identity(value):
    if not isinstance(value, str) or not value or len(value) > 255:
        conflict()


def request(kind, value):
    from nova.compute import local_power_contract
    if kind in local_power_contract.KINDS and (
            kind != 'lifecycle_stop' or
            isinstance(value, dict) and value.get('version') == 2):
        return local_power_contract.request(kind, value)
    if kind == 'lun_adopt':
        exact(value, ('version', 'inventory_digest', 'expected_revision'))
        if (type(value['version']) is not int or value['version'] != 1 or
                not isinstance(value['inventory_digest'], str) or
                not re.fullmatch('sha256:[0-9a-f]{64}',
                                 value['inventory_digest']) or
                (value['expected_revision'] is not None and
                 (type(value['expected_revision']) is not int or
                  value['expected_revision'] < 0))):
            conflict()
        return

    if kind == 'volume_extended':
        from nova.compute import pvs_events
        return pvs_events.validate_request(kind, value)
    from nova.compute import pvs_contract
    if kind in pvs_contract.KINDS:
        return pvs_contract.request(kind, value)
    from nova.compute import network_contract
    if kind in network_contract.KINDS:
        return network_contract.request(kind, value)
    if kind in ('volume_snapshot_create', 'volume_snapshot_delete'):
        from nova.compute import storage_snapshot_contract
        return storage_snapshot_contract.request(kind, value)
    if kind in ('volume_attributes', 'volume_swap'):
        from nova.compute import storage_update_contract
        return storage_update_contract.request(kind, value)
    if kind in ('volume_detach', 'volume_attach_legacy',
        'volume_attach_offloaded',
                'volume_detach_offloaded', 'volume_attach_legacy_offloaded'):
        from nova.compute import storage_contract
        return storage_contract.request(kind, value)
    if kind not in FLOWS or not isinstance(value, dict):
        raise exception.DeviceMutationUnsupported()
    if (type(value.get('version')) is not int or
            value['version'] not in ((1, 2) if kind == 'volume_attach'
                                     else (1,))):
        conflict()
    if kind == 'volume_attach':
        keys = ('version', 'volume_id', 'device_type', 'device',
                'delete_on_termination', 'tag')
        if value['version'] == 2:
            keys += ('disk_bus', 'multiattach', 'boot_index', 'guest_format')
        exact(value, keys)
        if value['version'] == 2:
            if (type(value['multiattach']) is not bool or
                    value['boot_index'] is not None or
                    value['guest_format'] is not None):
                conflict()
            if value['disk_bus'] not in (
                    None, 'ide', 'usb', 'virtio', 'scsi', 'sata'):
                conflict()
        uuid(value['volume_id'])
        if value['device_type'] not in (
                ('disk', 'cdrom', None) if value['version'] == 2 else
                ('disk', 'cdrom')):
            conflict()
        if type(value['delete_on_termination']) is not bool:
            conflict()
        if value['device'] is not None:
            identity(value['device'])
        if value['tag'] is not None:
            identity(value['tag'])
    else:
        exact(value, ('version', 'clean_shutdown'))
        if type(value['clean_shutdown']) is not bool:
            conflict()
    canonical(value)


def reason(value):
    if value is not None and (not isinstance(value, str) or not
            re.fullmatch(r'[A-Za-z0-9_.]{1,64}', value)):
        conflict()


def phase(kind, name):
    if not isinstance(name, str) or name not in FLOWS[kind]:
        conflict()
    return FLOWS[kind][name]


def output(record, name):
    result = record['phase_results'].get(name)
    state = record['phases'].get(name)
    if (not result or not state or state['state'] != 'CONFIRMED' or
            result['seal_hash'] != state['hash'] or
            result['output_hash'] != digest(result['output'])):
        conflict()
    return result['output']


def validate_intent(record, name, arguments):
    from nova.compute import local_power_contract
    if local_power_contract.selected(record['kind'], record['flow_version']):
        conflict()  # Local power uses only its purpose-specific writer.
    if record['kind'] == 'volume_extended':
        from nova.compute import pvs_resize
        return pvs_resize.validate_intent(record, name, arguments)
    from nova.compute import pvs_contract
    if record['kind'] in pvs_contract.KINDS:
        return pvs_contract.validate_intent(record, name, arguments)
    from nova.compute import network_contract
    if record['kind'] in network_contract.KINDS:
        return network_contract.validate_intent(record, name, arguments)
    if record['kind'] in ('volume_snapshot_create', 'volume_snapshot_delete'):
        from nova.compute import storage_snapshot_contract
        return storage_snapshot_contract.validate_intent(
            record, name, arguments)
    if record['kind'] in ('volume_attributes', 'volume_swap'):
        from nova.compute import storage_update_contract
        return storage_update_contract.validate_intent(record, name, arguments)
    if record['kind'] in ('volume_detach', 'volume_attach_legacy',
        'volume_attach_offloaded',
                          'volume_detach_offloaded',
                              'volume_attach_legacy_offloaded'):
        from nova.compute import storage_contract
        return storage_contract.validate_intent(record, name, arguments)
    """Bind only these concrete resource inputs; no ORM values dictionary."""
    phase(record['kind'], name)
    if name == 'reserve_bdm':
        exact(arguments, ('bdm_uuid', 'device_name'))
        uuid(arguments['bdm_uuid'])
        if not isinstance(arguments['device_name'], str) or not re.fullmatch(
                r'/dev/[a-z][a-z0-9]{0,31}', arguments['device_name']):
            conflict()
        if (record['flow_version'] == 1 and record['request']['device']
                not in (None, arguments['device_name'])):
            conflict()
    elif name == 'attachment_create':
        exact(arguments, ('volume_id', 'bdm_uuid'))
        if arguments != dict(volume_id=record['request']['volume_id'],
                             bdm_uuid=output(record, 'reserve_bdm')[
                                 'bdm_uuid']):
            conflict()
    elif name in ('bind_attachment', 'compute_volume_attach'):
        keys = ('volume_id', 'bdm_uuid', 'attachment_id')
        if name == 'compute_volume_attach' and record['flow_version'] == 2:
            exact(arguments, keys + ('bdm_before', 'baseline') +
                  (('ordinary_incoming',) if 'ordinary_incoming' in arguments else ()))
            if 'ordinary_incoming' in arguments:
                from nova.compute import ordinary_scoped_attach
                ordinary_scoped_attach.marker(arguments['ordinary_incoming'])
            exact(arguments['bdm_before'], ('connection_info', 'volume_size'))
            validate_connected(**arguments['bdm_before'], allow_empty=True)
            baseline = arguments['baseline']
            exact(baseline, ('version', 'instance_uuid', 'topology_revision',
                             'topology_hash', 'scopes', 'snapshot'))
            if 'ordinary' in baseline.get('snapshot', {}):
                from nova.compute import storage_contract
                storage_contract._baseline(record, baseline)
            if (baseline['version'] != 1 or
                    baseline['instance_uuid'] != record['instance_uuid'] or
                    baseline['scopes'] not in (['config'],
                                               ['live', 'config'])):
                conflict()
        else:
            exact(arguments, keys)
        if {k: arguments[k] for k in keys} != output(
                record, 'attachment_create'):
            conflict()
    elif name == 'power_off':
        exact(arguments, ('clean_shutdown',))
        if canonical(arguments) != canonical(
                {'clean_shutdown': record['request']['clean_shutdown']}):
            conflict()
    canonical(arguments)


def validate_result(record, name, result):
    if record['kind'] == 'volume_extended':
        from nova.compute import pvs_resize
        return pvs_resize.validate_result(record, name, result)
    from nova.compute import pvs_contract
    if record['kind'] in pvs_contract.KINDS:
        return pvs_contract.validate_result(record, name, result)
    from nova.compute import network_contract
    if record['kind'] in network_contract.KINDS:
        return network_contract.validate_result(record, name, result)
    if record['kind'] in ('volume_snapshot_create', 'volume_snapshot_delete'):
        from nova.compute import storage_snapshot_contract
        return storage_snapshot_contract.validate_result(record, name, result)
    if record['kind'] in ('volume_attributes', 'volume_swap'):
        from nova.compute import storage_update_contract
        return storage_update_contract.validate_result(record, name, result)
    if record['kind'] in ('volume_detach', 'volume_attach_legacy',
        'volume_attach_offloaded',
                          'volume_detach_offloaded',
                              'volume_attach_legacy_offloaded'):
        from nova.compute import storage_contract
        return storage_contract.validate_result(record, name, result)
    args = record['phases'][name]['intent']['arguments']
    if name == 'attachment_create':
        exact(result, ('volume_id', 'bdm_uuid', 'attachment_id'))
        uuid(result['attachment_id'])
        if any(result[k] != args[k] for k in ('volume_id', 'bdm_uuid')):
            conflict()
    elif name == 'compute_volume_attach':
        if record['flow_version'] == 2:
            validate_attach_result(record, result)
        else:
            exact(result, ('volume_id', 'bdm_uuid', 'attachment_id',
                           'attached'))
            if (result != dict(args, attached=True) or
                    result['attached'] is not True):
                conflict()
    elif name == 'power_off':
        if canonical(result) != canonical(
                {'vm_state': 'stopped', 'powered_off': True}):
            conflict()
    else:
        conflict()
    canonical(result)


def handoff(record, role, step):
    from nova.compute import local_power_contract
    if local_power_contract.selected(record['kind'], record['flow_version']):
        if (record['owner_role'], role, step, record['phases']) != (
                'api', 'compute', record['kind'], {}):
            conflict()
        return
    from nova.compute import pvs_contract
    if record['kind'] in pvs_contract.SHARES:
        if (record['owner_role'] != 'api' or role != 'compute' or
                step != record['kind'] or
                set(record['phases']) != {'share_mapping_prepare'}):
            conflict()
        output(record, 'share_mapping_prepare')
        return
    from nova.compute import network_contract
    if record['kind'] in network_contract.KINDS:
        return network_contract.handoff(record, role, step)
    if record['kind'] in ('volume_snapshot_create', 'volume_snapshot_delete'):
        if (record['owner_role'] != 'api' or role != 'compute' or
                step != record['kind'].removeprefix('volume_') or
                record['phases']):
            conflict()
        return
    if record['kind'] == 'volume_swap':
        if (record['owner_role'] != 'api' or role != 'compute' or
                step != 'swap' or 'compute_volume_swap' in record['phases']):
            conflict()
        output(record, 'prepare_swap')
        return
    if record['kind'] == 'volume_attributes':
        conflict()
    if record['kind'] == 'volume_attach_legacy':
        if (record['owner_role'] != 'api' or role != 'compute' or
                step != 'attach_legacy' or record['phases']):
            conflict()
        return
    if record['kind'] == 'volume_detach':
        from nova.compute import storage_contract
        return storage_contract.handoff(record, role, step)
    if record['kind'] == 'lifecycle_stop':
        if (record['owner_role'], role, step, record['phases']) != (
                'api', 'compute', 'stop', {}):
            conflict()
        return
    options = {
        'reserve_bdm': ('api', 'compute', None, 'reserve_bdm'),
        'reserve_attachment': ('compute', 'api', 'reserve_bdm',
                               'attachment_create'),
        'attach': ('api', 'compute', 'bind_attachment',
                   'compute_volume_attach'),
    }
    if step not in options:
        conflict()
    source, destination, predecessor, pending = options[step]
    if (record['owner_role'] != source or role != destination or
            pending in record['phases']):
        conflict()
    if predecessor:
        output(record, predecessor)
    elif record['phases']:
        conflict()


def validate_connected(connection_info, volume_size, allow_empty=False):
    if not (allow_empty and connection_info is None):
        if not isinstance(connection_info, dict) or not connection_info:
            conflict()
    if (volume_size is not None and
            (type(volume_size) is not int or volume_size < 0)):
        conflict()
    canonical(connection_info)


def disk_readonly(device_type, connection_info):
    """Effective ordinary mode, bound to the actual connection checkpoint."""
    validate_connected(connection_info, None)
    data = connection_info.get('data', {})
    if not isinstance(data, dict):
        conflict()
    if data.get('access_mode') and data['access_mode'] not in ('ro', 'rw'):
        conflict()
    return device_type == 'cdrom' or data.get('access_mode') == 'ro'


def connected_output(bdm_uuid, volume_id, attachment_id, connection_info,
                     volume_size):
    validate_connected(connection_info, volume_size)
    return dict(bdm_uuid=bdm_uuid, volume_id=volume_id,
                attachment_id=attachment_id,
                connection_info_hash=digest(connection_info),
                volume_size=volume_size)


def attach_phase(record):
    return ('compute_volume_attach_legacy'
            if record[
                'kind'] == 'volume_attach_legacy' else 'compute_volume_attach')


def verified_attach(record, phase):
    return ((record['kind'], record['flow_version'], phase) in (
        ('volume_attach', 2, 'compute_volume_attach'),
        ('volume_attach_legacy', 1, 'compute_volume_attach_legacy')))


def attach_attributes(record):
    return (record['request']['binding'] if record[
        'kind'] == 'volume_attach_legacy'
            else record['request'])


def attach_device_name(record):
    return (record['request']['binding']['device_name']
            if record['kind'] == 'volume_attach_legacy' else
            output(record, 'reserve_bdm')['device_name'])


def local_chain(record, grant):
    """Validate the named helper writes without changing the dispatch grant."""
    from nova.compute import network_contract
    if record['kind'] in network_contract.KINDS:
        return network_contract.local_chain(record, grant)
    state = record['phases'][grant['phase']]
    receipts = state.get('local_receipts', {})
    revision = record['revision'] - (state['state'] == 'CONFIRMED')
    if not receipts:
        if revision != grant['revision']:
            conflict()
        return None
    if record['kind'] in ('volume_snapshot_create', 'volume_snapshot_delete'):
        from nova.compute import storage_snapshot_contract
        return storage_snapshot_contract.local_chain(record, grant)
    if record['kind'] == 'volume_detach':
        from nova.compute import storage_contract
        return storage_contract.local_chain(record, grant)
    if record['kind'] == 'volume_swap':
        from nova.compute import storage_update_contract
        return storage_update_contract.local_chain(record, grant)
    if not verified_attach(record, grant['phase']):
        conflict()
    from nova.compute import ordinary_scoped_attach
    incoming = ordinary_scoped_attach.marked(record)
    allowed = ((ordinary_scoped_attach.CHECKPOINT,) if incoming else ()) + (
        'device_metadata_updated', 'bdm_connected')
    if incoming and ordinary_scoped_attach.CHECKPOINT not in receipts:
        conflict()
    if set(receipts) - set(allowed):
        conflict()
    cursor = grant['revision']
    for name in allowed:
        if name not in receipts:
            continue
        receipt = receipts[name]
        exact(receipt, ('checkpoint', 'token_id', 'phase', 'seal_hash',
            'grant',
                       'owner_generation', 'input_hash', 'output_hash',
                       'output', 'before_revision', 'committed_revision',
                       'hash'))
        body = {k: v for k, v in receipt.items() if k != 'hash'}
        expected = dict(checkpoint=name, token_id=record['id'],
            phase=grant['phase'], seal_hash=state['hash'], grant=grant,
            owner_generation=grant['owner_generation'],
            before_revision=cursor, committed_revision=cursor + 1)
        if (canonical({k: receipt[k] for k in expected}) !=
                canonical(expected) or receipt['hash'] != digest(body) or
                receipt['input_hash'] != digest(receipt['output']) or
                receipt['output_hash'] != digest(receipt['output'])):
            conflict()
        output_keys = ('bdm_uuid', 'volume_id', 'attachment_id')
        if name == ordinary_scoped_attach.CHECKPOINT:
            ordinary_scoped_attach.validate_selected(record, receipt['output'])
            cursor += 1
            continue
        if name == 'bdm_connected':
            output_keys += ('connection_info_hash', 'volume_size')
        else:
            if target_metadata(state['intent']['arguments']):
                output_keys += ('metadata_mode', 'target_before_hash',
                                'target_after_hash')
                if receipt['output'].get('metadata_mode') != 'disk_target_v1':
                    conflict()
            else:
                output_keys += ('metadata_before_hash', 'metadata_after_hash')
        exact(receipt['output'], output_keys)
        args = state['intent']['arguments']
        if any(receipt['output'][k] != args[k]
               for k in ('bdm_uuid', 'volume_id', 'attachment_id')):
            conflict()
        cursor += 1
    if cursor != revision:
        conflict()
    return receipt


def metadata_value(value):
    """OVO change tracking is transient, not part of a device preimage."""
    if isinstance(value, dict):
        return {k: metadata_value(v) for k, v in value.items()
                if k != 'nova_object.changes'}
    if isinstance(value, list):
        return [metadata_value(v) for v in value]
    return value


def metadata_devices(value):
    if value is None:
        return []
    exact(value, ('nova_object.name', 'nova_object.namespace',
                  'nova_object.version', 'nova_object.data'))
    if (value['nova_object.name'] != 'InstanceDeviceMetadata' or
            value['nova_object.namespace'] != 'nova' or
            value['nova_object.version'] != '1.0'):
        conflict()
    exact(value['nova_object.data'], ('devices',))
    devices = value['nova_object.data']['devices']
    if not isinstance(devices, list):
        conflict()
    return devices


def target_metadata(arguments):
    """New unmanaged proofs explicitly authorize only a selected disk delta."""
    return arguments.get('baseline', {}).get('snapshot', {}).get(
        'ordinary', {}).get('proof_mode') == 'target_v1'


def metadata_target(value, volume_id):
    entries = [d for d in metadata_devices(value)
               if d.get('nova_object.name') == 'DiskMetadata' and
               d.get('nova_object.data', {}).get('serial') == volume_id]
    if len(entries) > 1:
        conflict()
    return entries


def merge_target_metadata(actual, before, after, volume_id):
    """CAS the selected disk; preserve every unrelated entry as observed."""
    previous = metadata_target(before, volume_id)
    replacement = metadata_target(after, volume_id)
    if metadata_target(actual, volume_id) != previous:
        conflict()
    # Keep the existing OVO envelope. None and an empty metadata object are
    # equivalent only for the selected disk, never for historical full hashes.
    merged = copy.deepcopy(actual if actual is not None else after)
    if merged is not None:
        merged['nova_object.data']['devices'] = [
            copy.deepcopy(d) for d in metadata_devices(actual)
            if d not in previous] + copy.deepcopy(replacement)
    return merged


def target_metadata_output(before, after, volume_id):
    return dict(metadata_mode='disk_target_v1',
                target_before_hash=digest(metadata_target(before, volume_id)),
                target_after_hash=digest(metadata_target(after, volume_id)))


def check_metadata_output(value, output, volume_id):
    if output.get('metadata_mode') == 'disk_target_v1':
        actual = digest(metadata_target(value, volume_id))
        expected = output['target_after_hash']
    else:
        actual = digest(value)
        expected = output['metadata_after_hash']
    if actual != expected:
        conflict()


def metadata_attach(before, after, volume_id, tag):
    """Only this BDM's generated tagged-disk entry may be added."""
    old = metadata_devices(before)
    new = metadata_devices(after)
    target = [d for d in new if d.get('nova_object.name') == 'DiskMetadata' and
              d.get('nova_object.data', {}).get('serial') == volume_id]
    if tag:
        if len(target) != 1:
            conflict()
        exact(target[0], ('nova_object.name', 'nova_object.namespace',
                           'nova_object.version', 'nova_object.data'))
        if (target[0]['nova_object.namespace'] != 'nova' or
                target[0]['nova_object.version'] != '1.0'):
            conflict()
        data = target[0]['nova_object.data']
        if (set(data) - {'serial', 'tags', 'bus'} or
                data.get('tags') != [tag]):
            conflict()
        new = [d for d in new if d is not target[0]]
    elif target:
        conflict()
    if sorted(map(canonical, old)) != sorted(map(canonical, new)):
        conflict()


def metadata_disk_binding(value, volume_id, tag, delta):
    if not tag:
        return
    devices = metadata_devices(value)
    matching = [d for d in devices if d.get(
        'nova_object.name') == 'DiskMetadata' and
                d.get('nova_object.data', {}).get('serial') == volume_id]
    if len(matching) != 1 or matching[0]['nova_object.data'].get(
        'tags') != [tag]:
        conflict()
    data = matching[0]['nova_object.data']
    address = delta['address']
    bus = delta['shape']['target']['bus']
    expected = None
    if address['type'] == 'pci':
        expected = ('PCIDeviceBus', {'address': '%04x:%02x:%02x.%x' % tuple(
            int(address[k]) for k in ('domain', 'bus', 'slot', 'function'))})
    elif bus in ('scsi', 'ide', 'usb'):
        # The installed Libvirt address formatter reports no address for
        # non-PCI buses. Retain that existing metadata shape exactly.
        expected = ({'scsi': 'SCSIDeviceBus', 'ide': 'IDEDeviceBus',
                     'usb': 'USBDeviceBus'}[bus], {})
    if expected is None:
        if 'bus' in data:
            conflict()
        return
    actual = data.get('bus')
    exact(actual, ('nova_object.name', 'nova_object.namespace',
                   'nova_object.version', 'nova_object.data'))
    if (actual['nova_object.name'] != expected[0] or
            actual['nova_object.namespace'] != 'nova' or
            actual['nova_object.version'] != '1.0' or
            actual['nova_object.data'] != expected[1]):
        conflict()


def validate_attach_result(record, result):
    state = record['phases'][attach_phase(record)]
    selected = state.get('local_receipts', {}).get('connector_selected', {}).get('output', {})
    nfs = 'ordinary_incoming' in state['intent']['arguments'] and selected.get('protocol') == 'nfs'
    exact(result, ('volume_id', 'bdm_uuid', 'attachment_id', 'attached',
                   'verification') + (('ordinary_nfs_mount',) if nfs else ()))
    args = state['intent']['arguments']
    if (result['attached'] is not True or any(result[k] != args[k]
            for k in ('volume_id', 'bdm_uuid', 'attachment_id'))):
        conflict()
    receipt = local_chain(record, state['grant'])
    if receipt is None:
        conflict()
    verification = result['verification']
    exact(verification, ('kind', 'baseline_hash', 'result_hash', 'delta',
                         'binding', 'scopes', 'source_hash', 'readonly'))
    baseline = args['baseline']
    binding = dict(receipt['output'])
    binding.pop('volume_size')
    attributes = attach_attributes(record)
    binding.update(device_name=attach_device_name(record),
                   device_type=attributes['device_type'],
                   disk_bus=attributes['disk_bus'])
    expected_kind = ('disk_attach_legacy' if record[
        'kind'] == 'volume_attach_legacy'
                     else 'disk_attach')
    if (verification['kind'] != expected_kind or
            verification['binding'] != binding or
            verification['scopes'] != baseline['scopes'] or
            verification['baseline_hash'] != digest(baseline) or
            type(verification['readonly']) is not bool or
            (binding['device_type'] == 'cdrom' and not
             verification['readonly']) or
            not isinstance(verification['source_hash'], str) or not
            re.fullmatch('[0-9a-f]{64}', verification['source_hash'])):
        conflict()
    delta = verification['delta']
    exact(delta, ('identity', 'address', 'model', 'alias', 'shape'))
    identity = 'disk:' + binding['device_name'][5:]
    if (delta['identity'] != identity or
            identity in baseline['snapshot']['devices'] or
            delta['shape'].get('device') !=
            (binding['device_type'] or 'disk') or
            delta['shape'].get('target', {}).get('dev') !=
            binding['device_name'][5:] or
            (binding['disk_bus'] is not None and
             delta['shape'].get('target', {}).get('bus') !=
             binding['disk_bus'])):
        conflict()
    after = copy.deepcopy(baseline['snapshot'])
    after['devices'][identity] = delta
    if verification['result_hash'] != digest(after):
        conflict()
    if nfs:
        from nova.compute import ordinary_nfs_attach
        ordinary_nfs_attach.output(record, result)
