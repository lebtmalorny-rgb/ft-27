# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Finite startup guest plan grammar. No effects and no power authority."""
import copy
import os
import re

from oslo_serialization import jsonutils

from nova.compute import device_mutation_contract as common
from nova.compute import lifecycle_cache

VERSION = 3
SERVICE_VERSION = 82


def local_inventory(inputs, topology):
    """Derive roles from protected rows and original source witnesses."""
    from nova import block_device
    inst = inputs['instance']
    flavor = jsonutils.loads(inputs['flavor'])['cur']['nova_object.data']
    extra = flavor.get('extra_specs', {})
    if extra.get('resources:VGPU') or extra.get('hw:pmem'):
        common.conflict()
    rows = [b for b in inputs['bdms'] if not b['no_device']]
    local = [b for b in rows if b['destination_type'] == 'local']
    if any(b['encrypted'] for b in local):
        common.conflict()
    images = [b for b in local if b['source_type'] == 'image']
    swaps = [b for b in local if block_device.new_format_is_swap(b)]
    ephs = [b for b in local if block_device.new_format_is_ephemeral(b)]
    if len(images) > 1 or len(swaps) > 1 or len(local) != (
            len(images) + len(swaps) + len(ephs)):
        common.conflict()
    devices = {d['identity'][5:]: d for d in topology['preserved_devices']
               if d['identity'].startswith('disk:')}
    volumes = {b['device_name'].removeprefix('/dev/') for b in rows
               if b['destination_type'] == 'volume' and b['device_name']}
    result = {}
    used = set(volumes)

    def claim(name, row=None, target=None):
        if row is not None:
            if not row['device_name']:
                common.conflict()
            target = row['device_name'].removeprefix('/dev/')
        if target:
            target = target.removeprefix('/dev/')
        captured = [dev for dev, d in devices.items()
                    if d.get('local_disk_slot') == name]
        if len(captured) > 1 or (captured and target and captured != [target]):
            common.conflict()
        if target is None and captured:
            target = captured[0]
        if target is None:
            # Only an unambiguous remaining device can supplement a historical
            # implicit role. Multiple ephemeral indices never use this path.
            candidates = [dev for dev in devices if dev not in used]
            if len(candidates) != 1:
                common.conflict()
            target = candidates[0]
        desc = devices.get(target)
        if desc is None or target in used or name in result:
            common.conflict()
        observed = desc.get('local_disk_slot')
        if observed is not None and observed != name:
            common.conflict()
        shape = desc['shape']
        if row is not None and (
                (row['disk_bus'] and row['disk_bus'] !=
                 shape['target']['bus']) or
                (row['device_type'] and
                 row['device_type'] != shape['device'])):
            common.conflict()
        result[name] = dict(bdm_uuid=row['uuid'] if row else None,
                           dev=target, bus=shape['target']['bus'],
                           type=shape['device'])
        used.add(target)

    boot_volumes = [b for b in rows if b['destination_type'] == 'volume' and
                    b['boot_index'] == 0]
    if images:
        if (images[0]['boot_index'] != 0 or boot_volumes or
                images[0]['image_id'] != inst['image_ref'] or
                (inst['root_device_name'] and images[0]['device_name'] !=
                 inst['root_device_name'])):
            common.conflict()
        claim('disk', images[0])
    elif not boot_volumes:
        claim('disk', target=inst['root_device_name'])
    indices = {}
    for row in ephs:
        target = (row['device_name'] or '').removeprefix('/dev/')
        slot = devices.get(target, {}).get('local_disk_slot')
        if slot is None and len(ephs) == 1:
            slot = 'disk.eph0'
        if not isinstance(slot, str) or not re.fullmatch(r'disk\.eph[0-9]+',
                                                                       slot):
            common.conflict()
        index = int(slot[8:])
        if index in indices or slot != 'disk.eph%s' % index:
            common.conflict()
        indices[index] = row
    if sorted(indices) != list(range(len(ephs))):
        common.conflict()
    for index, row in sorted(indices.items()):
        claim('disk.eph%s' % index, row)
    if not ephs and inst['ephemeral_gb'] > 0:
        claim('disk.local', target=inst['default_ephemeral_device'])
    flavor = jsonutils.loads(inputs['flavor'])['cur']['nova_object.data']
    if swaps and (swaps[0]['volume_size'] or 0) > 0:
        claim('disk.swap', swaps[0])
    elif flavor.get('swap', 0) > 0:
        claim('disk.swap', target=inst['default_swap_device'])
    if (inst['config_drive'] or
            inputs['system_metadata'].get('image_img_config_drive') ==
            'mandatory'):
        claim('disk.config')
    # A source witness does not silently authorize an extra, unowned resource.
    if any(d.get('local_disk_slot') is not None and dev not in used
           for dev, d in devices.items()):
        common.conflict()
    return result


