# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Forward-sealed PMEM retention; no historical identity or erase authority."""
import json
import os

from lxml import etree
import os_resource_classes as orc

from nova.compute import device_mutation_contract as common
from nova.privsep import ordinary_pmem as native

def _object(value, name, versions=('1.0',)):
    if (not isinstance(value, dict) or set(value) - {
            'nova_object.name', 'nova_object.namespace', 'nova_object.version',
            'nova_object.data', 'nova_object.changes'} or
            value.get('nova_object.name') != name or
            value.get('nova_object.namespace') != 'nova' or
            value.get('nova_object.version') not in versions or
            not isinstance(value.get('nova_object.data'), dict)):
        common.conflict()
    return value['nova_object.data']


def resources(value):
    if value is None:
        return []
    data = _object(value, 'ResourceList')
    common.exact(data, ('objects',))
    if not isinstance(data['objects'], list) or len(data['objects']) > 1024:
        common.conflict()
    result = []
    for resource in data['objects']:
        entry = _object(resource, 'Resource')
        if (set(entry) - {'provider_uuid', 'resource_class', 'identifier', 'metadata'}
                or {'provider_uuid', 'resource_class', 'identifier'} - set(entry)):
            common.conflict()
        common.uuid(entry['provider_uuid'])
        common.identity(entry['identifier'])
        common.identity(entry['resource_class'])
        metadata = entry.get('metadata')
        if metadata is not None:
            name = metadata.get('nova_object.name') if isinstance(metadata, dict) else None
            if name not in ('ResourceMetadata', 'LibvirtVPMEMDevice'):
                common.conflict()
            fields = _object(metadata, name)
            common.exact(fields, () if name == 'ResourceMetadata' else
                         ('label', 'name', 'size', 'devpath', 'align'))
            if name == 'LibvirtVPMEMDevice':
                if (fields['name'] != entry['identifier'] or
                        not entry['resource_class'].startswith('CUSTOM_PMEM_NAMESPACE_') or
                        any(type(fields[key]) is not int or fields[key] <= 0
                            for key in ('size', 'align'))):
                    common.conflict()
                for key in ('label', 'name', 'devpath'):
                    common.identity(fields[key])
        result.append(entry)
    keys = [(entry['provider_uuid'], entry['identifier']) for entry in result]
    if len(keys) != len(set(keys)):
        common.conflict()
    return result



def metadata(binding):
    return binding['metadata']


def selected(ownership):
    if ownership is None:
        return []
    if not isinstance(ownership.get('resources'), str):
        common.conflict()
    return [dict(entry, metadata=entry['metadata']['nova_object.data'])
            for entry in resources(json.loads(ownership['resources']))
            if entry.get('metadata', {}).get('nova_object.name') == 'LibvirtVPMEMDevice']


def configuration(lines, binding):
    if not isinstance(lines, list) or len(lines) > 1024:
        common.conflict()
    seen = {}
    for line in lines:
        if not isinstance(line, str) or ':' not in line:
            common.conflict()
        label, names = line.split(':', 1)
        for name in names.split('|'):
            if not name or name in seen:
                common.conflict()
            seen[name] = label
    meta = metadata(binding)
    if (seen.get(meta['name']) != meta['label'] or binding['resource_class'] !=
            orc.normalize_name('PMEM_NAMESPACE_' + meta['label'])):
        common.conflict()


def _bytes(node):
    if node is None or not node.text or not node.text.isdecimal():
        common.conflict()
    factors = {None: 1024, 'KiB': 1024, 'kib': 1024, 'k': 1024,
               'bytes': 1, 'b': 1, 'MiB': 1024 ** 2, 'GiB': 1024 ** 3}
    if node.get('unit') not in factors:
        common.conflict()
    return int(node.text) * factors[node.get('unit')]


def memory_identity(node):
    if (node.get('model') != 'nvdimm' or node.get('access') != 'shared' or
            node.find('./source/pmem') is None):
        common.conflict()
    return dict(path=node.findtext('./source/path'),
        size=_bytes(node.find('./target/size')),
        align=_bytes(node.find('./source/alignsize')),
        label=_bytes(node.find('./target/label/size')), node=node.findtext('./target/node'))


def validate(record, plan, root):
    entries = plan['pmem']
    ownership = record['action_receipts']['ordinary_inputs']['pmem_ownership']
    bindings = selected(ownership)
    if (not isinstance(entries, list) or len(entries) != len(bindings) or
            len(entries) > 1024):
        common.conflict()
    current = root.findall('./devices/memory')
    if len(current) != len(entries):
        common.conflict()
    if ownership is not None:
        common.exact(ownership, ('node', 'resources'))
        common.exact(ownership['node'], ('uuid', 'host', 'node'))
        source = record['action_receipts']['local_power']['source']
        if (ownership['resources'] != record['action_receipts'][
                'ordinary_inputs']['extra']['resources'] or
                ownership['node']['host'] != source['host'] or
                ownership['node']['node'] != source['node']):
            common.conflict()
    seen = []
    for index, (entry, node) in enumerate(zip(entries, current)):
        common.exact(entry, ('slot', 'binding', 'configuration', 'proof'))
        binding = entry['binding']
        if (entry['slot'] != str(index) or binding not in bindings or binding in seen or
                binding['provider_uuid'] != ownership['node']['uuid']):
            common.conflict()
        seen.append(binding)
        configuration(entry['configuration'], binding)
        meta = metadata(binding)
        native.validate_observation(entry['proof'], meta)
        if memory_identity(node) != dict(path=meta['devpath'], size=meta['size'],
                align=meta['align'], label=2 * 1024 ** 2, node='0'):
            common.conflict()
    if plan['source'] is not None:
        for key in ('config_xml', 'live_xml'):
            previous = etree.fromstring(plan['source'][key].encode()).findall('./devices/memory')
            if [memory_identity(node) for node in previous] != [memory_identity(node) for node in current]:
                common.conflict()
