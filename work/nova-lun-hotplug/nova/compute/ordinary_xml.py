# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Finite ordinary domain XML semantics; unspecified fields remain exact."""
import copy
import re

from lxml import etree

from nova.compute import device_mutation_contract as common


def parse(xml):
    return etree.fromstring(xml.encode(), etree.XMLParser(
        remove_blank_text=True, resolve_entities=False, no_network=True))


def identity(xml, instance_uuid, live_id=None):
    root = parse(xml)
    if (root.tag != 'domain' or root.findtext('uuid') != instance_uuid or
            root.get('id') != (str(live_id) if live_id is not None else None)):
        common.conflict()
    if live_id is not None and (type(live_id) is not int or live_id < 0):
        common.conflict()


def selected(xml):
    root = parse(xml)
    os_type = root.find('./os/type')
    value = dict(emulator=root.findtext('./devices/emulator'),
                 arch=os_type.get('arch'), machine=os_type.get('machine'),
                 virt_type=root.get('type'))
    if (any(not isinstance(item, str) or not item for item in value.values()) or
            value['arch'] != 'x86_64' or value['virt_type'] != 'kvm'):
        common.conflict()
    return value


def capability_mode(xml, selection, mode):
    caps = parse(xml)
    if (caps.tag != 'domainCapabilities' or
            any(caps.findtext(name) != selection[key] for name, key in (
                ('path', 'emulator'), ('arch', 'arch'), ('machine', 'machine'),
                ('domain', 'virt_type')))):
        common.conflict()
    modes = [node for node in caps.findall('./cpu/mode')
             if node.get('name') == mode]
    if len(modes) != 1 or modes[0].get('supported') != 'yes':
        common.conflict()
    return modes[0]


def host_cpu(xml, selection):
    mode = capability_mode(xml, selection, 'host-model')
    if (mode.find('model') is None or
            mode.find('model').get('fallback') != 'forbid'):
        common.conflict()
    cpu = etree.Element('cpu', mode='custom', match='exact')
    for child in mode:
        cpu.append(copy.deepcopy(child))
    return cpu


def requested_cpu(frontend):
    cpu = parse(frontend).find('cpu')
    if cpu is None or (cpu.get('mode', 'custom') == 'custom' and
                       cpu.find('model') is None):
        return None
    return cpu


def expansion_input(frontend, capabilities, selection):
    requested = requested_cpu(frontend)
    mode = requested.get('mode', 'custom')
    caps_mode = capability_mode(capabilities, selection, mode)
    if mode == 'host-model':
        return host_cpu(capabilities, selection)
    if mode == 'host-passthrough':
        return None
    if mode != 'custom' or not any(node.text == requested.findtext('model')
                                   for node in caps_mode.findall('model')):
        common.conflict()
    cpu = etree.Element('cpu', mode='custom', match='exact')
    for child in requested:
        if child.tag in ('model', 'vendor'):
            cpu.append(copy.deepcopy(child))
    return cpu


def passthrough_migratable(value):
    mode = capability_mode(value['capabilities'], value['selected'],
                           'host-passthrough')
    values = [node.text for node in mode.findall(
        "./enum[@name='hostPassthroughMigratable']/value")]
    if values == ['on', 'off']:
        return 'on'
    if values in ([], ['off']):
        return 'off'
    common.conflict()


def feature_map(cpu):
    result = {}
    for node in cpu.findall('feature'):
        if (set(node.attrib) != {'name', 'policy'} or len(node) or
                node.get('name') in result or node.get('policy') not in
                ('require', 'force', 'disable', 'forbid', 'optional')):
            common.conflict()
        result[node.get('name')] = node.get('policy')
    return result