def normalize_local_bdi(inputs, topology, bdi):
    """Check real driver BDM identity; canonicalize only captured eph order."""
    from nova import block_device
    inventory = local_inventory(inputs, topology)
    local = [b for b in inputs['bdms'] if b['destination_type'] == 'local' and
             not b['no_device']]
    groups = (
        ('image', [b for b in local if b['source_type'] == 'image']),
        ('ephemerals', [b for b in local
                       if block_device.new_format_is_ephemeral(b)]),
        ('swap', [b for b in local if block_device.new_format_is_swap(b)]))
    for key, rows in groups:
        supplied = ([bdi['swap']] if bdi.get('swap') else []) if key == (
            'swap') else list(bdi.get(key) or [])
        if len(supplied) != len(rows):
            common.conflict()
        by_uuid = {}
        for item in supplied:
            try:
                uuid = item['uuid']
            except (KeyError, AttributeError):
                common.conflict()
            if uuid in by_uuid:
                common.conflict()
            matches = [b for b in rows if b['uuid'] == uuid]
            if len(matches) != 1:
                common.conflict()
            row = matches[0]
            fields = ('device_name', 'disk_bus')
            if key != 'swap':
                fields += ('device_type', 'guest_format')
            if any(item.get(k) != row[k] for k in fields):
                common.conflict()
            if item.get('swap_size' if key == 'swap' else 'size') != (
                    row['volume_size'] or 0) or item.get('encrypted'):
                common.conflict()
            if key == 'image' and (item['image_id'] != row['image_id'] or
                                   item.get('boot_index') != 0):
                common.conflict()
            by_uuid[uuid] = item
        if key == 'ephemerals':
            bdi[key] = [by_uuid[inventory['disk.eph%s' % i]['bdm_uuid']]
                        for i in range(len(rows))]
    root = bdi.get('root_device_name')
    if root and root != inputs['instance']['root_device_name']:
        common.conflict()
    return inventory


