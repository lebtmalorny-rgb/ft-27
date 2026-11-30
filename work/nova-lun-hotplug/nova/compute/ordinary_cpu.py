# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Finite default CPU derivation. Native command text is never authority."""
import copy
import re
import shlex
import uuid

from lxml import etree

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_xml as xml
from nova import exception


def query_uuid(operation):
    common.uuid(operation)
    return str(uuid.uuid5(uuid.UUID(operation), 'ordinary-cpu-default-query'))


def query_xml(operation, selected):
    common.exact(selected, ('emulator', 'arch', 'machine', 'virt_type'))
    if (selected['arch'] != 'x86_64' or selected['virt_type'] != 'kvm' or
            not selected['emulator'].startswith('/') or
            not re.fullmatch(r'[A-Za-z0-9_.+-]+', selected['machine'])):
        common.conflict()
    identifier = query_uuid(operation)
    root = etree.Element('domain', type=selected['virt_type'])
    etree.SubElement(root, 'name').text = 'ordinary-cpu-' + identifier
    etree.SubElement(root, 'uuid').text = identifier
    etree.SubElement(root, 'memory', unit='KiB').text = '65536'
    etree.SubElement(root, 'vcpu').text = '1'
    etree.SubElement(etree.SubElement(root, 'os'), 'type',
        arch=selected['arch'], machine=selected['machine']).text = 'hvm'
    etree.SubElement(etree.SubElement(root, 'devices'), 'emulator').text = selected['emulator']
    return etree.tostring(root, encoding='unicode')


def parse_native(value, capabilities, selected):
    if not isinstance(value, str) or len(value) > 1024 * 1024:
        common.conflict()
    try:
        arguments = shlex.split(value, posix=True)
    except (ValueError, TypeError):
        raise exception.DeviceMutationConflict() from None
    positions = [i for i, arg in enumerate(arguments) if arg == '-cpu']
    if (len(positions) != 1 or positions[0] + 1 >= len(arguments) or
            any(arg.startswith('-cpu=') for arg in arguments)):
        common.conflict()
    pieces = arguments[positions[0] + 1].split(',')
    model, properties = pieces[0], {}
    for piece in pieces[1:]:
        key, separator, value = piece.partition('=')
        if (not separator or key in properties or model != 'host' or
                key != 'migratable' or value not in ('on', 'off')):
            common.conflict()
        properties[key] = value
    result = dict(mode='host-passthrough' if model == 'host' else 'custom',
                  model=model, properties=properties)
    model_evidence(result, capabilities, selected)
    return result


def validate_query(value, operation, selected):
    root = xml.parse(value)
    identifier = query_uuid(operation)
    rules = {
        '.': ('domain', {'type': selected['virt_type']}, None,
              ['name', 'uuid', 'memory', 'vcpu', 'os', 'devices']),
        'name': ('name', {}, 'ordinary-cpu-' + identifier, []),
        'uuid': ('uuid', {}, identifier, []),
        'memory': ('memory', {'unit': 'KiB'}, '65536', []),
        'vcpu': ('vcpu', {}, '1', []),
        'os': ('os', {}, None, ['type']),
        'os/type': ('type', {'arch': selected['arch'], 'machine': selected['machine']}, 'hvm', []),
        'devices': ('devices', {}, None, ['emulator']),
        'devices/emulator': ('emulator', {}, selected['emulator'], []),
    }
    for path, expected in rules.items():
        node = root if path == '.' else root.find(path)
        if (node is None or node.nsmap or node.tail or
                (node.tag, dict(node.attrib), node.text, [c.tag for c in node]) != expected):
            common.conflict()


def model_evidence(value, capabilities, selected):
    common.exact(value, ('mode', 'model', 'properties'))
    mode = xml.capability_mode(capabilities, selected, value['mode'])
    if value['mode'] == 'custom':
        if (value['properties'] or not isinstance(value['model'], str) or
                value['model'] not in [n.text for n in mode.findall('model')]):
            common.conflict()
    elif value['mode'] == 'host-passthrough':
        if (value['model'] != 'host' or not isinstance(value['properties'], dict) or
                set(value['properties']) - {'migratable'} or
                any(v not in ('on', 'off') for v in value['properties'].values())):
            common.conflict()
        allowed = [n.text for n in mode.findall(
            "./enum[@name='hostPassthroughMigratable']/value")]
        if any(v not in allowed for v in value['properties'].values()):
            common.conflict()
    else:
        common.conflict()


def original_cpu(source, selected):
    if source is None or xml.selected(source['config_xml']) != selected:
        return None
    cpu = xml.requested_cpu(source['config_xml'])
    if cpu is None or cpu.get('mode', 'custom') not in ('custom', 'host-passthrough'):
        return None
    return etree.tostring(cpu, encoding='unicode')


def project(value):
    if value['source'] == 'original':
        base = xml.parse(value['original_cpu'])
    elif value['source'] == 'query':
        model = value['default']
        base = etree.Element('cpu', mode=model['mode'], check='none')
        if model['mode'] == 'custom':
            base.set('match', 'exact')
            etree.SubElement(base, 'model', fallback='forbid').text = model['model']
        else:
            base.attrib.update(model['properties'])
    else:
        common.conflict()
    if value['requested'] is None:
        return base
    requested = xml.parse(value['requested'])
    if (requested.tag != 'cpu' or requested.get('mode', 'custom') != 'custom' or
            requested.find('model') is not None):
        common.conflict()
    for key, item in requested.attrib.items():
        if key == 'mode':
            continue
        if key == 'match' and base.get('mode') == 'host-passthrough':
            if item != 'exact':
                common.conflict()
            continue  # Source-qualified omission outside custom mode.
        base.set(key, item)
    xml.feature_map(requested)
    for node in requested:
        if node.tag == 'feature':
            for old in base.findall('feature'):
                if old.get('name') == node.get('name'):
                    base.remove(old)
        else:
            for old in base.findall(node.tag):
                base.remove(old)
        base.append(copy.deepcopy(node))
    xml.feature_map(base)
    return base


def realize(frontend, value):
    root = xml.parse(frontend)
    original = root.find('cpu')
    if original is not None:
        root.replace(original, project(value))
    else:
        root.insert(list(root).index(root.find('os')), project(value))
    return etree.tostring(root, encoding='unicode')


def validate(record, plan):
    value = plan['cpu_default']
    if value is None:
        if xml.requested_cpu(plan['frontend']) is None:
            common.conflict()
        return
    common.exact(value, ('source', 'requested', 'selected', 'query_uuid',
                         'default', 'original_cpu'))
    if (value['selected'] != xml.selected(plan['frontend']) or
            value['query_uuid'] != query_uuid(record['id'])):
        common.conflict()
    if value['source'] == 'original':
        if (value['default'] is not None or value['original_cpu'] is None or
                value['original_cpu'] != original_cpu(plan['source'], value['selected'])):
            common.conflict()
    elif value['source'] == 'query':
        if value['original_cpu'] is not None:
            common.conflict()
        model_evidence(value['default'], plan['cpu']['capabilities'], value['selected'])
    else:
        common.conflict()
    actual = xml.parse(plan['frontend']).find('cpu')
    if actual is None or xml._cpu_canonical(actual) != xml._cpu_canonical(project(value)):
        common.conflict()
