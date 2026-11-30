# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Confined cryptsetup2.7 observations; raw metadata never crosses privsep."""
import contextlib
import hashlib
import json
import os
import platform
from pathlib import Path
import stat
import struct
import sys
import re

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_crypt as contract
from nova import exception
import nova.privsep
from nova.privsep import ordinary_crypt_process as process
from nova.privsep import ordinary_luks
from nova.privsep import libvirt as privileged
from nova.privsep import lun_hotplug


def _shape(value, required, optional=()):
    if (not isinstance(value, dict) or set(value) - set(required) - set(optional)
            or set(required) - set(value)):
        common.conflict()


def _number(value, string=False, positive=False):
    if string:
        if not isinstance(value, str) or not re.fullmatch(r'0|[1-9][0-9]{0,19}', value):
            common.conflict()
        value = int(value)
    if type(value) is not int or not int(positive) <= value < 2 ** 64:
        common.conflict()
    return value


def _ids(value):
    if (not isinstance(value, dict) or not 1 <= len(value) <= 32 or any(
            not re.fullmatch(r'0|[1-9][0-9]?', key) or int(key) >= 32 for key in value)):
        common.conflict()


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            common.conflict()
        result[key] = value
    return result


def public_luks2(raw, identifier, capacity, encryption):
    """Only after cryptsetup's readonly load validated framing/checksum/JSON.

    These restrictions qualify the activation shape, not password correctness.
    No lower exception may quote the confined JSON or sensitive field values.
    """
    try:
        return _public_luks2(raw, identifier, capacity, encryption)
    except Exception:
        raise exception.DeviceMutationConflict() from None