def validate(plan, record):
    local = record['kind'] in ('lifecycle_start', 'lifecycle_reboot_hard')
    extras = ('boot_transition', 'clone_outputs') if local else ()
    common.exact(plan, ('version', 'token_id', 'owner', 'topology_revision',
        'inputs_sha256', 'boot_mode', 'frontend', 'disks', 'serials',
            'volumes',
        'config', 'firmware', 'cache') + extras)
    from nova.compute import device_mutation
    inputs = record['action_receipts'].get('guest_inputs')
    if local:
        from nova.compute import local_power_contract
        topology = local_power_contract.start_guest_topology(record, plan)
        bindings = record['action_receipts']['local_power']['bindings']
    else:
        topology = record['request']['topology']
        bindings = record['request']['bindings']
    if (plan['version'] != VERSION or type(plan['version']) is not int or
            inputs is None or topology is None or
            plan['token_id'] != record['id'] or
            plan['owner'] != device_mutation.owner(record) or
            type(plan['topology_revision']) is not int or
            plan['topology_revision'] != topology['revision'] or
            plan['inputs_sha256'] != common.digest(inputs) or
            record['owner_role'] != 'compute' or
            not local and (plan['boot_mode'] != 'current' or
                record['request']['action'] not in ('startup', 'resume') or
                inputs['source']['vm_state'] != 'active' or
                inputs['source']['power_state'] != 1 or
                inputs['source']['task_state'] is not None)):
        common.conflict()
    from nova.virt.libvirt import lun_boot
    from nova.virt.libvirt import lun_topology
    # Validate the actual complete frontend against the saved topology, not
    # an assertion that a caller-supplied digest represents a valid guest.
    if not isinstance(plan['frontend'], str):
        common.conflict()
    lun_topology.restore_xml(plan['frontend'], topology)
    from lxml import etree
    root = etree.fromstring(plan['frontend'].encode())
    lun_boot.check(root, topology)
    if root.findtext('uuid') != record['instance_uuid']:
        common.conflict()
    if (not isinstance(plan['disks'], list) or
            not isinstance(plan['serials'], list) or
            plan['volumes'] != [b['uuid']
                                for b in bindings]):
        common.conflict()
    lifecycle_cache.validate(plan['cache'], record,
        {disk['name']: disk['resource']['xml'] for disk in plan['disks']})
    common.exact(plan['config'], ('virt_type', 'images_type', 'instances_path',
        'preallocate_images', 'ephemeral_encryption', 'hw_disk_discard',
        'disk_cachemode', 'disk_cachemodes', 'images_rbd_pool',
        'images_rbd_ceph_conf', 'rbd_user', 'rbd_secret_uuid',
            'serial_enabled',
        'serial_host', 'serial_range', 'serial_incarnation'))
    cfg = plan['config']
    if (plan['cache']['captured'] != cfg['disk_cachemode'] or
            plan['cache']['policy'] != cfg['disk_cachemodes'] or
            plan['cache']['probe'] is not None and
            plan['cache']['probe']['root'] != cfg['instances_path']):
        common.conflict()
    if cfg['virt_type'] != 'kvm' or cfg['ephemeral_encryption']:
        common.conflict()
    if not isinstance(cfg['instances_path'], str) or not os.path.isabs(
            cfg['instances_path']):
        common.conflict()
    from nova.virt.libvirt import lun_firmware
    firmware_topology = (record['action_receipts']['local_power_source'][
        'view']
                         if local else topology)
    lun_firmware.validate(plan['firmware'], firmware_topology,
        record['instance_uuid'], plan['owner'], record['id'],
        'local_power' if local else 'same_host_reuse')
    if local and plan['firmware']['profile'] != 'bios_no_files_v1':
        domain = plan['firmware']['domain']
        if (domain['stage'] != 'original' or domain['source_sha256'] !=
                common.digest(record['action_receipts'][
                    'local_power_source'])):
            common.conflict()
    lun_firmware.validate_xml(root, plan['firmware'])
    inventory = local_inventory(inputs, topology)
    names = set()
    devices = root.find('devices')
    for disk in plan['disks']:
        common.exact(disk, ('slot', 'name', 'backend', 'mapping', 'unit',
                            'frontend', 'resource', 'bdm_uuid'))
        name = disk['name']
        if (not isinstance(name, str) or not re.fullmatch(
                r'disk(?:\.local|\.swap|\.config|\.eph[0-9]+)?', name) or
                disk['slot'] != name or name in names or
                disk['backend'] not in ('flat', 'qcow2', 'rbd')):
            common.conflict()
        names.add(name)
        mapping = disk['mapping']
        if (not isinstance(mapping, dict) or
                not {'dev', 'bus', 'type'}.issubset(mapping) or
                mapping['type'] not in ('disk', 'cdrom') or
                mapping['bus'] not in ('virtio', 'scsi', 'sata', 'ide',
                    'usb')):
            common.conflict()
        matches = [node for node in devices.findall('disk')
                   if node.find('target') is not None and
                   node.find('target').get('dev') == mapping['dev']]
        if (len(matches) != 1 or
                matches[0].find('target').get('bus') != mapping['bus'] or
                matches[0].get('device') != mapping['type']):
            common.conflict()
        expected = inventory.get(name)
        if (expected is None or disk['bdm_uuid'] != expected['bdm_uuid'] or
                any(mapping[k] != expected[k]
                    for k in ('dev', 'bus', 'type'))):
            common.conflict()
        common.exact(disk['resource'], ('xml',))
        if not isinstance(disk['resource']['xml'], str):
            common.conflict()
        resource = etree.fromstring(disk['resource']['xml'].encode())
        target = resource.find('target')
        source = resource.find('source')
        if (resource.tag != 'disk' or source is None or target is None or
                resource.get('device') != mapping['type'] or
                target.get('dev') != mapping['dev'] or
                target.get('bus') != mapping['bus']):
            common.conflict()
        if disk['backend'] in ('flat', 'qcow2'):
            path = os.path.join(cfg['instances_path'],
                record['instance_uuid'], name)
            if source.attrib != {'file': path}:
                common.conflict()
        elif (source.get('protocol') != 'rbd' or
              source.get('name') != '%s/%s_%s' % (
                  cfg['images_rbd_pool'], record['instance_uuid'], name)):
            common.conflict()
        if disk['frontend'] != etree.tostring(matches[0], encoding='unicode'):
            common.conflict()
    if names != set(inventory):
        common.conflict()
    all_disks = [n for n in devices.findall('disk')]
    targets = [n.find('target').get('dev') for n in all_disks
               if n.find('target') is not None]
    volume_targets = [b['device_name'].removeprefix('/dev/')
                      for b in bindings]
    planned_targets = [d['mapping']['dev'] for d in plan['disks']]
    if (len(targets) != len(all_disks) or
            len(targets) != len(set(targets)) or
            sorted(targets) != sorted(volume_targets + planned_targets)):
        common.conflict()
    actual_serials = [n for n in devices if n.tag in ('serial', 'console') and
                      n.get('type') == 'tcp']
    if len(actual_serials) != len(plan['serials']):
        common.conflict()
    actual_nics = [n.find('mac').get('address').lower()
                   for n in devices.findall('interface')]
    if sorted(actual_nics) != sorted(n['address'].lower(
        ) for n in inputs['nics']):
        common.conflict()
    for index, serial in enumerate(plan['serials']):
        common.exact(serial, ('slot', 'frontend', 'host', 'range',
                              'incarnation'))
        if serial['slot'] != str(index):
            common.conflict()
        common.identity(serial['host'])
        common.uuid(serial['incarnation'])
        bounds = serial['range']
        if (not isinstance(bounds, list) or len(bounds) != 2 or
                any(type(v) is not int for v in bounds) or
                not 0 < bounds[0] < bounds[1] <= 65536):
            common.conflict()
        if (serial['host'] != cfg['serial_host'] or
                serial['range'] != cfg['serial_range'] or
                serial['incarnation'] != cfg['serial_incarnation'] or
                not cfg['serial_enabled']):
            common.conflict()
        node = etree.fromstring(serial['frontend'].encode())
        if node.tag not in ('serial', 'console') or node.get('type') != 'tcp':
            common.conflict()
        if node.find('target') is None:
            common.conflict()
        actual = [n for n in devices if n.tag in ('serial', 'console') and
                  n.get('type') == 'tcp']
        if len(actual) != len(plan['serials']) or etree.tostring(
                actual[index], encoding='unicode') != serial['frontend']:
            common.conflict()
    return plan


