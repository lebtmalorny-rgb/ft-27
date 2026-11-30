# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Private libvirt10 swap proof; no XML, auth or hashes enter the journal."""
import copy
import posixpath
import re

from lxml import etree

from nova.compute import device_mutation_contract as common
from nova import exception


def _parse(xml):
    if not isinstance(xml, str) or not 0 < len(xml.encode()) <= 2 ** 21 or '<!' in xml:
        common.conflict()
    try:
        return etree.fromstring(xml.encode(), etree.XMLParser(resolve_entities=False,
            no_network=True, remove_blank_text=True))
    except (ValueError, etree.XMLSyntaxError):
        common.conflict()


def _single(parent, name, required=False):
    values = parent.findall(name)
    if len(values) > 1 or required and len(values) != 1:
        common.conflict()
    return values[0] if values else None


def _index(value):
    if value is None:
        return None
    if not re.fullmatch('[1-9][0-9]{0,9}', value) or int(value) > 0xffffffff:
        common.conflict()
    return int(value)


def _indices(root):
    seen = set()
    for node in root.xpath('.//source[@index] | .//backingStore[@index]'):
        if node.tag == 'source' and node.getparent().tag not in ('disk', 'mirror'):
            common.conflict()
        value = _index(node.get('index'))
        if value in seen:
            common.conflict()
        seen.add(value)


def _auth(node):
    if node is None:
        return None
    if set(node.attrib) != {'username'} or not 0 < len(node.get('username')) <= 255:
        common.conflict()
    secret = _single(node, 'secret', True)
    if (len(node) != 1 or set(secret.attrib) != {'type', 'uuid'} or
            secret.get('type') != 'ceph' or len(secret)):
        common.conflict()
    common.uuid(secret.get('uuid'))
    if (node.text and node.text.strip()) or (secret.text and secret.text.strip()):
        common.conflict()
    return (node.get('username'), secret.get('type'), secret.get('uuid'))


def _cache(node):
    if node is None:
        return None
    size = _single(node, 'max_size', True)
    if (node.attrib or len(node) != 1 or set(size.attrib) != {'unit'} or
            size.get('unit') != 'bytes' or len(size) or
            not re.fullmatch('[1-9][0-9]{0,19}', size.text or '') or int(size.text) > 2 ** 64 - 1):
        common.conflict()
    return int(size.text)


def _source(container, depth=0):
    if depth > 200:
        common.conflict()
    kind = container.get('type')
    node = _single(container, 'source', True)
    attributes = dict(node.attrib)
    index = _index(attributes.pop('index', None))
    if depth:
        if index is not None:
            common.conflict()
        index = _index(container.get('index'))
    if kind in ('block', 'file'):
        key = 'dev' if kind == 'block' else 'file'
        if set(attributes) != {key}:
            common.conflict()
        path = attributes[key]
        if not path.startswith('/') or posixpath.normpath(path) != path or '\x00' in path:
            common.conflict()
    elif kind == 'network':
        if set(attributes) != {'protocol', 'name'} or attributes['protocol'] != 'rbd' or not attributes['name']:
            common.conflict()
    else:
        common.conflict()
    auth_nodes = container.findall('auth') + node.findall('auth')
    if len(auth_nodes) > 1 or auth_nodes and kind != 'network':
        common.conflict()
    auth = _auth(auth_nodes[0]) if auth_nodes else None
    hosts = []
    for child in node:
        if child.tag == 'auth':
            continue
        if (kind != 'network' or child.tag != 'host' or len(child) or
                set(child.attrib) - {'name', 'port', 'transport'} or not child.get('name') or
                child.get('transport') not in (None, 'tcp', 'rdma') or
                child.get('port') is not None and (not child.get('port').isdigit() or
                    not 0 < int(child.get('port')) <= 65535)):
            common.conflict()
        hosts.append(tuple(sorted(child.attrib.items())))
    if node.text and node.text.strip():
        common.conflict()
    if container.tag == 'disk':
        driver = _single(container, 'driver', True)
        fmt, cache = driver.get('type'), _cache(_single(driver, 'metadata_cache'))
    else:
        format_node = _single(container, 'format', True)
        if (set(format_node.attrib) != {'type'} or
                any(child.tag != 'metadata_cache' for child in format_node)):
            common.conflict()
        fmt, cache = format_node.get('type'), _cache(_single(format_node, 'metadata_cache'))
    if fmt not in ('raw', 'qcow2'):
        common.conflict()
    backing = _single(container, 'backingStore')
    next_source, next_indices = None, []
    if backing is not None:
        if not len(backing):
            if backing.attrib or backing.text and backing.text.strip():
                common.conflict()
        else:
            if (set(backing.attrib) - {'type', 'index'} or
                    any(child.tag not in ('format', 'source', 'backingStore') for child in backing)):
                common.conflict()
            next_source, next_indices = _source(backing, depth + 1)
    semantic = (kind, tuple(sorted(attributes.items())), tuple(hosts), auth, fmt, cache, next_source)
    return semantic, [(depth, index)] + next_indices


