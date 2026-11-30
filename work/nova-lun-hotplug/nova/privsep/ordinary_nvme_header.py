# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Selected header reads inside an owned NVMe effect, never harmless MD probes."""
import os
import posixpath
from pathlib import Path
import re
import stat
import uuid

from nova import exception
from nova.compute import device_mutation_contract as common
import nova.privsep
from nova.privsep import lun_hotplug as sysfs
from nova.privsep import ordinary_luks as luks
from nova.privsep import ordinary_nvme_crypto as crypto

_READY = {'active', 'active-idle', 'clean', 'read-auto', 'readonly'}
_OFFSETS = (0, 0x4000, 0x8000, 0x10000, 0x20000, 0x40000,
            0x80000, 0x100000, 0x200000, 0x400000)


def _directory(path):
    observed = path.stat()
    if not stat.S_ISDIR(observed.st_mode): common.conflict()
    return dict(dev=observed.st_dev, ino=observed.st_ino)


def _ready(path, root='/sys'):
    crypto._path(path)
    source = crypto._path_state(path)
    if source['device'] is None: common.conflict()
    root = Path(root)
    number = source['device']['number']
    node = (root / 'dev/block' / ('%s:%s' % tuple(number))).resolve(strict=True)
    if list(sysfs._number(node / 'dev')) != number: common.conflict()
    result = dict(version=1, source=source, node=dict(path=str(node), **_directory(node)),
                  md=None, state=None)
    entries = sysfs._inventory_names(node)
    if 'md' in entries:
        state = sysfs._read(node / 'md/array_state')
        if state not in _READY: common.conflict()
        identifier = sysfs._read(node / 'md/uuid')
        common.uuid(identifier)
        result.update(md=dict(directory=_directory(node / 'md'), uuid=identifier), state=state)
    elif not re.fullmatch(r'nvme[0-9]+(?:c[0-9]+)?n[1-9][0-9]*', node.name):
        common.conflict()
    return result


def _scsi_path(path):
    """SCSI-only spelling; the mandatory graph supplies transport identity."""
    if (not isinstance(path, str) or len(path) > 4096 or posixpath.normpath(path) != path or
            not re.fullmatch(r'/dev/(?:sd[a-z]{1,8}[0-9]{0,10}|dm-[0-9]{1,10}|'
                r'mapper/[A-Za-z0-9_][A-Za-z0-9_.:+-]{0,254}|'
                r'disk/by-path/[A-Za-z0-9_][A-Za-z0-9_.:+\[\]-]{0,254}|'
                r'disk/by-id/os-brick\+dev\+[A-Za-z0-9_.:+-]{1,242})', path)):
        common.conflict()


def _scsi_ci(mapping):
    """Reconstitute only already normalized public transport pairs."""
    from nova.compute import storage_contract
    common.exact(mapping, ('protocol', 'paths'))
    protocol, paths = mapping['protocol'], mapping['paths']
    if protocol not in ('iscsi', 'fibre_channel') or type(paths) is not list or not 1 <= len(paths) <= 64:
        common.conflict()
    for path in paths:
        common.exact(path, ('target', 'lun'))
        if (not isinstance(path['target'], str) or len(path['target']) > 1024 or
                sysfs.normalize_target(protocol, path['target']) != path['target'] or
                type(path['lun']) is not int or not 0 <= path['lun'] < 2 ** 64):
            common.conflict()
    ci = dict(driver_volume_type=protocol, data=dict(target_luns=[p['lun'] for p in paths]))
    ci['data']['target_iqns' if protocol == 'iscsi' else 'target_wwns'] = [p['target'] for p in paths]
    if storage_contract.connection_mapping(ci) != mapping:
        common.conflict()
    return ci