def cpu_evidence(frontend, value):
    requested = requested_cpu(frontend)
    if requested is None:
        if value is not None:
            common.conflict()
        return
    common.exact(value, ('selected', 'capabilities', 'expanded', 'model_base'))
    if value['selected'] != selected(frontend):
        common.conflict()
    host = expansion_input(frontend, value['capabilities'], value['selected'])
    if host is None:
        if value['expanded'] is not None or value['model_base'] is not None:
            common.conflict()
        passthrough_migratable(value)
        return
    for field in ('expanded', 'model_base'):
        cpu = parse(value[field])
        if (cpu.tag != 'cpu' or cpu.findtext('model') != host.findtext('model') or
                (host.find('vendor') is not None and
                 cpu.findtext('vendor') != host.findtext('vendor')) or
                any(child.tag not in ('model', 'vendor', 'feature') for child in cpu)):
            common.conflict()
        feature_map(cpu)
    base = feature_map(parse(value['model_base']))
    expanded = feature_map(parse(value['expanded']))
    expected = dict(base, **feature_map(host))
    if (expected != expanded or parse(value['expanded']).findtext('vendor') !=
            parse(value['model_base']).findtext('vendor')):
        common.conflict()


def _cpu_canonical(cpu):
    cpu = copy.deepcopy(cpu)
    if cpu.get('mode') in ('host-model', 'host-passthrough') and (
            cpu.get('match') == 'exact'):
        # cpu_conf.c formats match only for custom CPUs; Nova's generated
        # exact value on host modes therefore disappears in native XML.
        cpu.attrib.pop('match')
    if cpu.get('mode') is None:
        cpu.set('mode', 'custom')
    if cpu.get('mode') == 'custom' and cpu.find('model') is not None:
        if cpu.get('match') is None:
            cpu.set('match', 'exact')
    if cpu.get('check') is None and cpu.get('mode') in ('custom', 'host-model'):
        cpu.set('check', 'partial')
    if cpu.get('check') is None and cpu.get('mode') == 'host-passthrough':
        cpu.set('check', 'none')
    model = cpu.find('model')
    if model is not None and model.get('fallback') is None:
        model.set('fallback', 'allow')
    topology = cpu.find('topology')
    if topology is not None:
        for name in ('dies', 'clusters'):
            if topology.get(name) is None:
                topology.set(name, '1')
    # These CPU children are keyed semantics, unlike positional device lists.
    order = {'model': 0, 'vendor': 1, 'topology': 2, 'cache': 3,
             'maxphysaddr': 4, 'feature': 5, 'numa': 6}
    if all(node.tag in order for node in cpu):
        if any(len(cpu.findall(name)) > 1 for name in order if name != 'feature'):
            common.conflict()
        feature_map(cpu)
        cpu[:] = sorted(cpu, key=lambda node: (order[node.tag],
                                             node.get('name', '')))
    return etree.tostring(cpu, method='c14n')


def disk_alias(root, disk):
    """Exact qemu_alias.c disk rule; no native address allocation authority."""
    target = disk.find('target')
    if target is None:
        return None
    bus = target.get('bus')
    address = disk.find('address')
    if address is not None and address.get('type') == 'drive':
        keys = ['controller', 'bus', 'unit']
        if bus == 'scsi':
            controllers = [node for node in root.findall('./devices/controller')
                if node.get('type') == 'scsi' and node.get('index') ==
                address.get('controller')]
            if len(controllers) != 1 or controllers[0].get('model') is None:
                return None
            if controllers[0].get('model') != 'lsilogic':
                keys = ['controller', 'bus', 'target', 'unit']
        if bus not in ('ide', 'sata', 'scsi', 'fdc') or any(
                not re.fullmatch('[0-9]+', address.get(key, '')) for key in keys):
            return None
        return bus + '-'.join(str(int(address.get(key))) for key in keys)
    if bus != 'virtio' or not re.fullmatch('vd[a-z]+', target.get('dev', '')):
        return None
    index = 0
    for char in target.get('dev')[2:]:
        index = index * 26 + ord(char) - ord('a') + 1
    return 'virtio-disk' + str(index - 1)