def _disk(root, target):
    found = [disk for disk in root.findall('./devices/disk') if
             disk.find('target') is not None and disk.find('target').get('dev') == target]
    if len(found) != 1:
        common.conflict()
    return found[0]


def _frontend(root, target):
    root = copy.deepcopy(root)
    disk = _disk(root, target)
    disk.attrib.pop('type', None)
    for tag in ('source', 'auth', 'backingStore', 'mirror'):
        for node in disk.findall(tag):
            disk.remove(node)
    driver = _single(disk, 'driver', True)
    driver.attrib.pop('type', None)
    for node in driver.findall('metadata_cache'):
        driver.remove(node)
    return etree.tostring(root, method='c14n')


def _nfs_disk(disk, graph, destination=False):
    """Corroborate explicit prefixes before filling omitted private suffixes.

    The graph comes from the fixed owned observer, not driver get_config or
    inferred XML. An explicit empty backingStore is a terminal assertion.
    Nothing in this projection mutates observed XML or grants mount authority.
    """
    from nova.privsep import ordinary_nfs_graph
    selected = _single(disk, 'source', True)
    driver = _single(disk, 'driver', True)
    if disk.get('type') != 'file':
        common.conflict()
    ordinary_nfs_graph.validate(graph, selected.get('file'), driver.get('type'), False, {})
    if destination and len(graph['nodes']) != 1:
        # Fixed REUSE_EXT|TRANSIENT_JOB is a full copy, never SHALLOW.
        raise exception.DeviceMutationUnsupported()
    expected = current = etree.Element('backingStore')
    for item in graph['nodes'][1:]:
        current.set('type', 'file')
        etree.SubElement(current, 'format', type=item['format'])
        etree.SubElement(current, 'source', file=posixpath.join(
            graph['directory']['path'], item['name']))
        current = etree.SubElement(current, 'backingStore')
    actual, current = _single(disk, 'backingStore'), expected
    while actual is not None:
        if current is None:
            common.conflict()
        attributes = dict(actual.attrib)
        _index(attributes.pop('index', None))
        if attributes != dict(current.attrib) or actual.text and actual.text.strip():
            common.conflict()
        if len(actual) == 0:
            if len(current):
                common.conflict()
            break
        if (not len(current) or
                any(child.tag not in ('format', 'source', 'backingStore') for child in actual)):
            common.conflict()
        for name in ('format', 'source'):
            child = _single(actual, name, True)
            if etree.tostring(child, method='c14n') != etree.tostring(current.find(name), method='c14n'):
                common.conflict()
        actual, current = _single(actual, 'backingStore'), current.find('backingStore')
    result = copy.deepcopy(disk)
    # Preserve already observed indices on the explicit prefix; only an omitted
    # suffix gets graph-derived nodes without fabricated runtime indices.
    actual, current = _single(result, 'backingStore'), expected
    parent = result
    while actual is not None:
        parent = actual
        actual, current = _single(actual, 'backingStore'), current.find('backingStore')
    if current is not None:
        parent.append(copy.deepcopy(current))
    return result


