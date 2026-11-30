# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Completed incoming NFS user; this logical reference is never a grant."""
import posixpath
import re

from nova.compute import ceph_directory_contract as directory
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_nfs_swap
from nova.privsep import ordinary_nfs_graph

KIND = 'ordinary_nfs_attach'


def reference(value):
    common.exact(value, ('version', 'kind', 'host', 'instance_uuid', 'bdm_uuid',
        'volume_id', 'attachment_id', 'target', 'serial', 'source', 'export', 'format',
        'bus', 'device', 'readonly'))
    if (type(value['version']) is not int or value['version'] != 1 or value['kind'] != KIND or
            value['format'] not in ('raw', 'qcow2') or value['device'] not in ('disk', 'cdrom') or
            type(value['readonly']) is not bool or value['device'] == 'cdrom' and not value['readonly']):
        common.conflict()
    common.identity(value['host']); common.identity(value['bus'])
    for key in ('instance_uuid', 'bdm_uuid', 'volume_id'):
        common.uuid(value[key])
    if value['attachment_id'] is not None:
        common.uuid(value['attachment_id'])
    if (value['serial'] != value['volume_id'] or not isinstance(value['target'], str) or
            not re.fullmatch(r'/dev/[A-Za-z0-9_.-]{1,128}', value['target'])):
        common.conflict()
    directory.path(value['source'])
    ordinary_nfs_graph.filename(posixpath.basename(value['source']))
    export = value['export']
    if (not isinstance(export, str) or len(export.encode()) >= 4096 or not export.isprintable() or
            not re.fullmatch(r'(?:[A-Za-z0-9_.-]+|\[[A-Za-z0-9_.:%-]+\]):/.*', export)):
        common.conflict()


def source(ref):
    reference(ref)
    return dict(type='file', attributes=dict(file=ref['source']), children=[])


def slot(value):
    common.exact(value, ('reference', 'resource', 'outcome'))
    reference(value['reference'])
    ordinary_nfs_swap.resource(value['resource'], value['reference'])
    if value['outcome'] != 'mounted':
        common.conflict()


def output(record, result):
    from nova.compute import ordinary_scoped_attach
    value = result['ordinary_nfs_mount']; slot(value)
    ref = value['reference']
    # This validator is called while confirmed history itself is validated.
    # Inspect the closed selection, without re-entering the history validator.
    state = record['phases'][common.attach_phase(record)]
    selected = state['local_receipts'][ordinary_scoped_attach.CHECKPOINT]['output']
    ordinary_scoped_attach.marker(state['intent']['arguments'][ordinary_scoped_attach.MARKER])
    ordinary_scoped_attach.validate_selected(record, selected)
    verification = result['verification']
    target = verification['delta']['shape']['target']
    if (selected['protocol'] != 'nfs' or ref['host'] != record['admitted_host'] or
            ref['instance_uuid'] != record['instance_uuid'] or
            any(ref[key] != selected[key] for key in ('bdm_uuid', 'volume_id', 'attachment_id')) or
            ref['target'] != common.attach_device_name(record) or
            ref['device'] != (common.attach_attributes(record)['device_type'] or 'disk') or
            target.get('bus') != ref['bus'] or target.get('dev') != ref['target'][5:] or
            verification['source_hash'] != common.digest(source(ref)) or verification['readonly'] != ref['readonly']):
        common.conflict()


def matches_binding(ref, binding):
    reference(ref)
    ci = binding.get('connection_info')
    if not isinstance(ci, dict) or ci.get('driver_volume_type') != 'nfs':
        return False
    data = ci.get('data')
    return (isinstance(data, dict) and
        all(ref[key] == binding.get(field) for key, field in (
            ('bdm_uuid', 'uuid'), ('instance_uuid', 'instance_uuid'), ('volume_id', 'volume_id'),
            ('attachment_id', 'attachment_id'), ('target', 'device_name'))) and
        ref['device'] == (binding.get('device_type') or 'disk') and
        binding.get('disk_bus') in (None, ref['bus']) and
        ref['readonly'] == common.disk_readonly(binding.get('device_type'), ci) and
        ref['source'] == data.get('device_path') and ref['export'] == data.get('export') and
        ref['format'] == data.get('format', 'raw') and posixpath.basename(ref['source']) == data.get('name'))


def detach_reference(current, selected):
    """Bind a new removal to the original logical user, never its grant."""
    reference(selected)
    if (current.get('resource_kind') != 'ordinary_nfs_bdm' or current.get('version') != 1 or
            current.get('action') != 'umount' or current['host'] != selected['host'] or
            current['instance_uuid'] != selected['instance_uuid'] or
            current['mountpoint'] != posixpath.dirname(selected['source']) or
            not matches_binding(selected, current['binding']) or
            current['connection_info']['data']['device_path'] != selected['source']):
        common.conflict()
