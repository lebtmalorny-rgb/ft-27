# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Private read-only file CDROM inventory; never media-change authority."""
from nova import exception
from nova.compute import device_mutation_contract as common
from nova.virt.libvirt import ordinary_swap_xml as xml


def inspect(disk):
    driver = xml._single(disk, 'driver', True)
    target = xml._single(disk, 'target', True)
    readonly = xml._single(disk, 'readonly')
    backing = xml._single(disk, 'backingStore')
    if (disk.tag != 'disk' or disk.get('device') != 'cdrom' or disk.get('type') != 'file' or
            driver.get('name') != 'qemu' or driver.get('type') != 'raw' or
            readonly is None or target.get('bus') not in ('ide', 'sata', 'scsi') or
            any(disk.find(tag) is not None for tag in ('encryption', 'mirror', 'dataStore', 'auth')) or
            backing is not None and len(backing)):
        raise exception.DeviceMutationUnsupported()
    if (not target.get('dev') or target.get('tray', 'closed') not in ('open', 'closed') or
            readonly.attrib or len(readonly) or readonly.text and readonly.text.strip() or
            backing is not None and (backing.attrib or backing.text and backing.text.strip())):
        common.conflict()
    source = xml._single(disk, 'source')
    path = None
    if source is not None:
        if source.text and source.text.strip():
            common.conflict()
        if source.attrib or len(source):
            xml._source(disk)
            path = source.get('file')
    return dict(source=path, target=dict(target.attrib, tray=target.get('tray', 'closed')),
                cache=xml._cache(xml._single(driver, 'metadata_cache')))


def require_empty(guest, target):
    """Corroborate a parsed missing path with both original Guest XML views."""
    profiles = []
    for inactive in (True, False):
        root = xml._parse(guest.get_xml_desc(dump_inactive=inactive))
        if root.tag != 'domain' or xml._single(root, 'uuid', True).text != guest.uuid:
            common.conflict()
        xml._indices(root)
        value = inspect(xml._disk(root, target))
        if value['source'] is not None:
            common.conflict()
        profiles.append(value)
    if profiles[0] != profiles[1]:
        common.conflict()