def validate_scsi_ready(value):
    from nova.compute import ordinary_power_contract
    common.exact(value, ('version', 'source', 'node', 'mapping', 'evidence'))
    if type(value['version']) is not int or value['version'] != 2:
        common.conflict()
    ci = _scsi_ci(value['mapping'])
    ordinary_power_contract.scsi_evidence(ci, value['evidence'])
    source, node = value['source'], value['node']
    common.exact(source, ('path', 'resolved', 'source', 'device'))
    _scsi_path(source['path']); _scsi_path(source['resolved'])
    common.exact(node, ('path', 'dev', 'ino'))
    if (not isinstance(node['path'], str) or not node['path'].startswith('/') or
            len(node['path']) > 4096 or '\x00' in node['path'] or posixpath.normpath(node['path']) != node['path']):
        common.conflict()
    link, device = source['source'], source['device']
    common.exact(link, ('dev', 'ino', 'mode', 'target'))
    common.exact(device, ('dev', 'ino', 'mode', 'number'))
    for identity in (node, link, device):
        if any(type(identity[k]) is not int or identity[k] < 0 for k in ('dev', 'ino')):
            common.conflict()
    if (type(device['mode']) is not int or not stat.S_ISBLK(device['mode']) or
            type(device['number']) is not list or len(device['number']) != 2 or
            any(type(n) is not int or not 0 <= n < 2 ** 32 for n in device['number']) or
            device['number'] != value['evidence']['graph']['number'] or
            type(link['mode']) is not int or not (stat.S_ISBLK(link['mode']) or stat.S_ISLNK(link['mode']))):
        common.conflict()
    if stat.S_ISLNK(link['mode']):
        if not isinstance(link['target'], str) or not 0 < len(link['target']) <= 4096 or '\x00' in link['target']:
            common.conflict()
    elif link['target'] is not None:
        common.conflict()


def _ready_scsi(path, mapping, root='/sys'):
    from nova.privsep import ordinary_storage
    _scsi_path(path); _scsi_ci(mapping)
    root = Path(root)
    def capture():
        source = crypto._path_state(path, _family='scsi')
        if source['device'] is None:
            common.conflict()
        number = source['device']['number']
        node = (root / 'dev/block' / ('%s:%s' % tuple(number))).resolve(strict=True)
        if list(sysfs._number(node / 'dev')) != number:
            common.conflict()
        value = dict(version=2, source=source, node=dict(path=str(node), **_directory(node)),
            mapping=mapping, evidence=ordinary_storage._inspect_scsi(path, mapping, root))
        validate_scsi_ready(value)
        return value
    first = capture()
    if capture() != first:
        common.conflict()
    return first


@nova.privsep.sys_admin_pctxt.entrypoint
def ready_scsi(path, mapping):
    try:
        crypto.ordinary_crypt._supported()
        return _ready_scsi(path, mapping)
    except BaseException:
        raise exception.DeviceMutationConflict() from None


def same(left, right):
    # Admissible active-state transitions do not manufacture a new MD identity.
    return ({key: value for key, value in left.items() if key != 'state'} ==
            {key: value for key, value in right.items() if key != 'state'})


@nova.privsep.sys_admin_pctxt.entrypoint
def ready(path):
    try:
        crypto.ordinary_crypt._supported()
        first = _ready(path)
        if not same(first, _ready(path)): common.conflict()
        return first
    except BaseException:
        raise exception.DeviceMutationConflict() from None


def _fd(fd):
    observed = os.fstat(fd)
    if not stat.S_ISBLK(observed.st_mode): common.conflict()
    return dict(dev=observed.st_dev, ino=observed.st_ino, mode=observed.st_mode,
                number=[os.major(observed.st_rdev), os.minor(observed.st_rdev)])


def _contents(fd, capacity, encryption):
    prefix = os.pread(fd, 8, 0)
    if len(prefix) != 8: common.conflict()
    if prefix == b'LUKS\xba\xbe\x00\x01':
        read = lambda length, offset: os.pread(fd, length, offset)
        header = luks.public_header(read, capacity, encryption)
        if luks.public_header(read, capacity, encryption) != header: common.conflict()
        return dict(kind='luks1', signature='luks1', header=header, offsets=[])
    if prefix[:4] in (b'LUKS', b'SKUL'):
        return dict(kind='recognized_header', header=None, offsets=[0],
                    signature='luks2' if prefix == b'LUKS\xba\xbe\x00\x02' else 'other')
    if any(prefix) or capacity < _OFFSETS[-1] + 4096: common.conflict()
    for offset in _OFFSETS:
        data = os.pread(fd, 4096, offset)
        if len(data) != 4096: common.conflict()
        if data[:4] in (b'LUKS', b'SKUL'):
            return dict(kind='recognized_header', header=None, signature='other',
                        offsets=list(_OFFSETS[:_OFFSETS.index(offset) + 1]))
        if any(data): common.conflict()
    return dict(kind='zero_regions', signature=None, header=None, offsets=list(_OFFSETS))



