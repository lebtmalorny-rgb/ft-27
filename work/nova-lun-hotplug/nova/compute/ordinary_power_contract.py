# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Finite topology-free explicit start/HARD inputs and results."""
import copy
import posixpath
import re

from lxml import etree
from oslo_serialization import jsonutils

from nova.compute import device_mutation_contract as common
from nova.compute import lifecycle_cache
from nova.compute import local_power_contract
from nova.compute import ordinary_xml
from nova.compute import ordinary_metadata
from nova.compute import ordinary_cpu
from nova.compute import ordinary_pmem
from nova.compute import ordinary_tpm
from nova.compute import ordinary_nfs_graph
from nova import exception
from nova.virt.libvirt import share_mount

PROFILE = 'ordinary-kvm-x86_64-v1'


def selected(record):
    return (record['kind'] in ('lifecycle_start', 'lifecycle_reboot_hard') and
            record['action_receipts']['local_power']['topology'] is None)


def xml_digest(xml):
    return ordinary_xml.semantic_digest(xml)


def disk_digest(xml, frontend=False):
    root = etree.fromstring(xml.encode(), etree.XMLParser(remove_blank_text=True))
    alias = root.find('alias')
    if frontend and alias is not None and alias.get('name', '').startswith('ua-'):
        # Alias is a whole-guest source-bound field, not a backend projection.
        root.remove(alias)
    address = root.find('address')
    if address is not None:
        root.remove(address)
    return xml_digest(etree.tostring(root, encoding='unicode'))


def disk_in_frontend(xml, root):
    # A source-preserved alias may fill an unspecified local disk alias. An
    # alias explicitly produced by the volume frontend remains exact.
    unspecified = ordinary_xml.parse(xml).find('alias') is None
    expected = disk_digest(xml)
    return any(expected == disk_digest(etree.tostring(disk, encoding='unicode'),
                                      frontend=unspecified)
               for disk in root.findall('./devices/disk'))


def preserve_addresses(xml, original):
    """Carry actual original ordinary addresses; never publish a topology."""
    root = etree.fromstring(xml.encode(), etree.XMLParser(remove_blank_text=True))
    before = etree.fromstring(original.encode(),
                             etree.XMLParser(remove_blank_text=True))

    def identity(node, ordinal):
        if node.tag == 'disk':
            return ('disk', node.find('target').get('dev'))
        if node.tag == 'controller':
            return ('controller', node.get('type'), node.get('index'))
        if node.tag == 'interface':
            return ('interface', node.find('mac').get('address').lower())
        return (node.tag, ordinal)

    current = {}
    counts = {}
    for node in root.find('devices'):
        ordinal = counts.get(node.tag, 0)
        counts[node.tag] = ordinal + 1
        current[identity(node, ordinal)] = node
    counts = {}
    for node in before.find('devices'):
        ordinal = counts.get(node.tag, 0)
        counts[node.tag] = ordinal + 1
        address = node.find('address')
        alias = node.find('alias')
        explicit_alias = alias is not None and alias.get('name', '').startswith('ua-')
        if address is None and not explicit_alias:
            continue
        key = identity(node, ordinal)
        replacement = current.get(key)
        if replacement is None:
            if node.tag != 'controller':
                common.conflict()
            replacement = copy.deepcopy(node)
            if alias is not None and not explicit_alias:
                replacement.remove(replacement.find('alias'))
            root.find('devices').append(replacement)
            continue
        if address is not None:
            old = replacement.find('address')
            if old is not None:
                replacement.remove(old)
            replacement.append(copy.deepcopy(address))
        if explicit_alias:
            old = replacement.find('alias')
            if old is not None:
                if etree.tostring(old) != etree.tostring(alias):
                    common.conflict()
            else:
                replacement.append(copy.deepcopy(alias))
    return etree.tostring(root, encoding='unicode')


def source(value, instance_uuid):
    if value is None:
        return
    common.exact(value, ('uuid', 'live_id', 'raw', 'active', 'persistent',
                         'config_sha256', 'config_xml', 'live_sha256', 'live_xml'))
    if (value['uuid'] != instance_uuid or value['persistent'] is not True or
            type(value['raw']) is not int or
            type(value['active']) is not bool or
            value['raw'] not in (1, 3, 4, 5) or
            value['active'] != (value['raw'] in (1, 3, 4)) or
            (value['active'] and (type(value['live_id']) is not int or
                                 value['live_id'] < 0)) or
            (not value['active'] and value['live_id'] is not None)):
        common.conflict()
    common.identity(value['config_sha256'])
    ordinary_xml.identity(value['config_xml'], instance_uuid)
    ordinary_xml.identity(value['live_xml'], instance_uuid, value['live_id'])
    ordinary_xml.storage_ids(value['live_xml'], value['config_xml'])
    if (xml_digest(value['config_xml']) != value['config_sha256'] or
            xml_digest(value['live_xml']) != value['live_sha256']):
        common.conflict()


def validate_shares(record, plan, root):
    shares = plan['shares']
    if not isinstance(shares, list):
        common.conflict()
    mappings = record['action_receipts']['ordinary_inputs']['shares']
    if ([item['mapping_before'] for item in shares] != mappings or
            len({item['mapping_uuid'] for item in shares}) != len(shares)):
        common.conflict()
    filesystems = root.findall('./devices/filesystem')
    if len(filesystems) != len(shares):
        common.conflict()
    original = (ordinary_xml.parse(plan['source']['config_xml'])
                if plan['source'] is not None else etree.Element('domain'))
    original_fs = original.findall('./devices/filesystem')
    for index, (intent, node) in enumerate(zip(shares, filesystems)):
        share_mount.validate(intent)
        if (intent['action'] != 'mount' or intent['host'] != record['admitted_host'] or
                intent['instance_uuid'] != record['instance_uuid']):
            common.conflict()
        expected = etree.Element('filesystem', type='mount', accessmode='passthrough')
        etree.SubElement(expected, 'driver', type='virtiofs')
        etree.SubElement(expected, 'source', dir=intent['mountpoint'])
        etree.SubElement(expected, 'target', dir=intent['mapping_before']['tag'])
        # Existing explicit device placement is preserved by the single
        # template's common same-source address/alias binding.
        if index < len(original_fs):
            for child in original_fs[index]:
                if child.tag == 'address' or (child.tag == 'alias' and
                        child.get('name', '').startswith('ua-')):
                    expected.append(copy.deepcopy(child))
        if etree.tostring(node, method='c14n') != etree.tostring(expected, method='c14n'):
            common.conflict()


