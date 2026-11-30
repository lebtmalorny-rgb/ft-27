# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Finite readonly ndctl71/static device-dax resource observations.

No DAX data reads, mmap, reset, zero, reconfiguration or namespace creation.
"""
import json
import os
import stat
import sys
import platform

import nova.privsep
from nova.privsep import ordinary_crypt_process as process
import re

from nova.compute import device_mutation_contract as common
from nova import exception


def _integer(value, positive=False):
    if type(value) is not int or not int(positive) <= value < 2 ** 64:
        common.conflict()
    return value


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            common.conflict()
        result[key] = value
    return result


def public_inventory(raw, metadata):
    try:
        return _inventory(raw, metadata)
    except Exception:
        raise exception.DeviceMutationConflict() from None


def _inventory(raw, metadata):
    common.exact(metadata, ('label', 'name', 'size', 'devpath', 'align'))
    for key in ('size', 'align'):
        _integer(metadata[key], True)
    if (not isinstance(raw, str) or len(raw) > 4 * 1024 * 1024 or
            not isinstance(metadata['name'], str) or not metadata['name'] or
            not isinstance(metadata['devpath'], str) or not re.fullmatch(
                r'/dev/dax[0-9]+\.[0-9]+', metadata['devpath'])):
        common.conflict()
    items = json.loads(raw, object_pairs_hook=_pairs,
                       parse_constant=lambda unused: common.conflict())
    if (not isinstance(items, list) or len(items) > 4096 or
            any(not isinstance(item, dict) for item in items)):
        common.conflict()
    matches = [item for item in items if item.get('name') == metadata['name']]
    if len(matches) != 1:
        common.conflict()
    selected = matches[0]
    if (selected.get('mode') != 'devdax' or selected.get('state') is not None or
            selected.get('map') not in ('dev', 'mem') or
            not isinstance(selected.get('dev'), str) or not re.fullmatch(
                r'namespace[0-9]+\.[0-9]+', selected['dev']) or
            _integer(selected.get('size'), True) != metadata['size'] or
            _integer(selected.get('align'), True) != metadata['align']):
        common.conflict()
    common.uuid(selected.get('uuid'))
    region = selected.get('daxregion')
    if (not isinstance(region, dict) or
            _integer(region.get('size'), True) != metadata['size'] or
            _integer(region.get('align'), True) != metadata['align'] or
            region.get('available_size', 0) != 0 or
            not isinstance(region.get('devices'), list) or len(region['devices']) != 1):
        common.conflict()
    _integer(region.get('id'))
    device = region['devices'][0]
    if (not isinstance(device, dict) or device.get('mode') != 'devdax' or
            device.get('state') is not None or not isinstance(device.get('chardev'), str) or
            '/dev/' + device['chardev'] != metadata['devpath'] or
            _integer(device.get('size'), True) != metadata['size'] or
            _integer(device.get('align'), True) != metadata['align']):
        common.conflict()
    return dict(namespace=selected['dev'], name=selected['name'],
        personality_uuid=selected['uuid'], map=selected['map'], size=metadata['size'],
        align=metadata['align'], region_id=region['id'], chardev=device['chardev'])


def mapping_ranges(ranges, page_size, base, size, align):
    """Noncontiguous mapping IDs; ordered logical pages and exact static range."""
    for value in (page_size, size, align):
        _integer(value, True)
    _integer(base)
    if (page_size != 4096 or align < page_size or align & (align - 1) or
            base % align or size % align or base + size >= 2 ** 64 or
            not isinstance(ranges, list) or not 1 <= len(ranges) <= 1024):
        common.conflict()
    for item in ranges:
        common.exact(item, ('id', 'start', 'end', 'page_offset'))
        for value in item.values():
            _integer(value)
    if len({item['id'] for item in ranges}) != len(ranges):
        common.conflict()
    ordered = sorted(ranges, key=lambda item: item['page_offset'])
    covered, physical = 0, []
    for item in ordered:
        start, end = item['start'], item['end'] + 1
        if (item['page_offset'] * page_size != covered or
                not base <= start < end <= base + size or
                start % align or end % align or
                any(start < old_end and old_start < end for old_start, old_end in physical)):
            common.conflict()
        physical.append((start, end))
        covered += end - start
    if covered != size:
        common.conflict()
    return ordered


def _text(path):
    import os
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        raw = os.read(fd, 4097)
        if not raw or len(raw) > 4096:
            common.conflict()
        value = raw.decode('ascii')
        if not value.endswith('\n') or '\n' in value[:-1] or '\x00' in value:
            common.conflict()
        return value[:-1]
    finally:
        os.close(fd)


def _number_file(path):
    text = _text(path)
    if not re.fullmatch(r'(?:0x[0-9a-fA-F]+|0|[1-9][0-9]*)', text):
        common.conflict()
    return _integer(int(text, 0))


def _sys_path(path, root):
    resolved = os.path.realpath(path)
    devices = os.path.join(root, 'devices') + os.sep
    if not resolved.startswith(devices) or not os.path.isdir(resolved):
        common.conflict()
    return resolved


def _snapshot(metadata, item, sysroot='/sys', devroot='/dev'):
    """Single public sysfs observation. The outer producer compares two."""
    try:
        return _sys_snapshot(metadata, item, sysroot, devroot)
    except Exception:
        raise exception.DeviceMutationConflict() from None


def _sys_snapshot(metadata, item, sysroot, devroot):
    node = os.path.join(devroot, item['chardev'])
    observed = os.stat(node, follow_symlinks=False)
    if not stat.S_ISCHR(observed.st_mode):
        common.conflict()
    number = [os.major(observed.st_rdev), os.minor(observed.st_rdev)]
    char = _sys_path(os.path.join(sysroot, 'dev/char/%s:%s' % tuple(number)), sysroot)
    subsystem = os.path.realpath(os.path.join(char, 'subsystem'))
    if subsystem == os.path.join(sysroot, 'bus/dax'):
        model = 'bus'
        parent = os.path.dirname(char)
        index = os.path.join(sysroot, 'bus/dax/devices', item['chardev'])
    elif subsystem == os.path.join(sysroot, 'class/dax'):
        model = 'class'
        device = os.path.join(char, 'device')
        if not os.path.islink(device):
            common.conflict()
        parent = _sys_path(device, sysroot)
        index = os.path.join(sysroot, 'class/dax', item['chardev'])
    else:
        common.conflict()
    if (os.path.basename(char) != item['chardev'] or
            _sys_path(index, sysroot) != char or
            _text(os.path.join(char, 'dev')) != '%s:%s' % tuple(number) or
            not re.fullmatch(r'dax[0-9]+\.[0-9]+', os.path.basename(parent)) or
            _sys_path(os.path.join(sysroot, 'bus/nd/devices', os.path.basename(parent)),
                      sysroot) != parent):
        common.conflict()
    ns = _sys_path(os.path.join(sysroot, 'bus/nd/devices', item['namespace']), sysroot)
    if (os.path.dirname(ns) != os.path.dirname(parent) or
            _text(os.path.join(parent, 'namespace')) != item['namespace'] or
            _text(os.path.join(ns, 'holder')) != os.path.basename(parent) or
            _text(os.path.join(ns, 'alt_name')) != metadata['name']):
        common.conflict()
    if (_text(os.path.join(parent, 'mode')) != {'dev': 'pmem', 'mem': 'ram'}[item['map']]
            or _number_file(os.path.join(parent, 'align')) != item['align']):
        common.conflict()
    region = os.path.join(parent, 'dax_region')
    if any(_number_file(os.path.join(region, key)) != item[field]
           for key, field in (('id', 'region_id'), ('size', 'size'), ('align', 'align'))):
        common.conflict()
    for name in ('available_size', 'create', 'seed', 'delete'):
        try:
            os.stat(os.path.join(region, name), follow_symlinks=False)
        except FileNotFoundError:
            pass  # Linux5.14 hides all four attributes only for static DAX.
        else:
            common.conflict()
    ns_uuid, personality_uuid = (_text(os.path.join(path, 'uuid')) for path in (ns, parent))
    common.uuid(ns_uuid)
    common.uuid(personality_uuid)
    if personality_uuid != item['personality_uuid']:
        common.conflict()
    ns_base, ns_size = (_number_file(os.path.join(ns, key)) for key in ('resource', 'size'))
    base, size = (_number_file(os.path.join(parent, key)) for key in ('resource', 'size'))
    capacity = _number_file(os.path.join(char, 'size'))
    align = _number_file(os.path.join(char, 'align'))
    if (size != metadata['size'] or capacity != size or align != metadata['align'] or
            not ns_base <= base < base + size <= ns_base + ns_size < 2 ** 64):
        common.conflict()
    with os.scandir(char) as entries:
        names = []
        for entry in entries:
            names.append(entry.name)
            if len(names) > 4096:
                common.conflict()
    mappings = []
    for name in names:
        if not name.startswith('mapping'):
            continue
        if not re.fullmatch(r'mapping(?:0|[1-9][0-9]*)', name):
            common.conflict()
        path = os.path.join(char, name)
        if not os.path.isdir(path) or os.path.islink(path):
            common.conflict()
        mappings.append(dict(id=int(name[7:]), **{key: _number_file(os.path.join(path, key))
            for key in ('start', 'end', 'page_offset')}))
    page_size = os.sysconf('SC_PAGE_SIZE')
    mappings = mapping_ranges(mappings, page_size, base, size, align)
    return dict(inventory=item,
        namespace=dict(path='/sys' + ns[len(sysroot):], uuid=ns_uuid, base=ns_base, size=ns_size),
        personality=dict(path='/sys' + parent[len(sysroot):], uuid=personality_uuid, base=base, size=size),
        device=dict(path='/sys' + char[len(sysroot):], node=metadata['devpath'], number=number, model=model,
                    dev=observed.st_dev, ino=observed.st_ino, rdev=observed.st_rdev),
        offset_from_namespace=base - ns_base, page_size=page_size, mappings=mappings)



def _binary():
    from nova.privsep import ordinary_binary
    return ordinary_binary.observe('ndctl')


def _observe(metadata, sysroot='/sys', devroot='/dev'):
    try:
        binary = _binary()
        if process.run([binary['path'], '--version'], limit=1024) != b'71\n':
            common.conflict()
        before = None
        for unused in range(2):
            if _binary() != binary:
                common.conflict()
            raw = process.run([binary['path'], 'list', '-X'], limit=4 * 1024 * 1024)
            item = public_inventory(raw.decode('ascii'), metadata)
            current = _snapshot(metadata, item, sysroot, devroot)
            if before is not None and before != current:
                common.conflict()
            before = current
        if _binary() != binary:
            common.conflict()
        result = dict(profile=dict(version='71', binary=binary), resource=before)
        validate_observation(result, metadata)
        return result
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def observe(metadata):
    if sys.platform != 'linux' or platform.machine() != 'x86_64':
        raise exception.DeviceMutationUnsupported()
    return _observe(metadata)


def validate_observation(value, metadata):
    common.exact(value, ('profile', 'resource'))
    profile = value['profile']
    common.exact(profile, ('version', 'binary'))
    if profile['version'] != '71':
        common.conflict()
    binary = profile['binary']
    common.exact(binary, ('path', 'dev', 'ino', 'size', 'mtime_ns', 'ctime_ns', 'sha256'))
    if (binary['path'] not in ('/usr/sbin/ndctl', '/sbin/ndctl', '/usr/bin/ndctl', '/bin/ndctl')
            or not isinstance(binary['sha256'], str) or
            not re.fullmatch(r'[0-9a-f]{64}', binary['sha256'])):
        common.conflict()
    for key in ('dev', 'ino', 'size', 'mtime_ns', 'ctime_ns'):
        _integer(binary[key])
    if not 0 < binary['size'] <= 64 * 1024 * 1024:
        common.conflict()
    resource = value['resource']
    common.exact(resource, ('inventory', 'namespace', 'personality', 'device',
                            'offset_from_namespace', 'page_size', 'mappings'))
    item = resource['inventory']
    common.exact(item, ('namespace', 'name', 'personality_uuid', 'map', 'size',
                       'align', 'region_id', 'chardev'))
    # Reconstruct only the fixed public ndctl projection for shared validation.
    raw = json.dumps([dict(dev=item['namespace'], name=item['name'], mode='devdax',
        map=item['map'], size=item['size'], align=item['align'], uuid=item['personality_uuid'],
        daxregion=dict(id=item['region_id'], size=item['size'], align=item['align'],
            devices=[dict(chardev=item['chardev'], mode='devdax', size=item['size'],
                          align=item['align'])]))])
    if public_inventory(raw, metadata) != item:
        common.conflict()
    ns, parent, device = (resource[key] for key in ('namespace', 'personality', 'device'))
    for entry in (ns, parent):
        common.exact(entry, ('path', 'uuid', 'base', 'size'))
        common.uuid(entry['uuid'])
        _integer(entry['base'])
        _integer(entry['size'], True)
        if (not isinstance(entry['path'], str) or
                not entry['path'].startswith('/sys/devices/') or
                os.path.normpath(entry['path']) != entry['path']):
            common.conflict()
    common.exact(device, ('path', 'node', 'number', 'model', 'dev', 'ino', 'rdev'))
    for key in ('dev', 'ino', 'rdev'):
        _integer(device[key])
    if (not isinstance(device['number'], list) or len(device['number']) != 2 or
            any(type(v) is not int or v < 0 for v in device['number']) or
            device['model'] not in ('class', 'bus') or device['node'] != metadata['devpath'] or
            os.path.basename(ns['path']) != item['namespace'] or
            os.path.dirname(ns['path']) != os.path.dirname(parent['path']) or
            parent['uuid'] != item['personality_uuid'] or
            not re.fullmatch(r'dax[0-9]+\.[0-9]+', os.path.basename(parent['path'])) or
            device['path'] != os.path.join(parent['path'],
                'dax' if device['model'] == 'class' else '', item['chardev']) or
            parent['size'] != metadata['size'] or
            not ns['base'] <= parent['base'] < parent['base'] + parent['size'] <=
                ns['base'] + ns['size'] < 2 ** 64 or
            resource['offset_from_namespace'] != parent['base'] - ns['base']):
        common.conflict()
    if mapping_ranges(resource['mappings'], resource['page_size'], parent['base'],
            parent['size'], metadata['align']) != resource['mappings']:
        common.conflict()
