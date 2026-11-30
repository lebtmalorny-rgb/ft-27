# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Private PVS RBD source corroboration; actual XML remains the baseline."""
import copy

from nova.compute import device_mutation_contract as common
from nova.compute import pvs_resize
from nova.virt.libvirt import config
from nova.virt.libvirt import ordinary_swap_xml as xml
from nova.virt.libvirt.volume import net


def expected(connection, source):
    if connection.get('driver_volume_type') != 'rbd' or source != pvs_resize.source(connection):
        common.conflict()
    # The original producer includes its precise legacy configuration fallback.
    # Snapshot only identity, never fetch the referenced secret or infer it from
    # observed XML. A fresh object prevents previous connection state reuse.
    conf = config.LibvirtConfigGuestDisk()
    net.LibvirtNetVolumeDriver._set_auth_config_rbd(None, conf, connection['data'])
    auth = None
    if conf.auth_secret_type is not None:
        if (conf.auth_secret_type != 'ceph' or not isinstance(conf.auth_username, str) or
                not 0 < len(conf.auth_username) <= 255):
            common.conflict()
        common.uuid(conf.auth_secret_uuid)
        auth = (conf.auth_username, conf.auth_secret_type, conf.auth_secret_uuid)
    elif conf.auth_username is not None or conf.auth_secret_uuid is not None:
        common.conflict()
    return dict(source=copy.deepcopy(source), auth=auth)


def check(root, disk, expected):
    xml._indices(root)
    if disk.get('type') != 'network':
        common.conflict()
    source = xml._single(disk, 'source', True)
    attributes = dict(source.attrib)
    xml._index(attributes.pop('index', None))
    if attributes != expected['source']['attributes']:
        common.conflict()
    auth = disk.findall('auth') + source.findall('auth')
    if len(auth) > 1 or (xml._auth(auth[0]) if auth else None) != expected['auth']:
        common.conflict()
    hosts = []
    for node in source:
        if node.tag == 'auth':
            continue
        if node.tag != 'host' or len(node) or node.text and node.text.strip():
            common.conflict()
        hosts.append(dict(tag='host', attributes=dict(node.attrib)))
    if hosts != expected['source']['children'] or source.text and source.text.strip():
        common.conflict()