def validate(record, plan):
    if not selected(record):
        common.conflict()
    common.exact(plan, ('version', 'profile', 'source', 'inputs_sha256',
        'frontend', 'disks', 'outputs', 'instance_directory', 'shares',
        'repairs', 'volumes', 'legacy', 'cache', 'cpu', 'network',
        'cpu_down', 'cpu_up', 'mdevs', 'serial_config', 'serials',
        'serial_release', 'cpu_default', 'pmem', 'tpm'))
    if (type(plan['version']) is not int or plan['version'] != 1 or
            plan['profile'] != PROFILE or
            plan['inputs_sha256'] != common.digest(record['action_receipts'][
                'guest_inputs'])):
        common.conflict()
    source(plan['source'], record['instance_uuid'])
    if (record['kind'] == 'lifecycle_start' and plan['source'] is not None and
            plan['source']['active']):
        common.conflict()
    root = etree.fromstring(plan['frontend'].encode())
    ordinary_xml.identity(plan['frontend'], record['instance_uuid'])
    validate_serials(plan, root)
    validate_shares(record, plan, root)
    ordinary_xml.cpu_evidence(plan['frontend'], plan['cpu'])
    ordinary_cpu.validate(record, plan)
    ordinary_pmem.validate(record, plan, root)
    ordinary_tpm.validate(record, plan)
    if not isinstance(plan['mdevs'], list):
        common.conflict()
    original = (ordinary_xml.parse(plan['source']['config_xml'])
                if plan['source'] is not None else etree.Element('domain'))
    identities = lambda document: [node.get('uuid') for node in document.findall(
        "./devices/hostdev[@type='mdev']/source/address")]
    expected_mdevs = identities(original)
    if ([item['uuid'] for item in plan['mdevs']] != expected_mdevs or
            identities(root) != expected_mdevs or
            len(set(expected_mdevs)) != len(expected_mdevs)):
        common.conflict()
    for item in plan['mdevs']:
        mdev_evidence(item)
    network_plan(record, plan['network'])
    raw = record['action_receipts']['guest_inputs']['numa']
    numa = jsonutils.loads(raw) if raw is not None else None
    for key in ('cpu_down', 'cpu_up'):
        value = plan[key]
        local_power_contract.cpu_plan(value)
        if value['numa'] != local_power_contract.numa_binding(numa):
            common.conflict()
        decoded = (local_power_contract.cpu_numa(numa, record['instance_uuid'])
                   if value['enabled'] and numa is not None else None)
        targets = ((decoded.cpu_pinning | decoded.cpuset_reserved) &
                   set(value['dedicated'])) if decoded else set()
        if value['targets'] != sorted(targets):
            common.conflict()
    if dict(plan['cpu_down'], governor=None) != dict(plan['cpu_up'], governor=None):
        common.conflict()
    if root.findtext('uuid') != record['instance_uuid']:
        common.conflict()
    if plan['source'] is not None and xml_digest(plan['frontend']) != (
            xml_digest(preserve_addresses(plan['frontend'],
                plan['source']['config_xml']))):
        common.conflict()
    common.identity(plan['instance_directory'])
    if not isinstance(plan['disks'], list):
        common.conflict()
    lifecycle_cache.validate(plan['cache'], record,
        {disk['name']: disk['xml'] for disk in plan['disks']})
    for disk in plan['disks']:
        common.exact(disk, ('name', 'backend', 'mapping', 'unit', 'xml', 'repair'))
        if disk['name'] not in ('disk', 'disk.local', 'disk.swap', 'disk.config'):
            common.conflict()
        if disk['backend'] not in ('flat', 'qcow2', 'rbd'):
            common.conflict()
        if not disk_in_frontend(disk['xml'], root):
            common.conflict()
        if disk['repair'] is not None:
            repair = disk['repair']
            common.exact(repair, ('slot', 'image_id', 'image', 'target',
                'stage', 'backing_file', 'disk_path', 'virtual_size'))
            if (repair['slot'] != disk['name'] or repair['image_id'] !=
                    record['action_receipts']['guest_inputs']['instance'][
                        'image_ref']):
                common.conflict()
    if len({d['name'] for d in plan['disks']}) != len(plan['disks']):
        common.conflict()
    if not isinstance(plan['repairs'], list):
        common.conflict()
    disk_repairs = [d['repair'] for d in plan['disks'] if d['repair'] is not None]
    kernel_repairs = []
    for repair in plan['repairs']:
        common.exact(repair, ('slot', 'image_id', 'image', 'target',
            'stage', 'backing_file', 'disk_path', 'virtual_size'))
        if repair['slot'] in ('kernel', 'ramdisk'):
            if (repair['image_id'] != record['action_receipts']['guest_inputs'][
                    'instance'][repair['slot'] + '_id'] or
                    repair['target'] != plan['instance_directory'] + '/' +
                    repair['slot'] or repair['backing_file'] is not None or
                    repair['disk_path'] is not None):
                common.conflict()
            kernel_repairs.append(repair)
    if plan['repairs'] != disk_repairs + kernel_repairs:
        common.conflict()
    if len({r['slot'] for r in plan['repairs']}) != len(plan['repairs']):
        common.conflict()
    if not isinstance(plan['legacy'], list):
        common.conflict()
    for legacy in plan['legacy']:
        common.exact(legacy, ('slot', 'source', 'target', 'stage', 'size',
                             'resize_filesystem', 'source_file'))
        if (legacy['slot'] not in {d['name'] for d in plan['disks']} or
                type(legacy['size']) is not int or legacy['size'] <= 0 or
                legacy['size'] % 1024 ** 3 or
                legacy['target'] != legacy['source'] + '_' + str(
                    legacy['size'] // 1024 ** 3) or
                type(legacy['resize_filesystem']) is not bool):
            common.conflict()
        common.identity(legacy['source'])
        common.identity(legacy['stage'])
        if legacy['resize_filesystem'] and (
                not posixpath.isabs(legacy['stage']) or '?' in legacy['stage']):
            common.conflict()
        if legacy['source_file'] is not None:
            file_result(legacy['source_file'])
        elif not any(repair['target'] == legacy['source'] and
                     repair['slot'] == legacy['slot']
                     for repair in plan['repairs']):
            common.conflict()
    if len({v['slot'] for v in plan['legacy']}) != len(plan['legacy']):
        common.conflict()
    if not isinstance(plan['volumes'], list):
        common.conflict()
    for volume in plan['volumes']:
        common.exact(volume, ('bdm_uuid', 'kind', 'binding', 'mapping', 'xml',
                              'evidence', 'mount', 'connection_info', 'connects',
                              'scsi_connection', 'crypto', 'nfs_graph') +
                              (('md_plan',) if 'md_plan' in volume else ()) +
                              (('frontend',) if 'frontend' in volume else ()))
        if (volume['kind'] not in ('rbd_network', 'nfs_file', 'nvme_namespace', 'nvme_md', 'nvme_md_restore', 'nvme_replica_namespace', 'scsi_block') or
                volume['binding'] not in record['action_receipts'][
                    'local_power']['bindings'] or
                volume['bdm_uuid'] != volume['binding']['uuid'] or
                volume['binding']['connection_info']['driver_volume_type'] not in
                ({'rbd_network': ('rbd',), 'nfs_file': ('nfs',),
                  'nvme_namespace': ('nvmeof',),
                  'nvme_md': ('nvmeof',), 'nvme_md_restore': ('nvmeof',),
                  'nvme_replica_namespace': ('nvmeof',),
                  'scsi_block': ('iscsi', 'fibre_channel')}[volume['kind']])):
            common.conflict()
        if 'md_plan' in volume:
            from nova.compute import ordinary_md_restore
            if volume['kind'] not in ('nvme_md', 'nvme_md_restore'):
                common.conflict()
            ordinary_md_restore.plan(record, volume['md_plan'])
            if (volume['md_plan']['binding'] != volume['binding'] or
                    volume['md_plan']['evidence'] != volume['evidence']):
                common.conflict()
        if 'frontend' in volume:
            from nova.compute import ordinary_nvme_swap
            if plan['source'] is None:
                common.conflict()
            for xml in (plan['source']['config_xml'], plan['source']['live_xml'], volume['xml']):
                ordinary_nvme_swap.frontend_disk(volume['frontend'], volume['binding'], xml)
            ordinary_nvme_swap.frontend_disk(volume['frontend'], volume['binding'], plan['frontend'])
        evidence = volume['evidence']
        if volume['crypto'] is not None:
            crypto_intent(volume['crypto'], volume['binding'])
            if (volume['crypto']['mode'] == 'native_new' and
                    volume['crypto']['operation_id'] != record['id']):
                common.conflict()
            if volume['crypto']['mode'] == 'native_new':
                initial = volume['crypto']['header_before']
                if evidence is None:
                    if initial is not None:
                        common.conflict()
                else:
                    header_evidence(volume['kind'], volume['crypto'], initial, evidence)
                    if initial['source'] != volume['connection_info']['data']['device_path']:
                        common.conflict()
            secret = etree.fromstring(volume['xml'].encode()).find(
                './encryption/secret')
            if volume['crypto']['mode'] == 'external_new':
                if (secret is not None or volume['crypto']['operation_id'] != record['id'] or
                        evidence != volume['crypto']['raw_evidence']):
                    common.conflict()
            elif volume['crypto']['mode'] == 'external_noop':
                if secret is not None:
                    common.conflict()
            elif volume['crypto']['mode'] == 'external_retained':
                if (secret is not None or volume['evidence'] !=
                        volume['crypto']['evidence'] or
                        volume['connection_info'] != volume['crypto'][
                            'connection_info']):
                    common.conflict()
            elif (secret is None or secret.get('uuid') !=
                    volume['crypto']['secret_uuid'] or
                    secret.get('type') != 'passphrase'):
                common.conflict()
        if volume['kind'] == 'rbd_network':
            if (evidence is not None or volume['mount'] is not None or
                    volume['connection_info'] != volume['binding'][
                        'connection_info']):
                common.conflict()
        elif volume['kind'] == 'scsi_block':
            from nova.compute import storage_contract
            connection = volume['scsi_connection']
            common.exact(connection, ('binding', 'provenance', 'identity',
                                      'encryption'))
            if (connection['binding'] != volume['binding'] or
                    connection['provenance'] != record['action_receipts'][
                        'connections'][volume['bdm_uuid']] or
                    connection['identity'] != storage_contract.connection_mapping(
                        volume['binding']['connection_info']) or
                    connection['encryption'] != {} or volume['mount'] is not None):
                common.conflict()
            expected_ci = copy.deepcopy(volume['binding']['connection_info'])
            if evidence is None:
                expected_ci['data']['device_path'] = pending_volume_path(
                    volume['binding'])
            else:
                scsi_evidence(expected_ci, evidence)
            if volume['connection_info'] != expected_ci:
                common.conflict()
        elif volume['kind'] == 'nvme_replica_namespace':
            from nova.compute import ordinary_md
            expected_ci = volume['binding']['connection_info']
            ordinary_md.replica_source(expected_ci, volume['binding'],
                plan['source']['config_xml'] if plan['source'] is not None else None, volume.get('frontend'))
            ordinary_md.replica_evidence(expected_ci, evidence)
            if (volume['mount'] is not None or volume['connects'] or
                    volume['connection_info'] != expected_ci):
                common.conflict()
        elif volume['kind'] in ('nvme_md', 'nvme_md_restore'):
            from nova.compute import ordinary_md
            expected_ci = copy.deepcopy(volume['binding']['connection_info'])
            if volume['kind'] == 'nvme_md_restore':
                if evidence is not None or volume.get('md_plan') is None or volume['md_plan']['setup'] is None:
                    common.conflict()
            else:
                ordinary_md.evidence(expected_ci, evidence)
                if volume.get('md_plan') is not None and volume['md_plan']['setup'] is not None:
                    common.conflict()
            expected_ci['data']['device_path'] = ('/dev/md/' + volume['md_plan']['alias']['alias']
                if volume.get('md_plan') is not None else evidence['path'])
            setup = volume.get('md_plan', {}).get('setup')
            if setup is None or setup['classified'] is not None:
                if volume['connects']:
                    common.conflict()
            else:
                initial = setup.get('initial_namespaces')
                if initial is None:
                    common.conflict()
                cursor = 0
                for target, observed in zip(setup['targets'], initial):
                    if observed is not None:
                        continue
                    count = 0
                    while cursor < len(volume['connects']) and volume['connects'][cursor]['target'] == target:
                        current = volume['connects'][cursor]
                        if count >= len(target['portals']) or current['portal'] != target['portals'][count]:
                            common.conflict()
                        cursor += 1
                        count += 1
                    if not count:
                        common.conflict()
                if cursor != len(volume['connects']):
                    common.conflict()
            if (volume['mount'] is not None or
                    volume['connection_info'] != expected_ci or
                    expected_ci['data']['vol_uuid'] != volume['binding']['volume_id']):
                common.conflict()
        elif volume['kind'] == 'nvme_namespace':
            expected_ci = copy.deepcopy(volume['binding']['connection_info'])
            expected_ci['data']['device_path'] = (evidence['path']
                if evidence is not None else pending_volume_path(
                    volume['binding']))
            if (volume['mount'] is not None or volume['connection_info'] !=
                    expected_ci):
                common.conflict()
            if evidence is not None:
                nvme_evidence(volume['connection_info'], evidence)
            elif not volume['connects']:
                common.conflict()
        else:
            nfs_mount(volume['mount'])
            if (volume['mount']['binding'] != volume['binding'] or
                    volume['mount']['operation_id'] != record['id'] or
                    volume['mount']['host'] != record['admitted_host'] or
                    volume['connection_info'] != volume['mount'][
                        'connection_info']):
                common.conflict()
        if (volume['kind'] != 'scsi_block' and
                volume['scsi_connection'] is not None):
            common.conflict()
        if not isinstance(volume['connects'], list):
            common.conflict()
        for index, connection in enumerate(volume['connects']):
            nvme_connect(connection)
            if (volume['kind'] not in ('nvme_namespace', 'nvme_md_restore') or
                    connection['binding'] != volume['binding'] or
                    connection['operation_id'] != record['id'] or
                    connection['host'] != record['admitted_host'] or
                    volume['kind'] == 'nvme_namespace' and
                    connection['portal'] != connection['target']['portals'][index]):
                common.conflict()
        if volume['kind'] == 'nfs_file' and evidence is not None:
            common.exact(evidence, ('mount', 'path', 'file'))
            common.exact(evidence['mount'], ('mountpoint', 'fstype', 'export'))
            common.exact(evidence['file'], ('dev', 'ino'))
            data = volume['connection_info']['data']
            if (evidence['mount']['fstype'] not in ('nfs', 'nfs4') or
                    evidence['mount']['export'] != data['export'] or
                    evidence['path'] != data['device_path'] or
                    evidence['path'] != evidence['mount']['mountpoint'] + '/' +
                    data['name'] or any(type(evidence['file'][k]) is not int or
                    evidence['file'][k] < 0 for k in ('dev', 'ino'))):
                common.conflict()
        ordinary_nfs_graph.intent(volume)
        if volume['nfs_graph'] is not None and volume['nfs_graph']['before'] is not None:
            ordinary_nfs_graph.source(volume, volume['nfs_graph']['before'], plan['source'])
        if not disk_in_frontend(volume['xml'], root):
            common.conflict()
    if {v['bdm_uuid'] for v in plan['volumes']} != {b['uuid'] for b in
            record['action_receipts']['local_power']['bindings']
            if b['connection_info']}:
        common.conflict()
    common.exact(plan['outputs'], ('vcpu_model', 'default_ephemeral_device',
        'default_swap_device', 'machine_type'))
    if plan['outputs']['machine_type'] != root.find('os/type').get('machine'):
        common.conflict()

    outputs = plan['outputs']
    inputs = record['action_receipts']['guest_inputs']
    disks = {disk['name']: disk for disk in plan['disks']}
    for field, name in (('default_ephemeral_device', 'disk.local'),
                        ('default_swap_device', 'disk.swap')):
        expected = inputs['instance'][field]
        if name in disks:
            target = etree.fromstring(disks[name]['xml'].encode()).find('target')
            expected = '/dev/' + target.get('dev')
        if outputs[field] != expected:
            common.conflict()
    validate_cpu(outputs, root)


def mdev_evidence(value):
    common.exact(value, ('uuid', 'dev_id', 'parent', 'type', 'iommu_group',
                         'xml', 'active'))
    common.uuid(value['uuid'])
    for key in ('dev_id', 'parent', 'type'):
        common.identity(value[key])
    root = ordinary_xml.parse(value['xml'])
    caps = root.findall("capability[@type='mdev']")
    if (root.tag != 'device' or root.findtext('name') != value['dev_id'] or
            root.findtext('parent') != value['parent'] or len(caps) != 1 or
            type(value['active']) is not int or value['active'] != 1 or
            type(value['iommu_group']) is not int or value['iommu_group'] < 0):
        common.conflict()
    cap = caps[0]
    if (cap.find('type') is None or cap.find('iommuGroup') is None or
            cap.find('type').get('id') != value['type'] or
            cap.find('iommuGroup').get('number') != str(value['iommu_group'])):
        common.conflict()
    uuid = cap.findtext('uuid')
    if uuid is None:
        name = value['dev_id']
        if not name.startswith('mdev_'):
            common.conflict()
        uuid = name[5:41].replace('_', '-')
    if uuid != value['uuid']:
        common.conflict()


def validate_cpu(outputs, root):
    from oslo_serialization import jsonutils
    from nova import objects
    from nova.compute.local_power_contract import numa_binding
    cpu = root.find('cpu')
    if cpu is None:
        if outputs['vcpu_model'] is not None:
            common.conflict()
        return
    if not isinstance(outputs['vcpu_model'], str):
        common.conflict()
    data = jsonutils.loads(outputs['vcpu_model'])
    model = objects.VirtCPUModel(**{key: cpu.findtext(key) for key in
                                   ('arch', 'vendor', 'model')},
        mode=cpu.get('mode'), match=cpu.get('match'))
    native_topology = cpu.find('topology')
    model.topology = (objects.VirtCPUTopology(**{key: int(
        native_topology.get(key))
        for key in ('sockets', 'cores', 'threads')})
        if native_topology is not None else None)
    model.features = [objects.VirtCPUFeature(name=feature.get('name'),
        policy=feature.get('policy', 'require')) for feature in cpu.findall(
            'feature')]
    actual = numa_binding(data)
    expected = numa_binding(model.obj_to_primitive())
    for primitive in (actual, expected):
        features = primitive['nova_object.data']['features']
        primitive['nova_object.data']['features'] = sorted(
            features, key=common.canonical)
    if actual != expected:
        common.conflict()


def network_events(network, timeout, kind, hard_vnic_types):
    if not timeout:
        return []
    # Both legacy power_on and explicit HARD enter driver._hard_reboot.
    if kind in ('lifecycle_start', 'lifecycle_reboot_hard'):
        if not hard_vnic_types:
            return []
        events = [['network-vif-plugged', vif['id']] for vif in network
                  if vif['vnic_type'] in hard_vnic_types]
        if events:
            return events
        # Actual _create_guest_with_network falls back when external_events
        # is empty, even if a nonempty workaround list selected no VNIC.
    return [['network-vif-plugged', vif['id']] for vif in network
        if vif.get('active', True) is False and
        vif.get('vnic_type') != 'remote-managed']


def network_plan(record, value):
    common.exact(value, ('data', 'events', 'timeout', 'fatal', 'hard_vnic_types'))
    cached = record['action_receipts']['ordinary_inputs']['network_cache']
    cached = jsonutils.loads(cached) if cached is not None else []
    if (not isinstance(value['hard_vnic_types'], list) or
            any(not isinstance(v, str) or not v for v in value['hard_vnic_types']) or
            value['data'] != cached or type(value['timeout']) is not int or
            value['timeout'] < 0 or type(value['fatal']) is not bool or
            value['events'] != network_events(value['data'], value['timeout'],
                record['kind'], value['hard_vnic_types'])):
        common.conflict()


def phases(record):
    from nova.compute import ordinary_md_restore
    plan = record['action_receipts']['start']
    validate(record, plan)
    repairs = [(phase + ':' + repair['slot'], repair)
        for repair in plan['repairs']
        for phase in ('ordinary_image_fetch', 'ordinary_image_verify',
                      'ordinary_image_convert', 'ordinary_image_publish')]
    repairs += [(phase + ':' + legacy['slot'], legacy)
        for legacy in plan['legacy'] for phase in legacy_phases(legacy)]
    network = plan['network']
    unplug = [('ordinary_unplug', network)] if network['data'] else []
    register = [('ordinary_events_register', network)] if network['events'] else []
    plug = [('ordinary_plug', network)] if network['data'] else []
    wait = ([('ordinary_events_wait', network),
             ('ordinary_resume', {'frontend_sha256': xml_digest(realized_frontend(record))})]
            if network['events'] else [])
    tpm = plan['tpm']
    tpm_phases = ([] if tpm is None else
        ([('ordinary_tpm_define', tpm)] if tpm['mode'] == 'absent' else []) +
        [('ordinary_tpm_value', tpm)])
    external = []
    for volume in plan['volumes']:
        crypto = volume['crypto']
        if crypto is None or crypto['mode'] != 'external_new':
            continue
        actions = ['ordinary_crypto_header', 'ordinary_crypto_open']
        if crypto['link_before'].get('target') == crypto['publication']['raw']:
            actions.append('ordinary_crypto_unlink')
        actions.append('ordinary_crypto_link')
        external.extend((action + ':' + volume['bdm_uuid'], crypto) for action in actions)
    return [(phase, plan['cache']['probe'])
        for phase in lifecycle_cache.phases(plan['cache'])] + [
        ('ordinary_stop', {'source': plan['source']}),
        ('ordinary_save', {'source': plan['source']}),
        ('ordinary_cpu_down', plan['cpu_down'])] + [
        ('ordinary_serial_release:' + str(index), endpoint)
        for index, endpoint in enumerate(plan['serial_release'])] + [
        ('ordinary_retain', {'source': plan['source'],
                            'directory': plan['instance_directory']})] + [
        ('ordinary_pmem:' + item['slot'], item) for item in plan['pmem']] + unplug + [
        ('ordinary_directory', {'directory': plan['instance_directory']})] + repairs + [
        child for share in plan['shares'] for child in share_mount.children(record, share)] + [
        ('ordinary_disk:' + disk['name'], dict(disk, xml=lifecycle_cache.realize(
            disk['xml'], plan['cache'], record))) for disk in plan['disks']] + [
        ('ordinary_mount:' + volume['bdm_uuid'], volume['mount'])
        for volume in plan['volumes'] if volume['mount'] is not None] + [
        ('ordinary_nfs_graph:' + volume['bdm_uuid'], volume)
        for volume in plan['volumes'] if volume['nfs_graph'] is not None] + [
        ('ordinary_connect:' + volume['bdm_uuid'] + ':' + str(index), connect)
        for volume in plan['volumes']
        for index, connect in enumerate(volume['connects'])] + [
        ('ordinary_scsi_connect:' + volume['bdm_uuid'], volume)
        for volume in plan['volumes'] if volume['kind'] == 'scsi_block'
        and volume['evidence'] is None] + [
        child for volume in plan['volumes'] if volume.get('md_plan') is not None
        for child in ordinary_md_restore.steps(record, volume['md_plan'])] + [
        ('ordinary_crypto:' + volume['bdm_uuid'], volume['crypto'])
        for volume in plan['volumes'] if volume['crypto'] is not None and
        volume['crypto']['mode'] not in ('native_new', 'external_new')] + [
        (action + ':' + volume['bdm_uuid'], volume['crypto'])
        for volume in plan['volumes'] if volume['crypto'] is not None and
        volume['crypto']['mode'] == 'native_new'
        for action in ('ordinary_secret_header', 'ordinary_secret_define',
                       'ordinary_secret_value')] + external + [
        ('ordinary_volume:' + volume['bdm_uuid'], volume)
        for volume in plan['volumes']] + [
        ('ordinary_serial:' + entry['slot'], entry)
        for entry in plan['serials']] + register + plug + [
        ('ordinary_cpu_up', plan['cpu_up'])] + tpm_phases + [
        ('ordinary_define', {'frontend_sha256': xml_digest(realized_frontend(record))}),
        ('ordinary_launch', {'frontend_sha256': xml_digest(realized_frontend(record))})] + wait + [
        ('ordinary_observe', {'frontend_sha256': xml_digest(realized_frontend(record))})] + (
        [('ordinary_tpm_release', tpm)] if tpm is not None else []) + [
        ('ordinary_metadata', {'inputs_sha256': common.digest(
            record['action_receipts']['ordinary_inputs'])})]


def result(record, phase, intent, value):
    plan = record['action_receipts']['start']
    if phase in lifecycle_cache.PHASES:
        lifecycle_cache.result(record, phase, intent, value)
    elif phase.startswith('ordinary_md_'):
        from nova.compute import ordinary_md_restore
        ordinary_md_restore.step_result(record, phase, intent, value)
    elif phase.startswith('ordinary_pmem:'):
        if value != dict(outcome='retained', proof=intent['proof']):
            common.conflict()
    elif phase.startswith('ordinary_serial_release:'):
        local_power_contract.stop_result('stop_serial:0', intent, value)
    elif phase.startswith('ordinary_serial:'):
        serial_result(intent, value)
    elif phase in ('ordinary_cpu_down', 'ordinary_cpu_up'):
        local_power_contract.stop_result('stop_cpu', intent, value)
    elif phase == 'ordinary_stop':
        common.exact(value, ('before', 'after', 'sent', 'acknowledged'))
        before = intent['source']
        if value['before'] != before:
            common.conflict()
        sent = before is not None and before['active']
        if (value['sent'] is not sent or value['acknowledged'] != (
                0 if sent else None) or sent and type(
                    value['acknowledged']) is not int):
            common.conflict()
        after = copy.deepcopy(before)
        if after is not None:
            if value['after'] is None:
                common.conflict()
            source(value['after'], record['instance_uuid'])
            after.update(raw=5, active=False, live_id=None)
            xml_fields = ('config_xml', 'live_xml', 'config_sha256', 'live_sha256')
            if ({key: item for key, item in value['after'].items() if key not in xml_fields} !=
                    {key: item for key, item in after.items() if key not in xml_fields}):
                common.conflict()
            ordinary_xml.stopped_storage(before, value['after'])
        elif value['after'] is not None:
            common.conflict()
    elif phase == 'ordinary_save':
        common.exact(value, ('removed', 'acknowledged', 'present_after'))
        if (type(value['removed']) is not bool or
                value['present_after'] is not False or
                value['acknowledged'] != (0 if value['removed'] else None)):
            common.conflict()
    elif phase == 'ordinary_retain':
        if value != dict(intent, outcome='same_owner_retained'):
            common.conflict()
    elif phase == 'ordinary_directory':
        if value != dict(intent, outcome='present'):
            common.conflict()
    elif phase in ('ordinary_unplug', 'ordinary_plug'):
        if value != dict(network_sha256=common.digest(intent['data'])):
            common.conflict()
    elif phase == 'ordinary_events_register':
        if value != dict(events=intent['events'], registered=True):
            common.conflict()
    elif phase == 'ordinary_events_wait':
        common.exact(value, ('outcome',))
        permitted = ('fatal_failure', 'fatal_timeout') if intent['fatal'] else (
            'nonfatal_failure', 'nonfatal_timeout')
        if value['outcome'] not in ('completed',) + permitted:
            common.conflict()
    elif phase.startswith('ordinary_disk:'):
        if value != dict(name=intent['name'], xml=intent['xml']):
            common.conflict()
    elif phase.startswith('mount:'):
        share_mount.validate_result(intent, value)
    elif phase.startswith('share_directory:'):
        share_mount.directory_result(intent, value)
    elif phase.startswith('ordinary_mount:'):
        nfs_mount_result(intent, value)
    elif phase.startswith('ordinary_nfs_graph:'):
        ordinary_nfs_graph.result(record, intent, value)
    elif phase.startswith('ordinary_connect:'):
        nvme_connect_result(intent, value)
    elif phase.startswith('ordinary_scsi_connect:'):
        scsi_connect_result(intent, value)
    elif phase.startswith('ordinary_tpm_'):
        ordinary_tpm.result(record, phase, intent, value)
    elif phase.startswith('ordinary_secret_'):
        secret_result(record, phase, intent, value)
    elif phase.startswith('ordinary_crypto_'):
        external_result(record, phase, intent, value)
    elif phase.startswith('ordinary_crypto:'):
        expected = (dict(outcome='external_noop') if intent['mode'] == 'external_noop'
                    else dict(evidence=intent['evidence'], outcome='external_retained')
                    if intent['mode'] == 'external_retained' else
                    dict(secret_uuid=intent['secret_uuid'],
                         outcome='native_retained'))
        if value != expected:
            common.conflict()
    elif phase.startswith('ordinary_volume:'):
        volume_result(intent, value, record)
        if intent['nfs_graph'] is not None:
            ordinary_nfs_graph.confirmed(record, intent, dict(resource=value['evidence'], graph=value['nfs_graph']))
        if intent['crypto'] is not None and intent['crypto']['mode'] == 'external_new':
            opened = common.output(record, 'ordinary_crypto_open:' + intent['bdm_uuid'])
            link = common.output(record, 'ordinary_crypto_link:' + intent['bdm_uuid'])
            external_result(record, 'ordinary_crypto_link:' + intent['bdm_uuid'], intent['crypto'], link)
            if value['evidence'] != opened['evidence']:
                common.conflict()
        if intent['kind'] == 'scsi_block' and intent['evidence'] is None:
            connected = common.output(record, 'ordinary_scsi_connect:' +
                                      intent['bdm_uuid'])
            if connected != dict(connection_info=value['connection_info'],
                                 evidence=value['evidence']):
                common.conflict()
    elif phase.startswith('ordinary_legacy_'):
        legacy_result(record, phase, intent, value)
    elif phase.startswith('ordinary_image_'):
        image_result(record, phase, intent, value)
    elif phase == 'ordinary_define':
        common.exact(value, ('uuid', 'xml', 'active'))
        ordinary_xml.identity(value['xml'], record['instance_uuid'])
        if (value['uuid'] != record['instance_uuid'] or
                value['active'] is not False or
                not ordinary_xml.matches(realized_frontend(record),
                    value['xml'], plan['cpu'])):
            common.conflict()
    elif phase in ('ordinary_launch', 'ordinary_resume'):
        common.exact(value, ('uuid', 'raw', 'active', 'live_id', 'storage_ids'))
        ordinary_xml.validate_storage_ids(value['storage_ids'], realized_frontend(record))
        paused = phase == 'ordinary_launch' and bool(plan['network']['events'])
        if (value['uuid'] != record['instance_uuid'] or
                type(value['raw']) is not int or
                value['raw'] != (3 if paused else 1) or value['active'] is not True or
                type(value['live_id']) is not int or value['live_id'] < 0):
            common.conflict()
        if phase == 'ordinary_resume':
            if (common.output(record, 'ordinary_events_wait')['outcome'] not in
                    ('completed', 'nonfatal_failure', 'nonfatal_timeout') or
                    dict(value, raw=3) != common.output(record, 'ordinary_launch')):
                common.conflict()
    elif phase == 'ordinary_metadata':
        ordinary_metadata.result(record, value)
    elif phase == 'ordinary_observe':
        common.exact(value, ('run', 'live', 'config'))
        final = 'ordinary_resume' if plan['network']['events'] else 'ordinary_launch'
        if value['run'] != common.output(record, final):
            common.conflict()
        ordinary_xml.identity(value['live'], record['instance_uuid'],
                              value['run']['live_id'])
        ordinary_xml.identity(value['config'], record['instance_uuid'])
        if (value['run']['storage_ids'] != ordinary_xml.storage_ids(value['live'], value['config']) or
                ordinary_xml.static_storage_digest(value['config']) != ordinary_xml.static_storage_digest(
                common.output(record, 'ordinary_define')['xml'])):
            common.conflict()
        for key in ('live', 'config'):
            if not ordinary_xml.matches(realized_frontend(record),
                    value[key], plan['cpu'], live=key == 'live'):
                common.conflict()
    else:
        common.conflict()


def image_result(record, phase, intent, value):
    action, slot = phase.split(':', 1)
    if action == 'ordinary_image_fetch':
        common.exact(value, ('file',))
    elif action == 'ordinary_image_verify':
        common.exact(value, ('file', 'format', 'virtual_size'))
        if value['file'] != common.output(record,
                'ordinary_image_fetch:' + slot)['file']:
            common.conflict()
    elif action == 'ordinary_image_convert':
        common.exact(value, ('file', 'path', 'format'))
        if value['path'] not in (intent['stage'], intent['stage'] + '.converted'):
            common.conflict()
    elif action == 'ordinary_image_publish':
        common.exact(value, ('target', 'file'))
        expected = common.output(record,
            'ordinary_image_convert:' + slot)['file']
        if (value['target'] != intent['target'] or any(
                value['file'][key] != expected[key]
                for key in ('size', 'sha256'))):
            common.conflict()
    else:
        common.conflict()
    file_result(value['file'])


def file_result(value):
    common.exact(value, ('dev', 'ino', 'size', 'sha256'))
    if any(type(value[key]) is not int or value[key] < 0
           for key in ('dev', 'ino', 'size')):
        common.conflict()
    common.identity(value['sha256'])


def legacy_result(record, phase, intent, value):
    action, slot = phase.split(':', 1)
    if action in ('ordinary_legacy_copy', 'ordinary_legacy_extend'):
        common.exact(value, ('file', 'format', 'virtual_size'))
        if (value['format'] not in ('raw', 'qcow2') or
                type(value['virtual_size']) is not int or
                value['virtual_size'] < 0):
            common.conflict()
        if action == 'ordinary_legacy_copy':
            before = intent['source_file']
            if before is None:
                before = common.output(record,
                    'ordinary_image_publish:' + slot)['file']
            if any(value['file'][key] != before[key]
                   for key in ('size', 'sha256')):
                common.conflict()
        else:
            before = common.output(record, 'ordinary_legacy_copy:' + slot)
            if (value['format'] != before['format'] or
                    value['virtual_size'] != max(intent['size'],
                                                 before['virtual_size']) or
                    any(value['file'][key] != before['file'][key]
                        for key in ('dev', 'ino'))):
                common.conflict()
    elif action == 'ordinary_legacy_publish':
        common.exact(value, ('file', 'target'))
        expected = common.output(record, ('ordinary_legacy_fs_restore:'
            if intent['resize_filesystem'] else 'ordinary_legacy_extend:') + slot)
        if (value['target'] != intent['target'] or any(
                value['file'][key] != expected['file'][key]
                for key in ('size', 'sha256'))):
            common.conflict()
    elif action.startswith('ordinary_legacy_fs_'):
        legacy_fs_result(record, phase, intent, value)
    else:
        common.conflict()
    file_result(value['file'])


def legacy_phases(intent):
    phases = ['ordinary_legacy_copy', 'ordinary_legacy_extend']
    if intent['resize_filesystem']:
        phases += ['ordinary_legacy_fs_' + name for name in (
            'prepare', 'probe', 'check', 'resize', 'restore')]
    return phases + ['ordinary_legacy_publish']


def legacy_fs_result(record, phase, intent, value):
    if intent['resize_filesystem'] is not True:
        common.conflict()
    action, slot = phase.split(':')
    read = lambda name: common.output(record, 'ordinary_legacy_' + name + ':' + slot)
    copied, extended = read('copy'), read('extend')
    growth = copied['virtual_size'] < intent['size']
    if action == 'ordinary_legacy_fs_prepare':
        common.exact(value, ('file', 'path', 'format', 'virtual_size', 'prepared'))
        path = (intent['stage'] + '.fs.raw'
                if growth and copied['format'] == 'qcow2' else intent['stage'])
        if (value['path'] != path or value['prepared'] is not growth or
                value['format'] != ('raw' if growth else copied['format']) or
                value['virtual_size'] != extended['virtual_size'] or
                path == intent['stage'] and value['file'] != extended['file']):
            common.conflict()
        return
    prepared = read('fs_prepare')
    if action == 'ordinary_legacy_fs_restore':
        common.exact(value, ('file', 'path', 'format', 'virtual_size'))
        checked, resized = read('fs_check'), read('fs_resize')
        converted = copied['format'] == 'qcow2' and checked['sent']
        path = intent['stage'] + '.fs.restored' if converted else intent['stage']
        expected = resized if copied['format'] == 'raw' else extended
        if (value['path'] != path or value['format'] != copied['format'] or
                value['virtual_size'] != extended['virtual_size'] or
                not converted and value['file'] != expected['file']):
            common.conflict()
        return
    extra = ('applicable', 'superblock') if action.endswith('_probe') else ()
    common.exact(value, ('file', 'path', 'sent', 'exit_code') + extra)
    if action == 'ordinary_legacy_fs_probe':
        before, sent = prepared, growth
        if type(value['applicable']) is not bool:
            common.conflict()
        if value['applicable'] is not (sent and value['exit_code'] == 0):
            common.conflict()
        proof = value['superblock']
        if sent and value['exit_code'] != 0:
            common.exact(proof, ('offset', 'length', 'sha256', 'magic'))
            if (proof['offset'] != 1024 or proof['length'] != 1024 or
                    not isinstance(proof['magic'], str) or len(proof['magic']) != 4
                    or proof['magic'] == '53ef'):
                common.conflict()
            common.identity(proof['sha256'])
        elif proof is not None:
            common.conflict()
        if value['file'] != before['file']:
            common.conflict()
    elif action == 'ordinary_legacy_fs_check':
        before = read('fs_probe')
        sent = before['applicable']
    elif action == 'ordinary_legacy_fs_resize':
        before = read('fs_check')
        sent = before['sent'] and before['exit_code'] in (0, 1, 2)
    else:
        common.conflict()
    if (value['sent'] is not sent or value['path'] != before['path'] or
            any(value['file'][key] != before['file'][key]
                for key in ('dev', 'ino')) or
            not sent and (value['exit_code'] is not None or
                          value['file'] != before['file']) or
            sent and (type(value['exit_code']) is not int or
                      not 0 <= value['exit_code'] <= 255)):
        common.conflict()


def nfs_mount(intent, allow_umount=False):
    from nova.compute import storage_contract
    common.exact(intent, ('version', 'resource_kind', 'action', 'instance_uuid',
        'host', 'operation_id', 'binding', 'connection_info', 'mountpoint',
        'options'))
    if (type(intent['version']) is not int or intent['version'] != 1 or
            intent['resource_kind'] != 'ordinary_nfs_bdm' or
            intent['action'] not in (('mount', 'umount') if allow_umount else ('mount',))):
        common.conflict()
    storage_contract.validate_binding(intent['binding'], allow_lun=True)
    common.uuid(intent['operation_id'])
    common.identity(intent['host'])
    common.identity(intent['mountpoint'])
    ci = copy.deepcopy(intent['binding']['connection_info'])
    data = ci['data']
    name = data['name']
    if (ci['driver_volume_type'] != 'nfs' or not name or '/' in name or
            name in ('.', '..') or
            intent['instance_uuid'] != intent['binding']['instance_uuid'] or
            not intent['mountpoint'].startswith('/') or
            not isinstance(intent['options'], list) or
            any(not isinstance(v, str) for v in intent['options'])):
        common.conflict()
    path = intent['mountpoint'] + '/' + name
    if data.get('device_path', path) != path:
        common.conflict()
    data['device_path'] = path
    if ci != intent['connection_info']:
        common.conflict()


def nfs_matches(intent, mounted):
    return (isinstance(mounted, dict) and set(mounted) == {
        'fstype', 'export', 'mountpoint'} and mounted['fstype'] in ('nfs', 'nfs4')
        and mounted['export'] == intent['connection_info']['data']['export']
        and mounted['mountpoint'] == intent['mountpoint'])


def nfs_mount_result(intent, value):
    nfs_mount(intent)
    common.exact(value, ('outcome', 'mount', 'bdm_uuid', 'instance_uuid',
                         'resource'))
    if (value['outcome'] != 'mounted' or not nfs_matches(intent, value['mount']) or
            value['bdm_uuid'] != intent['binding']['uuid'] or
            value['instance_uuid'] != intent['instance_uuid'] or
            value['resource'] != {key: intent[key] for key in
                                  ('host', 'mountpoint')}):
        common.conflict()


def nfs_removal(record, value):
    selected = value.get('version') in (2, 3)
    field = 'selected_attach' if value.get('version') == 3 else 'selected_swap'
    common.exact(value, ('version', 'reference', 'mount_before') +
                 ((field, 'graph_before') if selected else ()))
    intent = value['reference']
    nfs_mount(intent, allow_umount=True)
    if (type(value['version']) is not int or value['version'] not in (1, 2, 3) or
            record['kind'] != 'volume_detach' or intent['action'] != 'umount' or
            intent['operation_id'] != record['id'] or
            intent['host'] != record['admitted_host'] or
            intent['instance_uuid'] != record['instance_uuid'] or
            intent['binding'] != record['request']['binding'] or
            not nfs_matches(intent, value['mount_before'])):
        common.conflict()

    if selected:
        from nova.compute import ordinary_nfs_attach, ordinary_nfs_swap
        from nova.privsep import ordinary_nfs_graph
        ref = value[field]
        validator = ordinary_nfs_attach if value['version'] == 3 else ordinary_nfs_swap
        validator.detach_reference(intent, ref)
        graph = value['graph_before']
        ordinary_nfs_graph.validate(graph, ref['source'], ref['format'], False, {})
        if {key: graph['mount'][key] for key in ('mountpoint', 'fstype', 'export')} != value['mount_before']:
            common.conflict()


def nfs_removal_result(intent, value):
    common.exact(value, ('outcome', 'mount', 'bdm_uuid', 'instance_uuid', 'resource'))
    ref = intent['reference']
    if (value['bdm_uuid'] != ref['binding']['uuid'] or
            value['instance_uuid'] != ref['instance_uuid'] or
            value['resource'] != {key: ref[key] for key in ('host', 'mountpoint')} or
            value['outcome'] not in ('retained', 'unmounted') or
            value['mount'] != (intent['mount_before'] if value['outcome'] == 'retained' else None)):
        common.conflict()


def nvme_target(ci, target):
    import uuid
    common.exact(target, ('nqn', 'host_nqn', 'namespace', 'portals'))
    common.exact(target['namespace'], ('field', 'value'))
    data = ci['data']
    nqn = data.get('target_nqn', data.get('nqn'))
    portals = data.get('portals')
    if portals is None:
        portals = [[data['target_portal'], data['target_port'],
                    data['transport_type']]]
    expected = [dict(address=a, port=str(p),
        transport='rdma' if t in ('rdma', 'RoCEv2') else 'tcp')
        for a, p, t in portals]
    if data.get('vol_uuid'):
        namespace = dict(field='uuid', value=str(uuid.UUID(data['vol_uuid'])))
    elif data.get('volume_nguid'):
        namespace = dict(field='nguid', value=str(uuid.UUID(
            data['volume_nguid'])))
    elif data.get('ns_id'):
        namespace = dict(field='nsid', value=str(data['ns_id']))
    else:
        common.conflict()
    if (target['nqn'] != nqn or target['namespace'] != namespace or
            target['portals'] != expected or
            data.get('host_nqn', target['host_nqn']) != target['host_nqn']):
        common.conflict()
    common.identity(target['host_nqn'])


def nvme_evidence(ci, evidence):
    common.exact(evidence, ('path', 'block', 'nqn', 'host_nqn', 'namespace',
                            'portals', 'controllers'))
    common.exact(evidence['block'], ('major', 'minor'))
    target = {key: evidence[key] for key in
              ('nqn', 'host_nqn', 'namespace', 'portals')}
    nvme_target(ci, target)
    if (not evidence['path'].startswith('/dev/nvme') or
            not isinstance(evidence['controllers'], list) or
            not evidence['controllers'] or any(type(v) is not int or v < 0
                                               for v in evidence['block'].values())):
        common.conflict()
    for controller in evidence['controllers']:
        common.exact(controller, ('controller', 'namespace', 'portal'))
        if (controller['portal'] not in target['portals'] or
                not controller['namespace'].startswith(
                    '/sys/class/nvme-fabrics/ctl/' +
                    controller['controller'] + '/')):
            common.conflict()


def pending_volume_path(binding):
    return '/dev/nova-ordinary-pending-' + binding['uuid']


def nvme_connect(intent):
    from nova.compute import storage_contract
    common.exact(intent, ('bdm_uuid', 'binding', 'operation_id', 'host', 'target',
                          'portal', 'controller', 'action'))
    storage_contract.validate_binding(intent['binding'], allow_lun=True)
    common.uuid(intent['operation_id'])
    common.identity(intent['host'])
    target = intent['target']
    ci = intent['binding']['connection_info']
    if 'volume_replicas' in ci['data']:
        from nova.compute import ordinary_md
        matches = 0
        for replica in ordinary_md.targets(ci):
            try:
                nvme_target(replica, target)
            except exception.DeviceMutationConflict:
                continue
            matches += 1
        if matches != 1:
            common.conflict()
    else:
        nvme_target(ci, target)
    if (intent['bdm_uuid'] != intent['binding']['uuid'] or
            intent['portal'] not in target['portals'] or
            intent['action'] not in ('connect', 'rescan') or
            (intent['action'] == 'connect' and intent['controller'] is not None)
            or (intent['action'] == 'rescan' and not isinstance(
                intent['controller'], str))):
        common.conflict()


def nvme_connect_result(intent, value):
    nvme_connect(intent)
    common.exact(value, ('controller', 'sent', 'portal', 'target'))
    if (not isinstance(value['controller'], str) or
            not value['controller'].startswith('nvme') or
            type(value['sent']) is not bool or value['portal'] != intent['portal']
            or value['target'] != intent['target'] or intent['action'] ==
            'rescan' and (value['controller'] != intent['controller'] or
                          value['sent'] is not True)):
        common.conflict()


def volume_xml(volume, ci, graph=None):
    root = etree.fromstring(volume['xml'].encode())
    if volume['kind'] in ('nvme_namespace', 'nvme_md', 'nvme_md_restore', 'nvme_replica_namespace', 'scsi_block'):
        root.find('source').set('dev', ci['data']['device_path'])
    if graph is not None:
        if volume['kind'] != 'nfs_file' or root.find('backingStore') is not None:
            common.conflict()
        root.append(ordinary_nfs_graph.backing(volume, graph))
    return etree.tostring(root, encoding='unicode')


def volume_outcome(intent):
    if intent['kind'] != 'rbd_network' and intent['evidence'] is None:
        return 'same_owner_restored'
    return 'same_owner_retained'


def md_volume_evidence(record, intent):
    if intent['kind'] == 'nvme_md':
        return intent['evidence']
    if record is None or intent['kind'] != 'nvme_md_restore':
        common.conflict()
    from nova.compute import ordinary_md_restore
    steps = ordinary_md_restore.steps(record, intent['md_plan'])
    # Only exact own confirmed start can supply the allocated array identity.
    evidence = steps[-1][1]['evidence']
    if evidence is None:
        common.conflict()
    return evidence


def volume_result(intent, value, record=None):
    common.exact(value, ('bdm_uuid', 'kind', 'xml', 'outcome', 'connection_info',
                         'evidence') + (('nfs_graph',) if intent['kind'] == 'nfs_file' else ()))
    expected = copy.deepcopy(intent['connection_info'])
    crypto = intent['crypto']
    external = crypto is not None and crypto['mode'] == 'external_new'
    if external:
        from nova.compute import ordinary_crypt
        expected['data']['device_path'] = crypto['publication']['link']
        opened = dict(outcome='opened', name=crypto['publication']['name'],
            number=value['evidence']['graph']['number'], uuid=ordinary_crypt.intent_uuid(crypto))
        ordinary_crypt.opened(dict(opened=opened, evidence=value['evidence']), crypto)
    if intent['kind'] == 'nvme_replica_namespace':
        from nova.compute import ordinary_md
        ordinary_md.replica_evidence(value['connection_info'], value['evidence'])
    elif intent['kind'] in ('nvme_md', 'nvme_md_restore'):
        from nova.compute import ordinary_md
        ordinary_md.evidence(value['connection_info'], value['evidence'])
        if ordinary_md.resource(value['evidence']) != ordinary_md.resource(md_volume_evidence(record, intent)):
            common.conflict()
        expected['data']['device_path'] = ('/dev/md/' + intent['md_plan']['alias']['alias']
            if intent.get('md_plan') is not None else value['evidence']['path'])
    elif intent['kind'] == 'nvme_namespace':
        nvme_evidence(value['connection_info'], value['evidence'])
        expected['data']['device_path'] = value['evidence']['path']
    elif intent['kind'] == 'scsi_block':
        scsi_evidence(value['connection_info'], value['evidence'])
        if intent['evidence'] is None:
            scsi_connect_result(intent, dict(
                connection_info=value['connection_info'],
                evidence=value['evidence']))
            expected = value['connection_info']
    elif intent['kind'] == 'nfs_file':
        evidence = value['evidence']
        common.exact(evidence, ('mount', 'path', 'file'))
        common.exact(evidence['file'], ('dev', 'ino'))
        if (not nfs_matches(intent['mount'], evidence['mount']) or
                evidence['path'] != expected['data']['device_path'] or
                any(type(v) is not int or v < 0 for v in
                    evidence['file'].values())):
            common.conflict()
        ordinary_nfs_graph.evidence(intent, value['nfs_graph'], evidence)
    elif value['evidence'] is not None:
        common.conflict()
    if (value['connection_info'] != expected or
            value['bdm_uuid'] != intent['bdm_uuid'] or
            value['kind'] != intent['kind'] or
            value['outcome'] != volume_outcome(intent) or
            disk_digest(value['xml']) != disk_digest(volume_xml(intent, expected, value.get('nfs_graph')))
            or not external and intent['kind'] not in ('nvme_md', 'nvme_md_restore') and intent['evidence'] is not None and
            intent['evidence'] != value['evidence']):
        common.conflict()


def realized_frontend(record):
    plan = record['action_receipts']['start']
    root = etree.fromstring(lifecycle_cache.realize(plan['frontend'],
        plan['cache'], record).encode())
    for entry, node in zip(plan['serials'], serial_nodes(root)):
        result = record['phase_results'].get('ordinary_serial:' + entry['slot'])
        if result is not None:
            serial_result(entry, result['output'])
            node.find('source').set('service', str(result['output']['port']))
    for volume in plan['volumes']:
        result = record['phase_results'].get('ordinary_volume:' +
                                              volume['bdm_uuid'])
        if result is None or volume['kind'] not in ('nvme_namespace', 'nvme_md', 'nvme_md_restore', 'nvme_replica_namespace',
                                                   'scsi_block', 'nfs_file'):
            continue
        result = result['output']
        volume_result(volume, result, record)
        original = etree.fromstring(volume['xml'].encode())
        target = original.find('target').get('dev')
        nodes = [disk for disk in root.findall('./devices/disk')
                 if disk.find('target').get('dev') == target]
        if len(nodes) != 1 or disk_digest(etree.tostring(nodes[0],
                encoding='unicode')) != disk_digest(volume['xml']):
            common.conflict()
        if volume['kind'] == 'nfs_file':
            ordinary_nfs_graph.confirmed(record, volume, dict(resource=result['evidence'], graph=result['nfs_graph']))
            nodes[0].append(ordinary_nfs_graph.backing(volume, result['nfs_graph']))
        else:
            nodes[0].find('source').set('dev', result['connection_info']['data']['device_path'])
    return etree.tostring(root, encoding='unicode')


def scsi_connect_result(intent, value):
    common.exact(value, ('connection_info', 'evidence'))
    if intent['kind'] != 'scsi_block' or intent['evidence'] is not None:
        common.conflict()
    expected = copy.deepcopy(intent['binding']['connection_info'])
    realized = value['connection_info']
    common.identity(realized['data']['device_path'])
    expected['data']['device_path'] = realized['data']['device_path']
    if 'multipath_id' in realized['data']:
        common.identity(realized['data']['multipath_id'])
        expected['data']['multipath_id'] = realized['data']['multipath_id']
    if realized != expected:
        common.conflict()
    scsi_evidence(realized, value['evidence'])


def scsi_evidence(ci, evidence):
    from nova.compute import storage_contract
    common.exact(evidence, ('version', 'protocol', 'graph'))
    identity = storage_contract.connection_mapping(ci)
    if type(evidence['version']) is not int or evidence['version'] != 1 or (
            evidence['protocol'] != identity['protocol']):
        common.conflict()

    def graph(node, depth=0):
        if depth >= 16:
            common.conflict()
        fields = ('kind', 'number', 'sectors')
        if node.get('kind') == 'scsi':
            common.exact(node, fields + ('identifier', 'transport'))
            common.identity(node['identifier'])
            if node['transport'] not in identity['paths']:
                common.conflict()
        elif node.get('kind') == 'partition':
            common.exact(node, fields + ('partition', 'start', 'parent'))
            graph(node['parent'], depth + 1)
            if (type(node['start']) is not int or node['start'] < 0 or
                    type(node['partition']) is not int or node['partition'] < 1
                    or node['start'] + node['sectors'] >
                    node['parent']['sectors']):
                common.conflict()
        elif node.get('kind') == 'dm':
            common.exact(node, fields + ('table', 'slaves'))
            if (not isinstance(node['slaves'], list) or
                    not 1 <= len(node['slaves']) <= 64):
                common.conflict()
            for child in node['slaves']:
                graph(child, depth + 1)
            dm_table_evidence(node)
        else:
            common.conflict()
        if (not isinstance(node['number'], list) or len(node['number']) != 2 or
                any(type(v) is not int or v < 0 for v in node['number']) or
                type(node['sectors']) is not int or node['sectors'] <= 0):
            common.conflict()
    graph(evidence['graph'])


def dm_table_evidence(node):
    table = node['table']
    common.exact(table, ('version', 'uuid', 'number', 'event', 'readonly',
                         'segments'))
    common.identity(table['uuid'])
    if (type(table['version']) is not int or table['version'] != 1 or
            table['number'] != node['number'] or
            type(table['event']) is not int or not 0 <= table['event'] < 2 ** 32
            or type(table['readonly']) is not bool or
            not isinstance(table['segments'], list) or
            not 1 <= len(table['segments']) <= 64):
        common.conflict()
    slaves = {tuple(s['number']): s for s in node['slaves']}
    if len(slaves) != len(node['slaves']):
        common.conflict()
    used, end = set(), 0
    for segment in table['segments']:
        fields = ('kind', 'start', 'sectors', 'number', 'offset')
        if segment.get('kind') == 'multipath':
            numbers = multipath_segment(segment)
            if segment['start'] != end:
                common.conflict()
            identities = set()
            for number in numbers:
                child = slaves.get(number)
                if (child is None or segment['start'] + segment['sectors'] >
                        child['sectors']):
                    common.conflict()
                identities.update(scsi_identifiers(child))
            if len(identities) != 1:
                common.conflict()
            used.update(numbers)
            end += segment['sectors']
            continue
        if segment.get('kind') == 'crypt':
            common.exact(segment, fields + ('cipher', 'key_size', 'iv_offset',
                                            'options'))
            if (not isinstance(segment['cipher'], str) or not re.fullmatch(
                    r'[A-Za-z0-9_():,.-]{1,128}', segment['cipher']) or
                    type(segment['key_size']) is not int or
                    not 0 <= segment['key_size'] <= 8192 or
                    segment['key_size'] % 8 or
                    type(segment['iv_offset']) is not int or
                    not 0 <= segment['iv_offset'] < 2 ** 64 or
                    not isinstance(segment['options'], list)):
                common.conflict()
            seen = set()
            for option in segment['options']:
                if (not isinstance(option, str) or option in seen or
                        option not in ('allow_discards', 'same_cpu_crypt',
                            'submit_from_crypt_cpus', 'no_read_workqueue',
                            'no_write_workqueue', 'iv_large_sectors') and
                        not re.fullmatch(r'sector_size:(512|1024|2048|4096)',
                                         option)):
                    common.conflict()
                seen.add(option)
        elif segment.get('kind') == 'linear':
            common.exact(segment, fields)
        else:
            common.conflict()
        if (not isinstance(segment['number'], list) or
                len(segment['number']) != 2 or
                any(type(n) is not int or n < 0 for n in segment['number']) or
                any(type(segment[k]) is not int or segment[k] < 0
                    for k in ('start', 'sectors', 'offset')) or
                segment['sectors'] == 0 or segment['start'] != end):
            common.conflict()
        number = tuple(segment['number'])
        slave = slaves.get(number)
        if slave is None or segment['offset'] + segment['sectors'] > (
                slave['sectors']):
            common.conflict()
        used.add(number)
        end += segment['sectors']
    if end != node['sectors'] or used != set(slaves):
        common.conflict()


def scsi_identifiers(node):
    if node['kind'] == 'scsi':
        return {node['identifier']}
    if node['kind'] == 'partition':
        return scsi_identifiers(node['parent'])
    return set().union(*(scsi_identifiers(child) for child in node['slaves']))


def multipath_segment(segment):
    common.exact(segment, ('kind', 'start', 'sectors', 'features', 'handler',
                           'selected', 'groups'))
    if (any(type(segment[k]) is not int or segment[k] < 0 for k in
            ('start', 'sectors')) or not segment['sectors'] or
            segment['start'] + segment['sectors'] >= 2 ** 64 or
            not isinstance(segment['features'], list) or
            len(segment['features']) > 8 or
            any(not isinstance(v, str) for v in segment['features']) or
            segment['handler'] is not None and (
                not isinstance(segment['handler'], str) or not re.fullmatch(
                    r'[A-Za-z0-9_-]{1,128}', segment['handler'])) or
            not isinstance(segment['groups'], list) or
            not 1 <= len(segment['groups']) <= 64 or
            type(segment['selected']) is not int or
            not 1 <= segment['selected'] <= len(segment['groups'])):
        common.conflict()
    features = segment['features']
    cursor, seen = 0, set()
    while cursor < len(features):
        name = features[cursor]
        cursor += 1
        if name in seen:
            common.conflict()
        seen.add(name)
        if name in ('queue_if_no_path', 'retain_attached_hw_handler'):
            continue
        if cursor == len(features):
            common.conflict()
        value = features[cursor]
        cursor += 1
        if name == 'queue_mode' and value == 'bio':
            continue
        limits = {'pg_init_retries': (1, 50), 'pg_init_delay_msecs': (0, 60000)}
        if (name not in limits or not re.fullmatch(r'0|[1-9][0-9]{0,4}', value)
                or not limits[name][0] <= int(value) <= limits[name][1]):
            common.conflict()
    numbers = set()
    for group in segment['groups']:
        common.exact(group, ('selector', 'paths'))
        fields = {'round-robin': 1, 'queue-length': 1, 'service-time': 2}.get(
            group['selector'])
        if fields is None or not isinstance(group['paths'], list) or not (
                1 <= len(group['paths']) <= 64):
            common.conflict()
        for path in group['paths']:
            common.exact(path, ('number', 'args'))
            if (not isinstance(path['number'], list) or len(path['number']) != 2
                    or any(type(n) is not int or n < 0 for n in path['number'])
                    or path['number'][0] >= 4096 or path['number'][1] >= 1048576
                    or not isinstance(path['args'], list) or
                    len(path['args']) != fields or
                    any(type(n) is not int or n < 0 for n in path['args']) or
                    path['args'][0] > 1 or fields == 2 and path['args'][1] > 100):
                common.conflict()
            number = tuple(path['number'])
            if number in numbers:
                common.conflict()
            numbers.add(number)
    if len(numbers) > 64:
        common.conflict()
    return numbers


def native_header_kind(ci):
    if ci['driver_volume_type'] == 'rbd':
        return 'network_no_local_header'
    if ci['driver_volume_type'] == 'nfs':
        image_format = ci['data'].get('format', 'raw')
        if image_format not in ('raw', 'qcow2'):
            raise exception.DeviceMutationUnsupported()
        return 'file_qcow2_luks1' if image_format == 'qcow2' else 'file_luks1'
    return 'block_luks1'


def native_header_reader(intent):
    return {'file_qcow2_luks1': 'file_qcow2', 'file_luks1': 'file',
            'block_luks1': 'block'}[intent['header_kind']]


def same_secret_header(left, right):
    from nova.privsep import ordinary_luks
    def normalized(value):
        volume = copy.deepcopy(value['volume'])
        if 'nfs_graph' in volume:
            volume['nfs_graph'] = ordinary_nfs_graph.native.stable(volume['nfs_graph'])
        return volume
    return (normalized(left) == normalized(right) and
            ordinary_luks.stable_header(left['header']) ==
            ordinary_luks.stable_header(right['header']))


def header_evidence(kind, intent, proof, resource):
    from nova.privsep import ordinary_luks
    if intent['header_kind'] == 'network_no_local_header':
        if proof is not None or kind != 'rbd_network':
            common.conflict()
        return
    qcow = intent['header_kind'] == 'file_qcow2_luks1'
    common.exact(proof, ('kind', 'source', 'path', 'identity', 'number', 'header') +
        (('format', 'physical_size', 'container', 'dirty') if qcow else ('capacity',)))
    if not posixpath.isabs(proof['source']) or not posixpath.isabs(proof['path']):
        common.conflict()
    common.exact(proof['identity'], ('dev', 'ino', 'rdev'))
    if any(type(v) is not int or v < 0 for v in proof['identity'].values()):
        common.conflict()
    if qcow:
        if proof['format'] != 'qcow2':
            common.conflict()
        ordinary_luks.validate_qcow({k: proof[k] for k in ('container', 'header', 'dirty')},
                                   proof['physical_size'], intent['encryption'])
        # These require separate resource/build producers, not top-header proof.
        # Interim holds until their ordinary resource rows are implemented.
        if (proof['container']['incompatible'] & 4 or
                proof['container']['compression']):
            raise exception.DeviceMutationUnsupported()
    else:
        ordinary_luks.validate_public(proof['header'], proof['capacity'],
                                      intent['encryption'])
    if intent['header_kind'] in ('file_luks1', 'file_qcow2_luks1'):
        if (proof['kind'] != 'file' or proof['number'] is not None or
                proof['identity']['rdev'] != 0 or
                proof['source'] != resource['path'] or
                {k: proof['identity'][k] for k in ('dev', 'ino')} != resource['file']):
            common.conflict()
    else:
        if (proof['kind'] != 'block' or not posixpath.isabs(proof['path']) or
                not isinstance(proof['number'], list) or len(proof['number']) != 2 or
                any(type(v) is not int or v < 0 for v in proof['number'])):
            common.conflict()
        if kind == 'scsi_block':
            if (proof['number'] != resource['graph']['number'] or
                    proof['capacity'] != resource['graph']['sectors'] * 512):
                common.conflict()
        elif (proof['number'] != [resource['block']['major'], resource['block']['minor']]
                or proof['path'] != resource['path']):
            common.conflict()


def secret_result(record, phase, intent, value):
    volumes = [v for v in record['action_receipts']['start']['volumes']
               if v['bdm_uuid'] == intent['bdm_uuid']]
    if len(volumes) != 1 or volumes[0]['crypto'] != intent:
        common.conflict()
    volume = volumes[0]
    if phase.startswith('ordinary_secret_header:'):
        common.exact(value, ('volume', 'header'))
        volume_result(volume, value['volume'], record)
        if volume['nfs_graph'] is not None:
            ordinary_nfs_graph.confirmed(record, volume, dict(resource=value['volume']['evidence'], graph=value['volume']['nfs_graph']))
        proof, resource = value['header'], value['volume']['evidence']
        header_evidence(volume['kind'], intent, proof, resource)
        if proof is not None and proof['source'] != value['volume'][
                'connection_info']['data']['device_path']:
            common.conflict()
        from nova.privsep import ordinary_luks
        if (intent['header_before'] is not None and ordinary_luks.stable_header(proof) !=
                ordinary_luks.stable_header(intent['header_before'])):
            common.conflict()
    elif phase.startswith('ordinary_secret_define:'):
        common.output(record, 'ordinary_secret_header:' + intent['bdm_uuid'])
        if value != dict(secret_uuid=intent['secret_uuid'], usage_id=intent['usage_id'],
                         xml=intent['secret_xml'], outcome='defined'):
            common.conflict()
    elif phase.startswith('ordinary_secret_value:'):
        defined = common.output(record, 'ordinary_secret_define:' + intent['bdm_uuid'])
        if (defined != dict(secret_uuid=intent['secret_uuid'], usage_id=intent['usage_id'],
                            xml=intent['secret_xml'], outcome='defined') or
                value != dict(secret_uuid=intent['secret_uuid'], outcome='native_initialized')):
            common.conflict()
    else:
        common.conflict()


def external_noop(encryption):
    from os_brick import encryptors
    if (not isinstance(encryption, dict) or set(encryption) - {
            'provider', 'control_location', 'encryption_key_id', 'cipher', 'key_size'}):
        common.conflict()
    provider, location = encryption.get('provider'), encryption.get('control_location')
    if ((provider is not None and not isinstance(provider, str)) or
            (location is not None and not isinstance(location, str))):
        common.conflict()
    provider = encryptors.LEGACY_PROVIDER_CLASS_TO_FORMAT_MAP.get(provider, provider)
    if provider == 'luks':
        return False  # Nova's native branch precedes external location selection.
    return (not location or location.lower() != 'front-end' or provider is None
            or provider == 'os_brick.encryptors.nop.NoOpEncryptor')


def crypto_intent(intent, binding):
    if intent.get('mode') == 'external_new':
        from nova.compute import ordinary_crypt
        ordinary_crypt.intent(intent, binding)
        return
    if intent.get('mode') == 'external_noop':
        common.exact(intent, ('mode', 'volume_id', 'connection_info', 'encryption'))
        if (intent['volume_id'] != binding['volume_id'] or
                intent['connection_info'] != binding['connection_info'] or
                not intent['encryption'] or not external_noop(intent['encryption'])):
            common.conflict()
        return
    if intent.get('mode') == 'native_new':
        from nova.compute import volume_secret_contract as secrets
        from os_brick import encryptors
        common.exact(intent, ('mode', 'volume_id', 'bdm_uuid', 'operation_id',
            'connection_info', 'encryption', 'secret_uuid', 'usage_id',
            'secret_xml', 'header_kind', 'header_before'))
        encryption = intent['encryption']
        if (not isinstance(encryption, dict) or set(encryption) - {
                'provider', 'control_location', 'encryption_key_id', 'cipher',
                'key_size'}):
            common.conflict()
        common.uuid(encryption.get('encryption_key_id'))
        provider = encryptors.LEGACY_PROVIDER_CLASS_TO_FORMAT_MAP.get(
            encryption.get('provider'), encryption.get('provider'))
        ci = binding['connection_info']
        if (provider != 'luks' or ci.get('multiattach') or
                intent['connection_info'] != ci or
                intent['volume_id'] != binding['volume_id'] or
                intent['bdm_uuid'] != binding['uuid'] or
                intent['usage_id'] != binding['volume_id'] or
                intent['secret_uuid'] != secrets.secret_uuid(
                    intent['operation_id'], binding['uuid'], binding['volume_id']) or
                intent['secret_xml'] != secrets.secret_xml(
                    intent['secret_uuid'], binding['volume_id']) or
                intent['header_kind'] != native_header_kind(ci)):
            common.conflict()
        return
    if intent.get('mode') == 'external_retained':
        from os_brick import encryptors
        common.exact(intent, ('mode', 'volume_id', 'connection_info', 'evidence',
                              'encryption'))
        if (intent['volume_id'] != binding['volume_id'] or
                intent['connection_info'] != binding['connection_info']):
            common.conflict()
        scsi_evidence(intent['connection_info'], intent['evidence'])
        encryption = intent['encryption']
        if (not isinstance(encryption, dict) or set(encryption) - {
                'provider', 'control_location', 'encryption_key_id', 'cipher',
                'key_size'} or not isinstance(encryption.get('control_location'), str)
                or encryption['control_location'].lower() != 'front-end'):
            common.conflict()
        provider = encryptors.LEGACY_PROVIDER_CLASS_TO_FORMAT_MAP.get(
            encryption.get('provider'), encryption.get('provider'))
        common.uuid(encryption.get('encryption_key_id'))
        graph = intent['evidence']['graph']
        if (provider not in ('luks', 'luks2', 'plain') or graph['kind'] != 'dm' or
                provider != 'plain' and not graph['table']['uuid'].startswith(
                    'CRYPT-LUKS1-' if provider == 'luks' else 'CRYPT-LUKS2-') or
                any(s['kind'] != 'crypt' or encryption.get('cipher') is not None
                    and encryption['cipher'] != s['cipher'] or
                    encryption.get('key_size') is not None and
                    encryption['key_size'] != s['key_size']
                    for s in graph['table']['segments'])):
            common.conflict()
        return
    common.exact(intent, ('mode', 'volume_id', 'secret_uuid', 'usage_id'))
    common.uuid(intent['secret_uuid'])
    if (intent['mode'] != 'native_retained' or
            intent['volume_id'] != binding['volume_id'] or
            intent['usage_id'] != binding['volume_id']):
        common.conflict()


def serial_nodes(root):
    return [node for node in root.find('devices')
            if node.tag in ('serial', 'console') and node.get('type') == 'tcp']


def source_serials(source):
    if source is None:
        return []
    endpoints = []
    for node in serial_nodes(ordinary_xml.parse(source['live_xml'])):
        value = node.find('source')
        if value is not None and value.get('mode') == 'bind':
            endpoint = dict(host=value.get('host'), port=int(value.get('service')))
            common.identity(endpoint['host'])
            if not 0 < endpoint['port'] < 65536:
                common.conflict()
            if endpoint not in endpoints:
                endpoints.append(endpoint)
    return endpoints


def validate_serials(plan, root):
    config = plan['serial_config']
    common.exact(config, ('enabled', 'host', 'range', 'incarnation'))
    common.uuid(config['incarnation'])
    common.identity(config['host'])
    ports = config['range']
    if (type(config['enabled']) is not bool or not isinstance(ports, list) or
            len(ports) != 2 or any(type(p) is not int for p in ports) or
            not 0 < ports[0] < ports[1] <= 65536 or
            not isinstance(plan['serials'], list)):
        common.conflict()
    nodes = serial_nodes(root)
    if len(nodes) != len(plan['serials']) or nodes and not config['enabled']:
        common.conflict()
    for index, (entry, node) in enumerate(zip(plan['serials'], nodes)):
        common.exact(entry, ('slot', 'frontend', 'host', 'range', 'incarnation'))
        expected = dict(slot=str(index), frontend=etree.tostring(node,
            encoding='unicode'), host=config['host'], range=ports,
            incarnation=config['incarnation'])
        source = node.find('source')
        if (entry != expected or source is None or
                dict(source.attrib) != dict(mode='bind', host=config['host'],
                                            service='0')):
            common.conflict()
    if plan['serial_release'] != source_serials(plan['source']):
        common.conflict()


def serial_result(intent, value):
    common.exact(value, ('slot', 'host', 'port', 'incarnation', 'frontend'))
    if (type(value['port']) is not int or
            not intent['range'][0] <= value['port'] < intent['range'][1] or
            any(value[key] != intent[key] for key in (
                'slot', 'host', 'incarnation', 'frontend'))):
        common.conflict()



def external_result(record, phase, intent, value):
    from nova.compute import ordinary_crypt
    action = phase.split(':', 1)[0]
    if action == 'ordinary_crypto_header':
        ordinary_crypt.header_evidence(value, intent['raw_ci'], intent['raw_evidence'],
                                       intent['encryption'], intent['profile'])
        if value != intent['header_before']:
            common.conflict()
        return
    header = common.output(record, 'ordinary_crypto_header:' + intent['bdm_uuid'])
    if header != intent['header_before']:
        common.conflict()
    if action == 'ordinary_crypto_open':
        ordinary_crypt.opened(value, intent)
        return
    opened = common.output(record, 'ordinary_crypto_open:' + intent['bdm_uuid'])
    ordinary_crypt.opened(opened, intent)
    if action == 'ordinary_crypto_unlink':
        if (value != {'state': 'absent'} or intent['link_before'].get('target') != intent['publication']['raw']):
            common.conflict()
    elif action == 'ordinary_crypto_link':
        if intent['link_before'].get('target') == intent['publication']['raw']:
            if common.output(record, 'ordinary_crypto_unlink:' + intent['bdm_uuid']) != {'state': 'absent'}:
                common.conflict()
        ordinary_crypt.link_evidence(value, intent['publication'])
        if value.get('target') != intent['publication']['mapper']:
            common.conflict()
    else:
        common.conflict()