def validate(proof, encryption):
    common.exact(proof, ('version', 'ready', 'capacity', 'kind', 'signature', 'header', 'offsets'))
    if (type(proof['version']) is not int or proof['version'] != 1 or
            type(proof['capacity']) is not int or not 8 <= proof['capacity'] < 2 ** 64):
        common.conflict()
    kind, signature, offsets = proof['kind'], proof['signature'], proof['offsets']
    if kind == 'luks1':
        if signature != 'luks1' or offsets != []: common.conflict()
        luks.validate_public(proof['header'], proof['capacity'], encryption)
    elif kind == 'recognized_header':
        if (proof['header'] is not None or signature not in ('luks2', 'other') or
                type(offsets) is not list or not 1 <= len(offsets) <= len(_OFFSETS) or
                offsets != list(_OFFSETS[:len(offsets)]) or
                signature == 'luks2' and offsets != [0]):
            common.conflict()
    elif kind == 'zero_regions':
        if (signature is not None or proof['header'] is not None or
                offsets != list(_OFFSETS) or proof['capacity'] < _OFFSETS[-1] + 4096):
            common.conflict()
    else:
        common.conflict()


def validate_scsi(proof, encryption):
    common.exact(proof, ('version', 'ready', 'capacity', 'kind', 'signature', 'header', 'offsets', 'uuid'))
    if type(proof['version']) is not int or proof['version'] != 2:
        common.conflict()
    validate_scsi_ready(proof['ready'])
    validate(dict({k: v for k, v in proof.items() if k != 'uuid'}, version=1), encryption)
    if proof['kind'] == 'luks1':
        common.uuid(proof['uuid'])
        if str(uuid.UUID(proof['uuid'])) != proof['uuid']: common.conflict()
    elif proof['uuid'] is not None:
        common.conflict()
    if proof['capacity'] != proof['ready']['evidence']['graph']['sectors'] * 512:
        common.conflict()


def _current_ready(path, expected, family):
    if family == 'nvme':
        return _ready(path)
    if family == 'scsi':
        validate_scsi_ready(expected)
        if expected['source']['path'] != path:
            common.conflict()
        return _ready_scsi(path, expected['mapping'])
    common.conflict()


def _resize_uuid(fd, kind):
    if kind != 'luks1': return None
    value = os.pread(fd, 40, 168)
    if len(value) != 40 or value[36:] != b'\0' * 4: common.conflict()
    identifier = value[:36].decode('ascii')
    common.uuid(identifier)
    if str(uuid.UUID(identifier)) != identifier: common.conflict()
    return identifier


def _inspect(path, expected, encryption, resize=False, *, _family='nvme'):
    """One owned open. Drift/close failure is unresolved, never format authority."""
    try:
        crypto.ordinary_crypt._supported()
        if _family == 'scsi' and resize:
            common.conflict()
        before = _current_ready(path, expected, _family)
        if not same(before, expected): common.conflict()
        fd = os.open(before['source']['resolved'], os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
        try:
            if _fd(fd) != before['source']['device'] or not same(before, _current_ready(path, expected, _family)):
                common.conflict()
            capacity = luks._capacity(fd, 'block')
            result = _contents(fd, capacity, encryption)
            identifier = None
            if resize or _family == 'scsi':
                identifier = _resize_uuid(fd, result['kind'])
                repeated = _contents(fd, capacity, encryption)
                repeated_id = _resize_uuid(fd, repeated['kind'])
                if repeated != result or repeated_id != identifier: common.conflict()
            if (luks._capacity(fd, 'block') != capacity or
                    _fd(fd) != before['source']['device'] or not same(before, _current_ready(path, expected, _family))):
                common.conflict()
        finally:
            os.close(fd)
        if not same(before, _current_ready(path, expected, _family)): common.conflict()
        result = dict(version=2 if _family == 'scsi' else 1, ready=before, capacity=capacity, **result)
        if _family == 'scsi':
            result['uuid'] = identifier
            validate_scsi(result, encryption)
        else:
            validate(result, encryption)
        return dict(version=1, proof=result, uuid=identifier) if resize else result
    except BaseException:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def inspect(path, expected, encryption):
    return _inspect(path, expected, encryption)


@nova.privsep.sys_admin_pctxt.entrypoint
def inspect_scsi(path, expected, encryption):
    """Fixed SCSI graph-bound read; v2 evidence never grants initialization."""
    return _inspect(path, expected, encryption, _family='scsi')


@nova.privsep.sys_admin_pctxt.entrypoint
def inspect_resize(path, expected, encryption):
    """New local resize proof; public UUID never changes old sealed schemas."""
    return _inspect(path, expected, encryption, resize=True)