class Proof:
    def __init__(self, instance_uuid, target, observations, old_config, new_config,
                 *, old_nfs=None, new_nfs=None):
        if set(observations) != {'live', 'config'}:
            common.conflict()
        self.target, self.frontends, self.mirror_indices = target, {}, None
        self.old_indices = {}
        self.raw_before = copy.deepcopy(observations)
        self.old_nfs = copy.deepcopy(old_nfs)
        old_root, new_root = _parse(old_config), _parse(new_config)
        if old_nfs is not None:
            old_root = _nfs_disk(old_root, old_nfs)
        if new_nfs is not None:
            new_root = _nfs_disk(new_root, new_nfs, destination=True)
        self.old, unused = _source(old_root)
        self.new, unused = _source(new_root)
        def mode(disk):
            selected = _single(disk, 'target', True)
            return (disk.get('device'), selected.get('dev'), selected.get('bus'),
                    disk.find('readonly') is not None, disk.find('shareable') is not None)
        old_mode = mode(old_root)
        if mode(new_root) != old_mode:
            common.conflict()
        serials = []
        for scope, xml in observations.items():
            root = _parse(xml)
            _indices(root)
            disk = _disk(root, target)
            if (root.tag != 'domain' or root.findtext('uuid') != instance_uuid or
                    disk.find('mirror') is not None or self._old_source(disk)[0] != self.old or mode(disk) != old_mode):
                common.conflict()
            serial_node = _single(disk, 'serial')
            serial = serial_node.text if serial_node is not None else None
            if serial_node is not None and (not isinstance(serial, str) or not serial or
                    not serial.isprintable() or len(serial.encode()) > 1024):
                common.conflict()
            if serial is not None and [node for node in root.findall('./devices/disk')
                    if node.findtext('serial') == serial] != [disk]:
                common.conflict()
            serials.append(serial)
            self.old_indices[scope] = self._old_source(disk)[1]
            self.frontends[scope] = _frontend(root, target)
        if serials[0] != serials[1]:
            common.conflict()
        self.serial = serials[0]

    def _old_source(self, disk):
        return _source(_nfs_disk(disk, self.old_nfs) if self.old_nfs is not None else disk)

    def ready(self, xml, status):
        if (status is None or status.job != 2 or type(status.cur) is not int or
                type(status.end) is not int or status.cur < 0 or status.end < status.cur):
            common.conflict()
        root = _parse(xml)
        _indices(root)
        disk = _disk(root, self.target)
        mirror = _single(disk, 'mirror', True)
        allowed = {'type', 'job', 'ready'}
        if mirror.get('type') == 'file':
            allowed |= {'file', 'format'}
            if mirror.get('file') != dict(self.new[1]).get('file') or mirror.get('format') != self.new[4]:
                common.conflict()
        if (set(mirror.attrib) - allowed or mirror.get('job') != 'copy' or
                mirror.get('ready') not in (None, 'yes', 'no') or
                any(child.tag not in ('format', 'source', 'backingStore') for child in mirror) or
                _frontend(root, self.target) != self.frontends['live']):
            common.conflict()
        source, indices = _source(mirror)
        if (source != self.new or self._old_source(disk) != (self.old, self.old_indices['live']) or
                self.mirror_indices is not None and self.mirror_indices != indices):
            common.conflict()
        self.mirror_indices = indices
        return status.cur == status.end and bool(status.end) and mirror.get('ready') == 'yes'

    def verify(self, observations):
        if not observations or set(observations) - {'live', 'config'} or self.mirror_indices is None:
            common.conflict()
        for scope, xml in observations.items():
            root = _parse(xml)
            _indices(root)
            disk = _disk(root, self.target)
            source, indices = _source(disk)
            if (disk.find('mirror') is not None or source != self.new or
                    _frontend(root, self.target) != self.frontends[scope]):
                common.conflict()
            expected = dict(self.mirror_indices)
            if scope == 'live':
                if indices != self.mirror_indices:
                    common.conflict()
            elif any(value is not None and expected.get(depth) != value for depth, value in indices):
                common.conflict()
        return True