def device_alias(root, device):
    if device.tag == 'disk':
        return disk_alias(root, device)
    devices = root.find('devices')
    if device.tag in ('serial', 'video', 'input'):
        return device.tag + str(list(devices.findall(device.tag)).index(device))
    if device.tag == 'controller' and device.get('type') == 'usb':
        index = device.get('index', '')
        if re.fullmatch('[0-9]+', index):
            return 'usb' + (str(int(index)) if int(index) else '')
    prefix = 'rng' if device.tag == 'rng' else None
    if device.tag == 'interface' and device.get('type') in (
            'bridge', 'ethernet', 'direct', 'user', 'vhostuser'):
        prefix = 'net'
    if prefix is not None:
        nodes = devices.findall(device.tag)
        if device.tag == 'interface':
            if any(node.get('type') not in ('bridge', 'ethernet', 'direct',
                    'user', 'vhostuser', 'hostdev') for node in nodes):
                return None
            nodes = [node for node in nodes if node.get('type') != 'hostdev']
        explicit = [node.find('alias').get('name', '') for node in nodes
                    if node.find('alias') is not None]
        indices = [int(name[len(prefix):]) for name in explicit
                   if re.fullmatch(prefix + '[0-9]+', name)]
        index = max(indices, default=-1) + 1
        for node in nodes:
            if node is device:
                return prefix + str(index)
            if node.find('alias') is None:
                index += 1
    if device.tag == 'memballoon' and device.get('model') != 'none':
        return 'balloon0' if len(devices.findall('memballoon')) == 1 else None
    return None


def normalize_device_aliases(expected, actual):
    wanted, got = expected.find('devices'), actual.find('devices')
    if wanted is None or got is None or len(wanted) != len(got):
        return
    # Positional semantics remain intact. Only a source-derived alias for that
    # exact requested device can differ; the full remaining node still compares.
    for before, after in zip(wanted, got):
        if before.tag != after.tag or before.find('alias') is not None:
            continue
        aliases = after.findall('alias')
        if len(aliases) != 1:
            continue
        alias = aliases[0]
        generated = device_alias(expected, before)
        if (generated is not None and dict(alias.attrib) == {'name': generated}
                and not len(alias) and not alias.text):
            after.remove(alias)


def storage_nodes(root):
    """Only libvirt10 blockdev allocation attributes; graph stays intact."""
    slots, targets = [], set()
    for disk in root.findall('./devices/disk'):
        target = disk.find('target')
        name = target.get('dev') if target is not None else None
        if not isinstance(name, str) or not name or name in targets:
            common.conflict()
        targets.add(name)
        source = disk.find('source')
        if source is not None:
            slots.append((name, 0, source))
        backing, level = disk.find('backingStore'), 1
        while backing is not None:
            if level > 200:
                common.conflict()
            if not len(backing):
                if backing.attrib or backing.text and backing.text.strip():
                    common.conflict()
                break
            if len(backing.findall('source')) != 1 or backing.find('source').get('index') is not None:
                common.conflict()
            slots.append((name, level, backing))
            backing, level = backing.find('backingStore'), level + 1
    return slots


def storage_indices(xml):
    result, seen = [], set()
    for disk, level, node in storage_nodes(parse(xml)):
        value = node.get('index')
        if value is None:
            continue
        if (not re.fullmatch('[1-9][0-9]{0,9}', value) or
                int(value) > 0xffffffff or int(value) in seen):
            common.conflict()
        seen.add(int(value))
        result.append(dict(disk=disk, level=level, index=int(value)))
    return result


def storage_static(xml):
    storage_indices(xml)
    root = parse(xml)
    for disk, level, node in storage_nodes(root):
        node.attrib.pop('index', None)
    return etree.tostring(root, encoding='unicode')


def static_storage_digest(xml):
    return semantic_digest(storage_static(xml))


def validate_storage_ids(value, frontend):
    common.exact(value, ('live', 'config'))
    slots = {(disk, level) for disk, level, node in storage_nodes(parse(frontend))}
    maps = {}
    for kind in ('live', 'config'):
        entries = value[kind]
        if not isinstance(entries, list):
            common.conflict()
        mapping, numbers = {}, set()
        for item in entries:
            common.exact(item, ('disk', 'level', 'index'))
            if (not isinstance(item['disk'], str) or type(item['level']) is not int or
                    type(item['index']) is not int or not 0 < item['index'] <= 0xffffffff):
                common.conflict()
            slot = item['disk'], item['level']
            if slot not in slots or slot in mapping or item['index'] in numbers:
                common.conflict()
            mapping[slot] = item['index']
            numbers.add(item['index'])
        maps[kind] = mapping
    if any(maps['live'].get(slot) != number for slot, number in maps['config'].items()):
        common.conflict()