def _public_luks2(raw, identifier, capacity, encryption):
    if not isinstance(raw, str) or len(raw) > 4 * 1024 * 1024:
        common.conflict()
    common.uuid(identifier)
    _number(capacity, positive=True)
    data = json.loads(raw, object_pairs_hook=_pairs,
                      parse_constant=lambda unused: common.conflict())
    _shape(data, ('keyslots', 'tokens', 'segments', 'digests', 'config'))
    if data['tokens'] != {} or set(data['segments']) != {'0'}:
        common.conflict()
    config = data['config']
    _shape(config, ('json_size', 'keyslots_size'), ('flags', 'requirements'))
    if config.get('flags', []) != [] or config.get('requirements', {}) not in (
            {}, {'mandatory': []}):
        common.conflict()
    metadata = _number(config['json_size'], True, True) + 4096
    keyslots_size = _number(config['keyslots_size'], True, True)
    if (metadata not in (2 ** exponent for exponent in range(14, 23)) or
            keyslots_size % 4096):
        common.conflict()
    segment = data['segments']['0']
    _shape(segment, ('type', 'offset', 'size', 'iv_tweak', 'encryption',
                     'sector_size'), ('flags',))
    if segment['type'] != 'crypt' or segment.get('flags', []) != []:
        common.conflict()
    offset = _number(segment['offset'], True, True)
    iv = _number(segment['iv_tweak'], True)
    sector_size = segment['sector_size']
    if type(sector_size) is not int or sector_size not in (512, 1024, 2048, 4096):
        common.conflict()
    dynamic = segment['size'] == 'dynamic'
    size = capacity - offset if dynamic else _number(segment['size'], True, True)
    if (offset % 512 or size <= 0 or size % sector_size or
            offset + size > capacity or 2 * metadata + keyslots_size > offset):
        common.conflict()
    slots = data['keyslots']
    _ids(slots)
    public_slots, ranges, usable, sizes = [], [], set(), set()
    for name, slot in sorted(slots.items(), key=lambda pair: int(pair[0])):
        _shape(slot, ('type', 'key_size', 'kdf', 'af', 'area'), ('priority',))
        key_bytes = _number(slot['key_size'], positive=True)
        priority = slot.get('priority', 1)
        if (slot['type'] != 'luks2' or key_bytes > 64 or
                type(priority) is not int or priority not in (0, 1, 2)):
            common.conflict()
        if priority:
            usable.add(name)
        sizes.add(key_bytes * 8)
        kdf = slot['kdf']
        if not isinstance(kdf, dict):
            common.conflict()
        if kdf.get('type') == 'pbkdf2':
            _shape(kdf, ('type', 'salt', 'hash', 'iterations'))
            if kdf['hash'] not in contract._HASHES:
                common.conflict()
            _number(kdf['iterations'], positive=True)
        elif kdf.get('type') in ('argon2i', 'argon2id'):
            _shape(kdf, ('type', 'salt', 'time', 'memory', 'cpus'))
            for key in ('time', 'memory', 'cpus'):
                _number(kdf[key], positive=True)
        else:
            common.conflict()
        if not isinstance(kdf['salt'], str) or not kdf['salt']:
            common.conflict()
        af = slot['af']
        _shape(af, ('type', 'stripes', 'hash'))
        if af['type'] != 'luks1' or af['hash'] not in contract._HASHES:
            common.conflict()
        _number(af['stripes'], positive=True)
        area = slot['area']
        _shape(area, ('type', 'offset', 'size', 'encryption', 'key_size'))
        begin, length = (_number(area[key], True, True) for key in ('offset', 'size'))
        area_key = _number(area['key_size'], positive=True)
        contract.cipher_policy(area['encryption'], area_key * 8)
        end = begin + length
        if (area['type'] != 'raw' or begin % 512 or length % 512 or
                begin < 2 * metadata or end > 2 * metadata + keyslots_size or
                any(begin < old_end and old_begin < end for old_begin, old_end in ranges)):
            common.conflict()
        ranges.append((begin, end))
        public_slots.append(dict(id=name, key_size=key_bytes * 8,
                                 priority=priority, offset=begin, size=length))
    if len(sizes) != 1 or not usable:
        common.conflict()
    key_size = sizes.pop()
    contract.cipher_policy(segment['encryption'], key_size)
    for key, expected in (('cipher', segment['encryption']), ('key_size', key_size)):
        if encryption.get(key) is not None and encryption[key] != expected:
            common.conflict()
    digests = data['digests']
    _ids(digests)
    public_digests, covered = [], set()
    for name, digest in sorted(digests.items(), key=lambda pair: int(pair[0])):
        _shape(digest, ('type', 'keyslots', 'segments', 'hash', 'iterations',
                        'salt', 'digest'))
        if (digest['type'] != 'pbkdf2' or digest['hash'] not in contract._HASHES
                or not isinstance(digest['salt'], str) or not digest['salt'] or
                not isinstance(digest['digest'], str) or not digest['digest']):
            common.conflict()
        _number(digest['iterations'], positive=True)
        selected = digest['keyslots']
        if (not isinstance(selected, list) or not selected or
                any(not isinstance(key, str) for key in selected) or
                len(set(selected)) != len(selected) or
                set(selected) - set(slots) or digest['segments'] != ['0']):
            common.conflict()
        covered.update(selected)
        public_digests.append(dict(id=name, keyslots=sorted(selected, key=int),
                                   segments=['0']))
    if covered != set(slots) or not usable & covered:
        common.conflict()
    return dict(version=2, uuid=identifier, cipher=segment['encryption'],
                key_size=key_size, offset=offset // 512, sectors=size // 512,
                iv_offset=iv, sector_size=sector_size, dynamic=dynamic,
                keyslots=public_slots, digests=public_digests)


def _binary():
    from nova.privsep import ordinary_binary
    return ordinary_binary.observe('cryptsetup')


def _profile(kind):
    try:
        if kind not in ('plain', 'luks2'):
            common.conflict()
        binary = _binary()
        output = process.run([binary['path'], '--help'], limit=131072).decode('ascii')
        versions = [line for line in output.splitlines() if line.startswith('cryptsetup ')]
        if (len(versions) != 1 or not re.fullmatch(
                r'cryptsetup 2\.7\.0(?: flags: [A-Z0-9_ -]+)?', versions[0]) or
                _binary() != binary):
            common.conflict()
        return dict(version=1, native_version='2.7.0', kind=kind, binary=binary,
                    defaults=contract.plain_defaults(output) if kind == 'plain' else None)
    except Exception:
        raise exception.DeviceMutationConflict() from None


