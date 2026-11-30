# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Finite NFS resource slots and explicit backing XML for ordinary lifecycle."""
import posixpath

from lxml import etree

from nova.compute import device_mutation_contract as common
from nova.privsep import ordinary_nfs_graph as native


def top_header(graph):
    """Already validated pinned graph projection; no second pathname open."""
    node = graph['nodes'][0]
    if graph['encrypted'] is not True or node['header'] is None:
        common.conflict()
    result = dict(kind='file', source=graph['source'],
        path=posixpath.join(graph['directory']['resolved'], node['name']),
        identity=dict(dev=node['file']['dev'], ino=node['file']['ino'], rdev=0),
        number=None, header=node['header'])
    if node['format'] == 'qcow2':
        result.update(format='qcow2', physical_size=node['physical_size'],
                      container=node['container'], dirty=node['dirty'])
    else:
        result['capacity'] = node['physical_size']
    return result


def policy(volume):
    crypto = volume['crypto']
    encrypted = crypto is not None and crypto['mode'] in ('native_new', 'native_retained')
    return dict(version=1, source=volume['connection_info']['data']['device_path'],
                format=volume['connection_info']['data'].get('format', 'raw'),
                encrypted=encrypted, secret_uuid=crypto['secret_uuid'] if encrypted else None,
                encryption=crypto['encryption'] if encrypted and crypto['mode'] == 'native_new' else {})


def intent(volume):
    value = volume['nfs_graph']
    if volume['kind'] != 'nfs_file':
        if value is not None:
            common.conflict()
        return
    common.exact(value, ('version', 'source', 'format', 'encrypted', 'secret_uuid', 'encryption', 'before'))
    if {k: v for k, v in value.items() if k != 'before'} != policy(volume):
        common.conflict()
    if value['before'] is None:
        if volume['evidence'] is not None:
            common.conflict()
    else:
        evidence(volume, value['before'], volume['evidence'])


def evidence(volume, graph, resource):
    p = policy(volume)
    native.validate(graph, p['source'], p['format'], p['encrypted'], p['encryption'])
    if (resource is None or resource['path'] != graph['source'] or
            resource['file'] != {k: graph['nodes'][0]['file'][k] for k in ('dev', 'ino')} or
            resource['mount']['mountpoint'] != graph['directory']['path'] or
            resource['mount'] != {k: graph['mount'][k] for k in ('mountpoint', 'fstype', 'export')}):
        common.conflict()
    before = volume['nfs_graph']['before']
    if before is not None and native.stable(before) != native.stable(graph):
        common.conflict()


def backing(volume, graph):
    """Only a validated finite graph can fill this single deferred XML slot."""
    p = policy(volume)
    native.validate(graph, p['source'], p['format'], p['encrypted'], p['encryption'])
    root = current = etree.Element('backingStore')
    for node in graph['nodes'][1:]:
        current.set('type', 'file')
        etree.SubElement(current, 'format', type=node['format'])
        source = etree.SubElement(current, 'source', file=posixpath.join(
            graph['directory']['path'], node['name']))
        if p['encrypted']:
            encryption = etree.SubElement(source, 'encryption', format='luks', engine='qemu')
            etree.SubElement(encryption, 'secret', type='passphrase', uuid=p['secret_uuid'])
        current = etree.SubElement(current, 'backingStore')
    return root


def source(volume, graph, original):
    """Explicit source nodes corroborate; omitted detected nodes are not denial."""
    if original is None:
        return
    target = etree.fromstring(volume['xml'].encode()).find('target').get('dev')
    expected = backing(volume, graph)
    for xml in (original['config_xml'], original['live_xml']):
        disks = [d for d in etree.fromstring(xml.encode()).findall('./devices/disk')
                 if d.find('target') is not None and d.find('target').get('dev') == target]
        if len(disks) > 1:
            common.conflict()
        if not disks:
            continue
        node = disks[0].find('backingStore')
        if node is None:
            continue
        current = expected
        for depth in range(native.MAX_DEPTH):
            if node is None:
                # Partial explicit backing specification leaves the remainder
                # to discovery; every explicit node was still corroborated.
                break
            attrs = dict(node.attrib)
            index = attrs.pop('index', None)
            if index is not None and (not index.isdecimal() or int(index) < 1):
                common.conflict()
            if attrs != dict(current.attrib):
                common.conflict()
            for child in node:
                if child.tag == 'backingStore':
                    continue
                matches = current.findall(child.tag)
                if len(matches) != 1 or etree.tostring(child, method='c14n') != etree.tostring(matches[0], method='c14n'):
                    common.conflict()
            if len(node.findall('backingStore')) > 1:
                common.conflict()
            next_node = node.find('backingStore')
            next_current = current.find('backingStore')
            if next_node is not None and next_current is None:
                common.conflict()
            node, current = next_node, next_current
        if node is not None:
            common.conflict()


def result(record, volume, value):
    common.exact(value, ('resource', 'graph'))
    from nova.compute import ordinary_power_contract
    # Reuse the exact mount/file identity contract, without generating XML.
    resource = value['resource']
    common.exact(resource, ('mount', 'path', 'file'))
    if not ordinary_power_contract.nfs_matches(volume['mount'], resource['mount']):
        common.conflict()
    if volume['evidence'] is not None and resource != volume['evidence']:
        common.conflict()
    evidence(volume, value['graph'], resource)
    source(volume, value['graph'], record['action_receipts']['start']['source'])


def confirmed(record, volume, value):
    result(record, volume, value)
    prior = common.output(record, 'ordinary_nfs_graph:' + volume['bdm_uuid'])
    result(record, volume, prior)
    if (prior['resource'] != value['resource'] or
            native.stable(prior['graph']) != native.stable(value['graph'])):
        common.conflict()
