# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Public logical NFS swap reference, not a replay or mount-generation grant."""
import posixpath
import re

from nova.compute import ceph_directory_contract as directory
from nova.compute import device_mutation_contract as common
from nova.privsep import ordinary_nfs_graph


def reference(value):
    common.exact(value, ('version', 'kind', 'host', 'instance_uuid', 'bdm_uuid',
        'volume_id', 'attachment_id', 'target', 'serial', 'source', 'export', 'format'))
    if (type(value['version']) is not int or value['version'] != 1 or
            value['kind'] != 'ordinary_nfs_swap' or value['format'] not in ('raw', 'qcow2')):
        common.conflict()
    common.identity(value['host'])
    for name in ('instance_uuid', 'bdm_uuid', 'volume_id'):
        common.uuid(value[name])
    if value['attachment_id'] is not None:
        common.uuid(value['attachment_id'])
    if not isinstance(value['target'], str) or not re.fullmatch(r'/dev/[A-Za-z0-9_.-]{1,128}', value['target']):
        common.conflict()
    directory.path(value['source'])
    ordinary_nfs_graph.filename(posixpath.basename(value['source']))
    serial = value['serial']
    if serial is not None and (not isinstance(serial, str) or not serial or
                              not serial.isprintable() or len(serial.encode()) > 1024):
        common.conflict()
    export = value['export']
    if (not isinstance(export, str) or len(export.encode()) >= 4096 or not export.isprintable() or
            not re.fullmatch(r'(?:[A-Za-z0-9_.-]+|\[[A-Za-z0-9_.:%-]+\]):/.*', export)):
        common.conflict()


def resource(value, ref):
    common.exact(value, ('mount', 'file'))
    mount, file = value['mount'], value['file']
    common.exact(mount, ('id', 'parent', 'device', 'root', 'mountpoint', 'fstype', 'export'))
    common.exact(file, ('dev', 'ino', 'mount_id'))
    for name in ('dev', 'ino', 'mount_id'):
        if type(file[name]) is not int or not 0 <= file[name] < 2**64:
            common.conflict()
    if not file['ino'] or not file['mount_id']:
        common.conflict()
    if (type(mount['id']) is not int or mount['id'] != file['mount_id'] or
            type(mount['parent']) is not int or not 0 <= mount['parent'] < 2**64 or
            not isinstance(mount['device'], list) or len(mount['device']) != 2 or
            any(type(number) is not int or not 0 <= number < 2**32 for number in mount['device']) or
            mount['mountpoint'] != posixpath.dirname(ref['source']) or
            mount['fstype'] not in ('nfs', 'nfs4') or mount['export'] != ref['export']):
        common.conflict()
    directory.path(mount['mountpoint']); directory.path(mount['root'])


def output(record, value):
    """Correlate this new wrapper; the caller validates existing base output."""
    nfs = value['nfs']
    common.exact(nfs, ('version', 'old', 'new'))
    if (type(nfs['version']) is not int or nfs['version'] != 1 or
            value['disposition'] != 'swapped' or 'nfs' not in (value['old_protocol'], value['new_protocol'])):
        common.conflict()
    request = record['request']; consumer = request['consumer']; args = request['arguments']
    old_attachment = record['action_receipts']['ordinary_nvme_swap']['old_attachment_id']
    for side in ('old', 'new'):
        slot = nfs[side]
        if value[side + '_protocol'] != 'nfs':
            if slot is not None:
                common.conflict()
            continue
        common.exact(slot, ('reference', 'resource', 'outcome'))
        ref = slot['reference']; reference(ref); resource(slot['resource'], ref)
        volume = consumer['old_volume_id'] if side == 'old' else value['save_volume_id']
        attachment = old_attachment if side == 'old' or args['new_attachment_id'] is None else args['new_attachment_id']
        if (ref['host'] != record['admitted_host'] or ref['instance_uuid'] != consumer['instance_uuid'] or
                ref['bdm_uuid'] != consumer['bdm_uuid'] or ref['volume_id'] != volume or
                ref['attachment_id'] != attachment or ref['target'] != args['mountpoint'] or
                slot['outcome'] not in (('retained', 'unmounted') if side == 'old' else ('mounted',))):
            common.conflict()


def matches_binding(ref, binding):
    """Current public BDM correlation only; fresh Guest/graph is separate."""
    reference(ref)
    ci = binding.get('connection_info')
    if not isinstance(ci, dict) or ci.get('driver_volume_type') != 'nfs':
        return False
    data = ci.get('data')
    return (isinstance(data, dict) and
        all(ref[key] == binding.get(field) for key, field in (
            ('bdm_uuid', 'uuid'), ('instance_uuid', 'instance_uuid'), ('volume_id', 'volume_id'),
            ('attachment_id', 'attachment_id'), ('target', 'device_name'))) and
        ref['source'] == data.get('device_path') and ref['export'] == data.get('export') and
        ref['format'] == data.get('format', 'raw') and posixpath.basename(ref['source']) == data.get('name'))


def detach_reference(current, selected):
    """Exact logical relation; no key alias, historical IDs or native grant."""
    reference(selected)
    if (current.get('resource_kind') != 'ordinary_nfs_bdm' or current.get('version') != 1 or
            current.get('action') != 'umount' or current['host'] != selected['host'] or
            current['instance_uuid'] != selected['instance_uuid'] or
            current['mountpoint'] != posixpath.dirname(selected['source']) or
            not matches_binding(selected, current['binding']) or
            current['connection_info']['data']['device_path'] != selected['source']):
        common.conflict()