def _check_profile(profile):
    common.exact(profile, ('version', 'native_version', 'kind', 'binary', 'defaults'))
    if (profile['version'] != 1 or profile['native_version'] != '2.7.0' or
            profile['kind'] not in ('plain', 'luks2') or _binary() != profile['binary']):
        common.conflict()
    if profile['kind'] == 'plain':
        contract.plain_policy(profile['defaults'], {})
    elif profile['defaults'] is not None:
        common.conflict()


def _command(profile, arguments, limit, value=b''):
    # Private callers supply each complete fixed grammar; this is not an RPC.
    _check_profile(profile)
    output = process.run([profile['binary']['path']] + arguments, value=value,
                         limit=limit)
    _check_profile(profile)
    return output


@contextlib.contextmanager
def _resource(path, kind):
    if (kind not in ('block', 'file') or not isinstance(path, str) or
            not os.path.isabs(path) or '\x00' in path or '?' in path):
        common.conflict()
    resolved = os.path.realpath(path)
    before = ordinary_luks._identity(os.stat(path), kind)
    fd = os.open(resolved, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        capacity = ordinary_luks._capacity(fd, kind)
        def check():
            if (ordinary_luks._identity(os.fstat(fd), kind) != before or
                    ordinary_luks._identity(os.stat(path), kind) != before or
                    os.path.realpath(path) != resolved or
                    ordinary_luks._capacity(fd, kind) != capacity):
                common.conflict()
        check()
        yield dict(kind=kind, source=path, path=resolved, identity=before,
            number=[os.major(before['rdev']), os.minor(before['rdev'])]
            if kind == 'block' else None, capacity=capacity), check
        check()
    finally:
        os.close(fd)  # readonly descriptor only, never crypto cleanup


def _observe(path, kind, encryption, profile):
    try:
        _check_profile(profile)
        with _resource(path, kind) as (resource, check):
            if profile['kind'] == 'plain':
                policy = contract.plain_resource_policy(profile['defaults'],
                                                       encryption, resource['capacity'])
                check()
                return dict(resource, policy=policy)
            prefix = ['--disable-locks', '--type', 'luks2']
            raw = _command(profile, prefix + ['luksDump', '--dump-json-metadata',
                resource['path']], 4 * 1024 * 1024).decode('utf-8')
            check()
            identifier = _command(profile, prefix + ['luksUUID', resource['path']],
                                  128).decode('ascii').strip()
            check()
            header = public_luks2(raw, identifier, resource['capacity'], encryption)
            raw = None
            return dict(resource, header=header)
    except Exception:
        raise exception.DeviceMutationConflict() from None


def _supported():
    if (sys.platform != 'linux' or platform.machine() != 'x86_64' or
            struct.calcsize('P') != 8):
        raise exception.DeviceMutationUnsupported()


@nova.privsep.sys_admin_pctxt.entrypoint
def profile(kind):
    _supported()
    return _profile(kind)


@nova.privsep.sys_admin_pctxt.entrypoint
def observe(path, kind, encryption, qualified):
    _supported()
    return _observe(path, kind, encryption, qualified)



def _open(qualified, expected, publication, encryption, passphrase):
    key = b''
    try:
        _check_profile(qualified)
        kind = qualified['kind']
        field = 'policy' if kind == 'plain' else 'header'
        common.exact(expected, ('kind', 'source', 'path', 'identity', 'number',
                                'capacity', field))
        if (expected['kind'] != 'block' or
                publication != contract.publication(expected['source']) or
                publication['raw'] != expected['source'] or
                not isinstance(passphrase, str) or not re.fullmatch(
                    r'(?:[0-9a-f]{2}){1,4096}', passphrase)):
            common.conflict()
        identifier = contract.mapping_uuid(kind, publication['name'],
            expected['header']['uuid'] if kind == 'luks2' else None)
        if _observe(expected['source'], 'block', encryption, qualified) != expected:
            common.conflict()
        _mapping_absent(publication['name'], identifier, '/sys')
        key = passphrase.encode('ascii')
        passphrase = None
        if kind == 'plain':
            policy = contract.plain_resource_policy(qualified['defaults'],
                                                    encryption, expected['capacity'])
            if expected['policy'] != policy:
                common.conflict()
            arguments = ['create', '--key-file=-', '--cipher', policy['cipher'],
                '--key-size', str(policy['key_size']), '--hash', policy['hash'],
                '--batch-mode', publication['name'], expected['path']]
        else:
            arguments = ['open', '--type', 'luks2', '--key-file=-', '--tries', '1',
                '--batch-mode', '--disable-locks', '--disable-external-tokens',
                '--disable-keyring', expected['path'], publication['name']]
        output = _command(qualified, arguments, 4096, value=key)
        key = b''
        if output or _observe(expected['source'], 'block', encryption, qualified) != expected:
            common.conflict()
        return dict(outcome='opened', **_mapping_identity(publication['name'], identifier, '/sys'))
    except Exception:
        raise exception.DeviceMutationConflict() from None
    finally:
        key = b''
        passphrase = None


@nova.privsep.sys_admin_pctxt.entrypoint
def open_mapping(qualified, expected, publication, encryption, passphrase):
    # The only key transport is the existing local privileged IPC. No key is
    # returned, logged, persisted, or accepted in an arbitrary command endpoint.
    try:
        _supported()
        return _open(qualified, expected, publication, encryption, passphrase)
    except Exception:
        raise exception.DeviceMutationConflict() from None
    finally:
        passphrase = None


def _link_observe(publication):
    try:
        if publication != contract.publication(publication['raw']):
            common.conflict()
        path = publication['link']
        try:
            observed = os.lstat(path)
        except FileNotFoundError:
            return dict(state='absent')
        if not stat.S_ISLNK(observed.st_mode):
            common.conflict()
        target = os.readlink(path)
        current = os.lstat(path)
        if ((observed.st_dev, observed.st_ino, observed.st_mode) !=
                (current.st_dev, current.st_ino, current.st_mode) or os.readlink(path) != target):
            common.conflict()
        result = dict(state='symlink', dev=observed.st_dev, ino=observed.st_ino, target=target)
        contract.link_evidence(result, publication)
        return result
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def inspect_link(publication):
    _supported()
    return _link_observe(publication)


@nova.privsep.sys_admin_pctxt.entrypoint
def unlink_raw_link(publication, before):
    try:
        _supported()
        if (before.get('state') != 'symlink' or before.get('target') != publication['raw'] or
                _link_observe(publication) != before):
            common.conflict()
        os.unlink(publication['link'])
        if _link_observe(publication) != {'state': 'absent'}:
            common.conflict()
        return dict(state='absent')
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def publish_link(publication, before):
    try:
        _supported()
        if _link_observe(publication) != before:
            common.conflict()
        if before == {'state': 'absent'}:
            os.symlink(publication['mapper'], publication['link'])
        elif before.get('target') != publication['mapper']:
            common.conflict()
        result = _link_observe(publication)
        if result.get('target') != publication['mapper']:
            common.conflict()
        return result
    except Exception:
        raise exception.DeviceMutationConflict() from None



def _mapping_inventory(root):
    root = Path(root) / 'class/block'
    names = lun_hotplug._inventory_names(root)
    if len(names) > 4096:
        common.conflict()
    result = []
    for name in names:
        node = root / name
        if 'dm' in lun_hotplug._inventory_names(node):
            result.append(dict(name=lun_hotplug._read(node / 'dm/name'),
                uuid=lun_hotplug._read(node / 'dm/uuid'),
                number=list(lun_hotplug._number(node / 'dev'))))
    return result


def _mapping_observation(name, identifier, root):
    if (not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_+:@.-]{1,127}', name) or
            not isinstance(identifier, str) or not identifier.isascii() or
            not 1 <= len(identifier) <= 128):
        common.conflict()
    first = _mapping_inventory(root)
    if first != _mapping_inventory(root):
        common.conflict()
    return [entry for entry in first if entry['name'] == name or entry['uuid'] == identifier]