def phases(plan):
    return (list(lifecycle_cache.phases(plan['cache'])) +
            ['guest_disk:' + d['slot'] for d in plan['disks']] +
            ['guest_serial:' + s['slot'] for s in plan['serials']] +
            ['connect:' + volume for volume in plan['volumes']])


def slot(plan, phase, record=None):
    family, name = phase.split(':', 1)
    entries = plan['disks'] if family == 'guest_disk' else plan['serials']
    found = [entry for entry in entries if entry['slot'] == name]
    if len(found) != 1:
        common.conflict()
    value = copy.deepcopy(found[0])
    if family == 'guest_disk' and record is not None:
        for target, key in ((value, 'frontend'), (value['resource'], 'xml')):
            target[key] = lifecycle_cache.realize(target[key], plan['cache'],
                                                  record)
    return value


def intent(plan, phase, record=None):
    if phase in lifecycle_cache.PHASES:
        return plan['cache']['probe']
    return dict(version=VERSION, plan_sha256=common.digest(plan),
                slot=slot(plan, phase, record))


def result(plan, phase, output, record=None):
    if phase in lifecycle_cache.PHASES:
        lifecycle_cache.result(record, phase, plan['cache']['probe'], output)
        return
    expected = slot(plan, phase, record)
    if phase.startswith('guest_disk:'):
        if output != dict(slot=expected['slot'], backend=expected['backend'],
                          resource=expected['resource'],
                          frontend=expected['frontend']):
            common.conflict()
    else:
        common.exact(output, ('slot', 'host', 'port', 'incarnation',
            'frontend'))
        if (any(output[k] != expected[k] for k in (
                'slot', 'host', 'incarnation', 'frontend')) or
                type(output['port']) is not int or
                not expected['range'][0] <= output['port'] <
                expected['range'][1]):
            common.conflict()


def complete(plan, record):
    if any(record['phases'].get(p, {}).get('state') != 'CONFIRMED'
           for p in phases(plan)):
        common.conflict()