def storage_ids(live, config):
    value = dict(live=storage_indices(live), config=storage_indices(config))
    validate_storage_ids(value, live)
    return value


def stopped_storage(before, after):
    """Shutdown may discard an allocation, never replace its resource or ID."""
    if (static_storage_digest(after['config_xml']) != static_storage_digest(before['config_xml']) or
            static_storage_digest(after['live_xml']) != static_storage_digest(after['config_xml'])):
        common.conflict()
    previous = {}
    for key in ('live_xml', 'config_xml'):
        for item in storage_indices(before[key]):
            slot = item['disk'], item['level']
            if slot in previous and previous[slot] != item['index']:
                common.conflict()
            previous[slot] = item['index']
    for key in ('live_xml', 'config_xml'):
        if any(previous.get((item['disk'], item['level'])) != item['index']
               for item in storage_indices(after[key])):
            common.conflict()


def matches(frontend, observed, evidence, live=False):
    expected, actual = parse(frontend), parse(observed)
    cpu, got = expected.find('cpu'), actual.find('cpu')
    if cpu is not None and got is not None:
        wanted = copy.deepcopy(cpu)
        got = copy.deepcopy(got)
        if evidence is not None and cpu.get('mode') == 'host-passthrough':
            cpu_evidence(frontend, evidence)
            if wanted.get('migratable') is None:
                wanted.set('migratable', passthrough_migratable(evidence))
            if got.get('migratable') is None:
                got.set('migratable', passthrough_migratable(evidence))
        elif live and evidence is not None:
            cpu_evidence(frontend, evidence)
            host = parse(evidence['expanded'])
            wanted.set('mode', 'custom')
            wanted.set('match', 'exact')
            if got.get('check') == 'full':
                wanted.set('check', 'full')
            for name in ('model', 'vendor'):
                original = wanted.find(name)
                replacement = copy.deepcopy(host.find(name))
                if name == 'vendor' and original is None and got.find(name) is None:
                    continue
                if replacement is None:
                    common.conflict()
                if original is not None:
                    replacement.attrib.update(original.attrib)
                    wanted.remove(original)
                if name == 'model':
                    replacement.set('fallback', 'forbid')
                wanted.append(replacement)
            features = feature_map(parse(evidence['expanded']))
            features.update(feature_map(cpu))
            actual_features = feature_map(parse(evidence['model_base']))
            actual_features.update(feature_map(got))
            for node, mapping in ((wanted, features), (got, actual_features)):
                for feature in node.findall('feature'):
                    node.remove(feature)
                for name, policy in mapping.items():
                    etree.SubElement(node, 'feature', name=name, policy=policy)
        if _cpu_canonical(wanted) != _cpu_canonical(got):
            return False
        actual.replace(actual.find('cpu'), copy.deepcopy(cpu))
    normalize_device_aliases(expected, actual)
    return static_storage_digest(frontend) == static_storage_digest(
        etree.tostring(actual, encoding='unicode'))


def semantic_digest(xml):
    root = parse(xml)
    if root.tag == 'domain':
        # Runtime identity is checked separately against the observed domain.
        root.attrib.pop('id', None)
        for name in ('memory', 'currentMemory', 'maxMemory'):
            node = root.find(name)
            if node is None:
                continue
            factors = {None: 1024, 'KiB': 1024, 'MiB': 1024 ** 2,
                       'GiB': 1024 ** 3, 'bytes': 1, 'b': 1}
            factor = factors.get(node.get('unit'))
            if factor is not None:
                if not re.fullmatch(r'[0-9]+', node.text or ''):
                    common.conflict()
                size = int(node.text) * factor
                if size % 1024:
                    common.conflict()
                node.text = str(size // 1024)
                node.set('unit', 'KiB')
        vcpu = root.find('vcpu')
        if vcpu is not None:
            if vcpu.get('placement') is None:
                vcpu.set('placement', 'static')
            if vcpu.get('current') is None:
                vcpu.set('current', vcpu.text)
    return common.digest(etree.tostring(root, method='c14n').decode())