def _mapping_absent(name, identifier, root):
    if _mapping_observation(name, identifier, root):
        common.conflict()
    return True


def _mapping_identity(name, identifier, root):
    found = _mapping_observation(name, identifier, root)
    if len(found) != 1 or found[0]['name'] != name or found[0]['uuid'] != identifier:
        common.conflict()
    return found[0]


def _mapping_for_number(number, identifier, root):
    if (not isinstance(number, list) or len(number) != 2 or
            any(type(value) is not int or value < 0 for value in number)):
        common.conflict()
    first = _mapping_inventory(root)
    if first != _mapping_inventory(root):
        common.conflict()
    found = [entry for entry in first if entry['number'] == number or entry['uuid'] == identifier]
    if (len(found) != 1 or found[0]['number'] != number or found[0]['uuid'] != identifier or
            identifier != contract.mapping_uuid('plain', found[0]['name'])):
        common.conflict()
    return found[0]


def _source_observation(path):
    if (not isinstance(path, str) or not path.startswith('/dev/') or
            not path.isascii() or '\x00' in path or len(path) > 4096):
        common.conflict()
    def observe():
        link = os.lstat(path)
        if not (stat.S_ISLNK(link.st_mode) or stat.S_ISBLK(link.st_mode)):
            common.conflict()
        device = os.stat(path)
        if not stat.S_ISBLK(device.st_mode):
            common.conflict()
        return dict(source=path, kind='symlink' if stat.S_ISLNK(link.st_mode) else 'block',
            dev=link.st_dev, ino=link.st_ino,
            target=os.readlink(path) if stat.S_ISLNK(link.st_mode) else None,
            resolved=os.path.realpath(path),
            number=[os.major(device.st_rdev), os.minor(device.st_rdev)])
    first = observe()
    if first != observe():
        common.conflict()
    return first


@nova.privsep.sys_admin_pctxt.entrypoint
def plain_mapping(number, identifier):
    try:
        _supported()
        return _mapping_for_number(number, identifier, '/sys')
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def source_observation(path):
    try:
        _supported()
        return _source_observation(path)
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def mapping_absent(publication, identifier):
    try:
        _supported()
        if publication != contract.publication(publication['raw']):
            common.conflict()
        return _mapping_absent(publication['name'], identifier, '/sys')
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def mapping_identity(name, identifier):
    try:
        _supported()
        return _mapping_identity(name, identifier, '/sys')
    except Exception:
        raise exception.DeviceMutationConflict() from None


def _remove_plain(profile, mapping):
    try:
        _check_profile(profile)
        common.exact(mapping, ('name', 'uuid', 'number'))
        if (profile['kind'] != 'plain' or mapping['uuid'] !=
                contract.mapping_uuid('plain', mapping['name']) or
                _mapping_identity(mapping['name'], mapping['uuid'], '/sys') != mapping):
            common.conflict()
        if _command(profile, ['remove', mapping['name']], 4096):
            common.conflict()
        _mapping_absent(mapping['name'], mapping['uuid'], '/sys')
        return dict(outcome='removed', mapping=mapping)
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def remove_plain(profile, mapping):
    _supported()
    return _remove_plain(profile, mapping)


def _unlink_plain(path, expected):
    try:
        if contract.publication(path)['link'] != path:
            common.conflict()
        common.exact(expected, ('state', 'dev', 'ino', 'target'))
        if expected['state'] != 'symlink':
            common.conflict()
        for unused in range(2):
            current = os.lstat(path)
            if (not stat.S_ISLNK(current.st_mode) or
                    dict(state='symlink', dev=current.st_dev, ino=current.st_ino,
                         target=os.readlink(path)) != expected):
                common.conflict()
        os.unlink(path)
        try:
            os.lstat(path)
        except FileNotFoundError:
            return dict(state='absent')
        common.conflict()
    except Exception:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def unlink_plain(path, expected):
    _supported()
    return _unlink_plain(path, expected)
