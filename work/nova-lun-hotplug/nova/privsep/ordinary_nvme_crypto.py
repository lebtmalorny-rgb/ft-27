# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed legacy crypto leaves. No generic argv or private process replies."""
import re
import copy

from nova import exception
from nova.compute import device_mutation_contract as common
import nova.privsep
from nova.privsep import ordinary_crypt
from nova.privsep import ordinary_crypt_process as process

_CODES = (0, 1, 2, 3, 4, 5)


def _profile(value):
    common.exact(value, ('version', 'native_version', 'binary'))
    if (type(value['version']) is not int or value['version'] != 1 or
            value['native_version'] != '2.7.0' or
            ordinary_crypt._binary() != value['binary']):
        common.conflict()


def _name(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.:+-]{0,254}', value):
        common.conflict()


def _path(value):
    if not isinstance(value, str) or not re.fullmatch(
            r'/dev/(?:nvme[0-9]+(?:c[0-9]+)?n[1-9][0-9]*|dm-[0-9]+|'
            r'md[0-9]+|md_[A-Za-z0-9_.-]{1,28}|md/[A-Za-z0-9_][A-Za-z0-9_.:-]{0,127}|'
            r'mapper/[A-Za-z0-9_][A-Za-z0-9_.:+-]{0,254}|'
            r'disk/by-id/os-brick\+dev\+[A-Za-z0-9_.:+-]{1,242})', value):
        common.conflict()


def _arguments(request, passphrase, *, _family='nvme'):
    if _family == 'nvme':
        path_check = _path
    elif _family == 'scsi':
        from nova.privsep import ordinary_nvme_header as reader
        path_check = reader._scsi_path
    else:
        common.conflict()
    common.exact(request, ('version', 'action', 'kind', 'path', 'name', 'cipher', 'key_size'))
    if (type(request['version']) is not int or request['version'] != 1 or
            request['kind'] not in ('luks1', 'luks2', 'plain')):
        common.conflict()
    action = request['action']
    if action != 'plain_open' and (request['cipher'] is not None or request['key_size'] is not None):
        common.conflict()
    if action == 'is_luks' and request['kind'] in ('luks1', 'luks2'):
        path_check(request['path'])
        if request['name'] is not None or passphrase is not None: common.conflict()
        return ['isLuks', '--verbose', request['path']], b''
    if action == 'close':
        _name(request['name'])
        if request['path'] is not None or passphrase is not None: common.conflict()
        return ['remove' if request['kind'] == 'plain' else 'luksClose', request['name']], b''
    if action == 'status':
        _name(request['name'])
        if request['path'] is not None or passphrase is not None: common.conflict()
        return ['status', request['name']], b''
    if (action == 'open' and request['kind'] in ('luks1', 'luks2') or
            action == 'plain_open' and request['kind'] == 'plain'):
        path_check(request['path']); _name(request['name'])
        if not isinstance(passphrase, str) or not re.fullmatch(r'(?:[0-9a-f]{2}){1,4096}', passphrase):
            common.conflict()
        if action == 'open':
            return ['luksOpen', '--key-file=-', request['path'], request['name']], passphrase.encode('ascii')
        arguments = ['create', '--key-file=-']
        cipher, size = request['cipher'], request['key_size']
        if cipher is not None:
            if not isinstance(cipher, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:+-]{0,127}', cipher): common.conflict()
            arguments += ['--cipher', cipher]
        if size is not None:
            if type(size) is not int or not 0 < size <= 65536 or size % 8: common.conflict()
            arguments += ['--key-size', str(size)]
        return arguments + [request['name'], request['path']], passphrase.encode('ascii')
    common.conflict()


def _execute(qualified, request, passphrase=None, *, _family='nvme'):
    """A settled code is not resource absence or permission to format/retry."""
    key = b''
    try:
        ordinary_crypt._supported()
        _profile(qualified)
        arguments, key = _arguments(request, passphrase, _family=_family)
        passphrase = None
        result = process.run([qualified['binary']['path']] + arguments,
            value=key, limit=4096, status_codes=_CODES)
        _profile(qualified)
        common.exact(result, ('version', 'exit_code'))
        if type(result['version']) is not int or result['version'] != 1 or type(result['exit_code']) is not int or result['exit_code'] not in _CODES:
            common.conflict()
        return result
    except BaseException:
        raise exception.DeviceMutationConflict() from None
    finally:
        key = b''
        passphrase = None


@nova.privsep.sys_admin_pctxt.entrypoint
def execute(qualified, request, passphrase=None):
    return _execute(qualified, request, passphrase)


@nova.privsep.sys_admin_pctxt.entrypoint
def candidate():
    try:
        ordinary_crypt._supported()
        # Reuse only the exact binary/version observation, not LUKS2 header or
        # activation policy. The fixed legacy command retains its own grammar.
        observed = ordinary_crypt._profile('luks2')
        return {field: observed[field] for field in ('version', 'native_version', 'binary')}
    except BaseException:
        raise exception.DeviceMutationConflict() from None


def _path_state(path, *, _family='nvme'):
    import os
    import stat
    def capture():
        try:
            link = os.lstat(path)
        except FileNotFoundError:
            link = None
        source = None
        if link is not None:
            if not (stat.S_ISLNK(link.st_mode) or stat.S_ISBLK(link.st_mode)):
                common.conflict()
            source = dict(dev=link.st_dev, ino=link.st_ino, mode=link.st_mode,
                          target=os.readlink(path) if stat.S_ISLNK(link.st_mode) else None)
        resolved = os.path.realpath(path)
        if _family == 'nvme':
            _path(resolved)
        elif _family == 'scsi':
            from nova.privsep import ordinary_nvme_header as header
            header._scsi_path(resolved)
        else:
            common.conflict()
        try:
            device = os.stat(path)
        except FileNotFoundError:
            device = None
        if device is not None:
            if not stat.S_ISBLK(device.st_mode): common.conflict()
            device = dict(dev=device.st_dev, ino=device.st_ino, mode=device.st_mode,
                          number=[os.major(device.st_rdev), os.minor(device.st_rdev)])
        return dict(path=path, resolved=resolved, source=source, device=device)
    before = capture()
    if before != capture(): common.conflict()
    return before


def _paths(path, names, *, _family='nvme'):
    """Fixed public constructor observations; no device FD open or discovery."""
    try:
        ordinary_crypt._supported()
        if _family == 'scsi':
            from nova.privsep import ordinary_nvme_header as reader
            reader._scsi_path(path)
        elif _family == 'nvme':
            _path(path)
        else:
            common.conflict()
        if type(names) is not list or not 1 <= len(names) <= 3 or len(set(names)) != len(names):
            common.conflict()
        for name in names: _name(name)
        result = dict(version=1, source=_path_state(path, _family=_family),
            candidates=[_path_state('/dev/mapper/' + name, _family=_family) for name in names])
        if result != dict(version=1, source=_path_state(path, _family=_family),
                candidates=[_path_state('/dev/mapper/' + name, _family=_family) for name in names]):
            common.conflict()
        return result
    except BaseException:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def paths(path, names):
    return _paths(path, names)


@nova.privsep.sys_admin_pctxt.entrypoint
def paths_scsi(path, names):
    return _paths(path, names, _family='scsi')


@nova.privsep.sys_admin_pctxt.entrypoint
def prepare_scsi_link(ready):
    """One no-clobber raw publication after an owned successful connector."""
    import os
    import stat
    from os_brick import utils
    from nova.privsep import ordinary_nvme_header as reader
    try:
        ordinary_crypt._supported()
        reader.validate_scsi_ready(ready)
        raw = ready['source']['path']
        path = utils._symlink_name_from_device_path(raw)
        reader._scsi_path(path)
        if utils._device_path_from_symlink(path) != raw:
            common.conflict()
        if not reader.same(reader._current_ready(raw, ready, 'scsi'), ready):
            common.conflict()
        before = _path_state(path, _family='scsi')
        if before['source'] is None:
            if before['device'] is not None:
                common.conflict()
            os.symlink(ready['source']['resolved'], path)
            after = _path_state(path, _family='scsi')
        else:
            after = before
        if (after['source'] is None or not stat.S_ISLNK(after['source']['mode']) or
                after['source']['target'] != ready['source']['resolved'] or
                after['resolved'] != ready['source']['resolved'] or
                after['device'] != ready['source']['device'] or
                not reader.same(reader._current_ready(raw, ready, 'scsi'), ready) or
                _path_state(path, _family='scsi') != after):
            common.conflict()
        return after
    except BaseException:
        raise exception.DeviceMutationConflict() from None


def _mapping(name, kind, root):
    from pathlib import Path
    from nova.privsep import lun_hotplug as sysfs, ordinary_dm
    _name(name)
    if len(name) >= 128 or kind not in ('plain', 'luks1', 'luks2'): common.conflict()
    root = Path(root)
    def capture():
        inventory = ordinary_crypt._mapping_inventory(root)
        found = [entry for entry in inventory if entry['name'] == name]
        if not found: return None
        if len(found) != 1: common.conflict()
        selected = found[0]
        identifier = selected['uuid']
        actual = kind
        if kind == 'plain':
            expected = ('CRYPT-PLAIN-' + name)[:128]
        else:
            prefixes = [value for value in ('luks1', 'luks2') if identifier.startswith('CRYPT-' + value.upper() + '-')]
            if len(prefixes) != 1: common.conflict()
            actual = prefixes[0]
            prefix = 'CRYPT-' + actual.upper() + '-'
            header = identifier[len(prefix):len(prefix) + 32]
            if not re.fullmatch('[0-9a-f]{32}', header): common.conflict()
            expected = (prefix + header + '-' + name)[:128]
        if identifier != expected: common.conflict()
        number = selected['number']
        node = (root / 'dev/block' / ('%s:%s' % tuple(number))).resolve(strict=True)
        if (list(sysfs._number(node / 'dev')) != number or
                sysfs._read(node / 'dm/name') != name or sysfs._read(node / 'dm/uuid') != identifier):
            common.conflict()
        table = ordinary_dm.active_table(identifier, number)
        if table['number'] != number or table['uuid'] != identifier or len(table['segments']) != 1:
            common.conflict()
        segment = table['segments'][0]
        sectors = int(sysfs._read(node / 'size'))
        if segment['kind'] != 'crypt' or segment['start'] != 0 or segment['sectors'] != sectors or sectors <= 0:
            common.conflict()
        slaves = sysfs._inventory_names(node / 'slaves')
        if len(slaves) != 1: common.conflict()
        raw = (node / 'slaves' / slaves[0]).resolve(strict=True)
        raw_number = list(sysfs._number(raw / 'dev'))
        if ((root / 'dev/block' / ('%s:%s' % tuple(raw_number))).resolve(strict=True) != raw or
                raw_number != segment['number']):
            common.conflict()
        raw_sectors = int(sysfs._read(raw / 'size'))
        if raw_sectors <= 0 or segment['offset'] + segment['sectors'] > raw_sectors:
            common.conflict()
        return dict(version=1, format=actual, mapping=selected, table=table,
                    raw=dict(number=raw_number, sysfs=str(raw), sectors=raw_sectors))
    result = capture()
    if result != capture(): common.conflict()
    return result


@nova.privsep.sys_admin_pctxt.entrypoint
def mapping(name, kind):
    try:
        ordinary_crypt._supported()
        return _mapping(name, kind, '/sys')
    except BaseException:
        raise exception.DeviceMutationConflict() from None


def _scsi_header(qualified, ready, encryption):
    from nova.privsep import ordinary_nvme_header as reader
    reader.validate_scsi_ready(ready)
    path = ready['source']['path']
    def check():
        _profile(qualified)
        if not reader.same(reader._current_ready(path, ready, 'scsi'), ready):
            common.conflict()
    check()
    proof = reader.inspect_scsi(path, ready, encryption)
    reader.validate_scsi(proof, encryption)
    if not reader.same(proof['ready'], ready): common.conflict()
    check()
    if proof['kind'] == 'luks1':
        kind, public, identifier = 'luks1', proof['header'], proof['uuid']
    elif proof['signature'] == 'luks2':
        kind = 'luks2'
        def capture():
            raw = None
            try:
                check()
                raw = process.run([qualified['binary']['path'], '--disable-locks', '--type',
                    'luks2', 'luksDump', '--dump-json-metadata', ready['source']['resolved']], limit=4 * 1024 * 1024)
                check()
                identifier = process.run([qualified['binary']['path'], '--disable-locks',
                    '--type', 'luks2', 'luksUUID', ready['source']['resolved']], limit=128).decode('ascii').strip()
                check()
                return ordinary_crypt.public_luks2(raw.decode('utf-8'), identifier, proof['capacity'], encryption)
            finally:
                raw = None
        public = capture()
        if capture() != public: common.conflict()
        identifier = public['uuid']
    else:
        common.conflict()  # No initialization or signature-only fallback.
    if reader.inspect_scsi(path, ready, encryption) != proof: common.conflict()
    check()
    return dict(version=2, ready=ready, capacity=proof['capacity'], format=kind,
                header=public, uuid=identifier)


@nova.privsep.sys_admin_pctxt.entrypoint
def scsi_header(qualified, ready, encryption):
    try:
        ordinary_crypt._supported()
        return _scsi_header(qualified, ready, encryption)
    except BaseException:
        raise exception.DeviceMutationConflict() from None


def _scsi_plain(qualified, ready, encryption):
    from nova.privsep import ordinary_nvme_header as reader
    reader.validate_scsi_ready(ready)
    _profile(qualified)
    if not reader.same(reader._current_ready(ready['source']['path'], ready, 'scsi'), ready):
        common.conflict()
    compiled = ordinary_crypt._profile('plain')
    common.exact(compiled, ('version', 'native_version', 'kind', 'binary', 'defaults'))
    if (type(compiled['version']) is not int or compiled['version'] != 1 or
            compiled['native_version'] != qualified['native_version'] or compiled['kind'] != 'plain' or
            compiled['binary'] != qualified['binary']):
        common.conflict()
    policy = ordinary_crypt.contract.plain_policy(compiled['defaults'], encryption)
    for unused in range(2):
        _profile(qualified)
        if not reader.same(reader._current_ready(ready['source']['path'], ready, 'scsi'), ready):
            common.conflict()
    return dict(version=2, ready=ready, capacity=ready['evidence']['graph']['sectors'] * 512,
                format='plain', header=policy, uuid=None)


@nova.privsep.sys_admin_pctxt.entrypoint
def scsi_plain(qualified, ready, encryption):
    try:
        ordinary_crypt._supported()
        return _scsi_plain(qualified, ready, encryption)
    except BaseException:
        raise exception.DeviceMutationConflict() from None


def _resize_observation(qualified, path, ready, binding, encryption, capacity, *, _family='nvme'):
    from nova.privsep import ordinary_nvme_header as reader
    _profile(qualified)
    if _family == 'nvme':
        _path(path)
    elif _family == 'scsi':
        reader.validate_scsi_ready(ready)
        reader._scsi_path(path)
    else:
        common.conflict()
    if (type(capacity) is not int or not 0 < capacity < 2 ** 64 or capacity % 512 or
            binding['format'] not in ('luks1', 'luks2') or
            ready['source']['path'] != path):
        common.conflict()
    name, kind = binding['mapping']['name'], binding['format']
    def check():
        _profile(qualified)
        if (not reader.same(reader._current_ready(path, ready, _family), ready) or
                _mapping(name, kind, '/sys') != binding):
            common.conflict()
    check()
    if _family == 'scsi':
        proof = reader.inspect_scsi(path, ready, encryption)
        reader.validate_scsi(proof, encryption)
        identifier = proof['uuid']
    else:
        observed = reader.inspect_resize(path, ready, encryption)
        common.exact(observed, ('version', 'proof', 'uuid'))
        if type(observed['version']) is not int or observed['version'] != 1: common.conflict()
        proof = observed['proof']
        reader.validate(proof, encryption)
        identifier = observed['uuid']
    if (proof['capacity'] != capacity or not reader.same(proof['ready'], ready) or
            binding['raw']['number'] != ready['source']['device']['number'] or
            binding['raw']['sysfs'] != ready['node']['path'] or
            binding['raw']['sectors'] * 512 != capacity):
        common.conflict()
    check()
    if kind == 'luks1':
        if proof['kind'] != 'luks1': common.conflict()
        public = proof['header']
        common.uuid(identifier)
        offset, iv, sector_size = public['payload_sector'], 0, 512
        cipher, bits = public['cipher'] + '-' + public['mode'], public['key_bytes'] * 8
    else:
        if proof['signature'] != 'luks2' or identifier is not None: common.conflict()
        resolved = ready['source']['resolved']
        raw = None
        try:
            check()
            raw = process.run([qualified['binary']['path'], '--disable-locks', '--type',
                'luks2', 'luksDump', '--dump-json-metadata', resolved], limit=4 * 1024 * 1024)
            check()
            identifier = process.run([qualified['binary']['path'], '--disable-locks',
                '--type', 'luks2', 'luksUUID', resolved], limit=128).decode('ascii').strip()
            check()
            public = ordinary_crypt.public_luks2(raw.decode('utf-8'), identifier, capacity, encryption)
        finally:
            raw = None
        if _family == 'nvme' and not public['dynamic']: common.conflict()
        offset, iv, sector_size = public['offset'], public['iv_offset'], public['sector_size']
        cipher, bits = public['cipher'], public['key_size']
    expected_uuid = ('CRYPT-' + kind.upper() + '-' + identifier.replace('-', '') + '-' + name)[:128]
    segments = binding['table']['segments']
    if len(segments) != 1: common.conflict()
    segment = segments[0]
    sectors = public['sectors'] if kind == 'luks2' and _family == 'scsi' else capacity // 512 - offset
    sector_options = [value for value in segment['options'] if value.startswith('sector_size:')]
    if (binding['mapping']['uuid'] != expected_uuid or
            segment['kind'] != 'crypt' or segment['start'] != 0 or
            segment['number'] != binding['raw']['number'] or
            segment['offset'] != offset or segment['iv_offset'] != iv or
            segment['cipher'] != cipher or segment['key_size'] != bits or
            sectors < segment['sectors'] or sectors <= 0 or sectors * 512 % sector_size or
            'iv_large_sectors' in segment['options'] or
            sector_options not in ([['sector_size:512'], []] if sector_size == 512 else [[f'sector_size:{sector_size}']])):
        common.conflict()
    check()
    return dict(version=2 if _family == 'scsi' else 1, ready=ready, capacity=capacity, binding=binding,
                header=public, uuid=identifier, sectors=sectors)


@nova.privsep.sys_admin_pctxt.entrypoint
def scsi_observation(qualified, ready, binding, encryption):
    """Current SCSI/raw/header mapping identity, with no resize authority."""
    try:
        from nova.privsep import ordinary_nvme_header as reader
        ordinary_crypt._supported()
        reader.validate_scsi_ready(ready)
        if binding['format'] == 'plain':
            public = _scsi_plain(qualified, ready, encryption)
            name = binding['mapping']['name']
            if _mapping(name, 'plain', '/sys') != binding:
                common.conflict()
            segment = binding['table']['segments'][0]
            if (binding['raw']['number'] != ready['source']['device']['number'] or
                    binding['raw']['sysfs'] != ready['node']['path'] or
                    binding['raw']['sectors'] * 512 != public['capacity'] or
                    segment['kind'] != 'crypt' or segment['start'] != 0 or
                    segment['offset'] != 0 or segment['iv_offset'] != 0 or
                    segment['number'] != binding['raw']['number'] or
                    segment['options'] not in ([], ['sector_size:512']) or
                    not 0 < segment['sectors'] <= binding['raw']['sectors'] or
                    any(public['header'][key] != segment[key] for key in ('cipher', 'key_size'))):
                common.conflict()
            if _scsi_plain(qualified, ready, encryption) != public or _mapping(name, 'plain', '/sys') != binding:
                common.conflict()
            return dict(version=2, ready=ready, capacity=public['capacity'], binding=binding,
                header=public['header'], uuid=None, sectors=public['capacity'] // 512)
        return _resize_observation(qualified, ready['source']['path'], ready, binding,
            encryption, ready['evidence']['graph']['sectors'] * 512, _family='scsi')
    except BaseException:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def resize_observation(qualified, path, ready, binding, encryption, capacity):
    """Owned selected-resource reads; no unchecked generic block opener."""
    try:
        ordinary_crypt._supported()
        return _resize_observation(qualified, path, ready, binding, encryption, capacity)
    except BaseException:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def resize_mapping(qualified, expected, encryption, passphrase):
    """One fixed cryptsetup resize. Intrinsic keyring/native effects are owned."""
    key = b''
    try:
        ordinary_crypt._supported()
        common.exact(expected, ('version', 'ready', 'capacity', 'binding', 'header', 'uuid', 'sectors'))
        if not isinstance(passphrase, str) or not re.fullmatch(r'(?:[0-9a-f]{2}){1,4096}', passphrase):
            common.conflict()
        path, binding = expected['ready']['source']['path'], expected['binding']
        before = _resize_observation(qualified, path, expected['ready'], binding,
                                     encryption, expected['capacity'])
        if before != expected: common.conflict()
        key = passphrase.encode('ascii')
        passphrase = None
        result = process.run([qualified['binary']['path'], '--disable-locks',
            '--disable-external-tokens', '--batch-mode', '--key-file=-',
            '--size', str(before['sectors']), 'resize', binding['mapping']['name']],
            value=key, limit=4096, status_codes=_CODES)
        key = b''
        common.exact(result, ('version', 'exit_code'))
        if (type(result['version']) is not int or result['version'] != 1 or
                type(result['exit_code']) is not int or result['exit_code'] != 0):
            common.conflict()
        _profile(qualified)
        current = _mapping(binding['mapping']['name'], binding['format'], '/sys')
        if current is None: common.conflict()
        after = _resize_observation(qualified, path, before['ready'], current,
                                    encryption, before['capacity'])
        allowed = copy.deepcopy(before)
        allowed['binding']['table']['event'] = after['binding']['table']['event']
        allowed['binding']['table']['segments'][0]['sectors'] = before['sectors']
        if after != allowed: common.conflict()
        return after
    except BaseException:
        raise exception.DeviceMutationConflict() from None
    finally:
        key = b''
        passphrase = None


@nova.privsep.sys_admin_pctxt.entrypoint
def close(qualified, kind, name, expected):
    """One fixed close, exact target before entry and kernel absence afterward."""
    try:
        ordinary_crypt._supported()
        if _mapping(name, kind, '/sys') != expected: common.conflict()
        result = execute(qualified, dict(version=1, action='close', kind=kind,
            name=name, path=None, cipher=None, key_size=None))
        if result['exit_code'] not in (0, 4) or _mapping(name, kind, '/sys') is not None:
            common.conflict()
        return result
    except BaseException:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def close_scsi(qualified, expected, encryption):
    """One SCSI close after fresh raw/header/crypt proof; never cleanup."""
    from nova.privsep import ordinary_nvme_header as reader
    try:
        ordinary_crypt._supported()
        common.exact(expected, ('version', 'ready', 'capacity', 'binding', 'header', 'uuid', 'sectors'))
        if type(expected['version']) is not int or expected['version'] != 2:
            common.conflict()
        ready, binding = expected['ready'], expected['binding']
        if scsi_observation(qualified, ready, binding, encryption) != expected:
            common.conflict()
        kind, name = binding['format'], binding['mapping']['name']
        result = execute(qualified, dict(version=1, action='close', kind=kind,
            name=name, path=None, cipher=None, key_size=None))
        if (result['exit_code'] not in (0, 4) or _mapping(name, kind, '/sys') is not None or
                not reader.same(reader._current_ready(ready['source']['path'], ready, 'scsi'), ready)):
            common.conflict()
        return result
    except BaseException:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def open_mapping_scsi(qualified, request, expected, encryption, passphrase):
    """One fixed SCSI open, with no format or exception-driven cleanup."""
    try:
        ordinary_crypt._supported()
        common.exact(expected, ('version', 'ready', 'capacity', 'format', 'header', 'uuid'))
        plain = request.get('action') == 'plain_open' and request.get('kind') == 'plain'
        if (type(expected['version']) is not int or expected['version'] != 2 or
                not plain and (request.get('action') != 'open' or request.get('kind') not in ('luks1', 'luks2'))):
            common.conflict()
        current_header = _scsi_plain if plain else _scsi_header
        ready = expected['ready']
        if plain and (request['cipher'] != encryption.get('cipher') or request['key_size'] != encryption.get('key_size')):
            common.conflict()
        if (request['path'] != ready['source']['path'] or
                _mapping(request['name'], request['kind'], '/sys') is not None or
                current_header(qualified, ready, encryption) != expected):
            common.conflict()
        result = _execute(qualified, request, passphrase, _family='scsi')
        passphrase = None
        if result['exit_code'] != 0: common.conflict()
        binding = _mapping(request['name'], request['kind'], '/sys')
        if binding is None or binding['format'] != expected['format']:
            common.conflict()
        observed = scsi_observation(qualified, ready, binding, encryption)
        if (any(observed[k] != expected[k] for k in ('ready', 'capacity', 'header', 'uuid')) or
                plain and binding['table']['segments'][0]['sectors'] != observed['capacity'] // 512 or
                current_header(qualified, ready, encryption) != expected):
            common.conflict()
        return binding
    except BaseException:
        raise exception.DeviceMutationConflict() from None
    finally:
        passphrase = None


@nova.privsep.sys_admin_pctxt.entrypoint
def open_mapping(qualified, request, expected_ready, passphrase):
    """One legacy open/create; no error-driven initialization or cleanup."""
    from nova.privsep import ordinary_nvme_header as header
    try:
        ordinary_crypt._supported()
        if request.get('action') not in ('open', 'plain_open'): common.conflict()
        if (request['path'] != expected_ready['source']['path'] or
                not header.same(header._ready(request['path']), expected_ready) or
                _mapping(request['name'], request['kind'], '/sys') is not None):
            common.conflict()
        result = execute(qualified, request, passphrase)
        passphrase = None
        if result['exit_code'] != 0: common.conflict()
        if not header.same(header._ready(request['path']), expected_ready): common.conflict()
        binding = _mapping(request['name'], request['kind'], '/sys')
        if binding is None or binding['raw']['number'] != expected_ready['source']['device']['number']:
            common.conflict()
        segment = binding['table']['segments'][0]
        if (request['cipher'] is not None and request['cipher'] != segment['cipher'] or
                request['key_size'] is not None and request['key_size'] != segment['key_size']):
            common.conflict()
        return binding
    except BaseException:
        raise exception.DeviceMutationConflict() from None
    finally:
        passphrase = None


def _link_context(path, binding, kind, ready, *, _family='nvme'):
    from os_brick import utils
    from nova.privsep import ordinary_nvme_header as header
    raw = ready['source']['path']
    if _family == 'scsi':
        header.validate_scsi_ready(ready)
        header._scsi_path(raw); header._scsi_path(path)
        if (binding['raw']['number'] != ready['source']['device']['number'] or
                binding['raw']['sysfs'] != ready['node']['path'] or
                binding['raw']['sectors'] != ready['evidence']['graph']['sectors']):
            common.conflict()
    elif _family == 'nvme':
        _path(raw); _path(path)
    else:
        common.conflict()
    if (utils._symlink_name_from_device_path(raw) != path or
            utils._device_path_from_symlink(path) != raw or
            not header.same(header._current_ready(raw, ready, _family), ready) or
            _mapping(binding['mapping']['name'], kind, '/sys') != binding):
        common.conflict()


def _unlink_link(path, before, binding, kind, ready, *, _family='nvme'):
    import os
    import stat
    try:
        ordinary_crypt._supported()
        _link_context(path, binding, kind, ready, _family=_family)
        if (before['path'] != path or before['source'] is None or
                not stat.S_ISLNK(before['source']['mode']) or
                before['source']['target'] != ready['source']['resolved'] or
                before['device'] != ready['source']['device'] or _path_state(path, _family=_family) != before):
            common.conflict()
        os.unlink(path)
        after = _path_state(path, _family=_family)
        if after['source'] is not None or after['device'] is not None: common.conflict()
        if _family == 'scsi':
            _link_context(path, binding, kind, ready, _family=_family)
        return after
    except BaseException:
        raise exception.DeviceMutationConflict() from None


def _publish_link(path, before, binding, kind, ready, *, _family='nvme'):
    import os
    import stat
    try:
        ordinary_crypt._supported()
        _link_context(path, binding, kind, ready, _family=_family)
        if (before['path'] != path or before['source'] is not None or
                before['device'] is not None or _path_state(path, _family=_family) != before):
            common.conflict()
        target = '/dev/mapper/' + binding['mapping']['name']
        os.symlink(target, path)
        after = _path_state(path, _family=_family)
        if (after['source'] is None or not stat.S_ISLNK(after['source']['mode']) or
                after['source']['target'] != target or after['device'] is None or
                after['device']['number'] != binding['mapping']['number'] or
                _mapping(binding['mapping']['name'], kind, '/sys') != binding):
            common.conflict()
        if _family == 'scsi':
            _link_context(path, binding, kind, ready, _family=_family)
        return after
    except BaseException:
        raise exception.DeviceMutationConflict() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def unlink_link(path, before, binding, kind, ready):
    return _unlink_link(path, before, binding, kind, ready)


@nova.privsep.sys_admin_pctxt.entrypoint
def publish_link(path, before, binding, kind, ready):
    return _publish_link(path, before, binding, kind, ready)


@nova.privsep.sys_admin_pctxt.entrypoint
def unlink_scsi_link(path, before, binding, kind, ready):
    return _unlink_link(path, before, binding, kind, ready, _family='scsi')


@nova.privsep.sys_admin_pctxt.entrypoint
def publish_scsi_link(path, before, binding, kind, ready):
    return _publish_link(path, before, binding, kind, ready, _family='scsi')


@nova.privsep.sys_admin_pctxt.entrypoint
def unlink_scsi_removed_link(ready, before, closed):
    """Final link only, after the owner's positive raw-removal observation."""
    import os
    import stat
    from os_brick import utils
    from nova.privsep import ordinary_nvme_header as reader
    try:
        ordinary_crypt._supported()
        reader.validate_scsi_ready(ready)
        path, raw = before['path'], ready['source']['path']
        reader._scsi_path(path)
        if (utils._symlink_name_from_device_path(raw) != path or
                utils._device_path_from_symlink(path) != raw or before['source'] is None or
                not stat.S_ISLNK(before['source']['mode'])):
            common.conflict()
        if closed is None:
            if before['source']['target'] != ready['source']['resolved'] or before['device'] != ready['source']['device']:
                common.conflict()
        else:
            name, kind = closed['mapping']['name'], closed['format']
            if (closed['raw']['number'] != ready['source']['device']['number'] or
                    closed['raw']['sysfs'] != ready['node']['path'] or
                    closed['raw']['sectors'] != ready['evidence']['graph']['sectors'] or
                    before['source']['target'] != '/dev/mapper/' + name or
                    before['device']['number'] != closed['mapping']['number'] or
                    _mapping(name, kind, '/sys') is not None):
                common.conflict()
        current = _path_state(path, _family='scsi')
        if current['source'] != before['source'] or current['device'] is not None:
            common.conflict()
        os.unlink(path)
        after = _path_state(path, _family='scsi')
        if after != dict(path=path, resolved=path, source=None, device=None):
            common.conflict()
        return after
    except BaseException:
        raise exception.DeviceMutationConflict() from None


def _unused(ready):
    from pathlib import Path
    from nova.privsep import lun_hotplug as sysfs, ordinary_nvme_header as header
    current = header._ready(ready['source']['path'])
    if not header.same(current, ready): common.conflict()
    if sysfs._inventory_names(Path(current['node']['path']) / 'holders'):
        common.conflict()


def _zero(proof):
    from nova.privsep import ordinary_nvme_header as header
    header.validate(proof, {})
    if (type(proof['version']) is not int or proof['version'] != 1 or
            proof['kind'] != 'zero_regions' or proof['signature'] is not None or proof['header'] is not None or
            type(proof['capacity']) is not int or not header._OFFSETS[-1] + 4096 <= proof['capacity'] < 2 ** 64 or
            proof['offsets'] != list(header._OFFSETS)):
        common.conflict()
    _path(proof['ready']['source']['path'])


def _zero_scsi(proof):
    from nova.privsep import ordinary_nvme_header as header
    header.validate_scsi(proof, {})
    if (proof['kind'] != 'zero_regions' or proof['signature'] is not None or
            proof['header'] is not None or proof['uuid'] is not None or
            proof['offsets'] != list(header._OFFSETS) or
            proof['capacity'] < header._OFFSETS[-1] + 4096):
        common.conflict()


def _unused_scsi(ready):
    from pathlib import Path
    from nova.privsep import lun_hotplug as sysfs, ordinary_nvme_header as header
    header.validate_scsi_ready(ready)
    current = header._current_ready(ready['source']['path'], ready, 'scsi')
    if not header.same(current, ready): common.conflict()
    if sysfs._inventory_names(Path(current['node']['path']) / 'holders'):
        common.conflict()


def _initialize(qualified, kind, expected, encryption, passphrase, *, scsi=False):
    """Fixed family-specific proof; no public caller-controlled command."""
    from nova.privsep import ordinary_nvme_header as header
    key = b''
    try:
        zero, unused = (_zero_scsi, _unused_scsi) if scsi else (_zero, _unused)
        inspect = header.inspect_scsi if scsi else header.inspect
        validate = header.validate_scsi if scsi else header.validate
        ordinary_crypt._supported(); _profile(qualified); zero(expected)
        if kind not in ('luks1', 'luks2'): common.conflict()
        common.exact(encryption, ('cipher', 'key_size'))
        if not isinstance(passphrase, str) or not re.fullmatch(r'(?:[0-9a-f]{2}){1,4096}', passphrase):
            common.conflict()
        ready = expected['ready']; path = ready['source']['path']
        arguments = ['--batch-mode', 'luksFormat', '--type', kind, '--key-file=-']
        cipher, size = encryption['cipher'], encryption['key_size']
        if cipher is not None:
            if not isinstance(cipher, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:+-]{0,127}', cipher): common.conflict()
            arguments += ['--cipher', cipher]
        if size is not None:
            if type(size) is not int or not 0 < size <= 65536 or size % 8: common.conflict()
            arguments += ['--key-size', str(size)]
        unused(ready)
        fresh = inspect(path, ready, encryption)
        zero(fresh)
        if (not header.same(fresh['ready'], ready) or
                {k: v for k, v in fresh.items() if k != 'ready'} !=
                {k: v for k, v in expected.items() if k != 'ready'}):
            common.conflict()
        unused(ready)
        key = passphrase.encode('ascii'); passphrase = None
        result = process.run([qualified['binary']['path']] + arguments + [path],
            value=key, limit=4096, status_codes=_CODES)
        key = b''
        _profile(qualified)
        if (result != dict(version=1, exit_code=0) or type(result.get('exit_code')) is not int or
                type(result.get('version')) is not int):
            common.conflict()
        unused(ready)
        after = inspect(path, ready, encryption)
        validate(after, encryption)
        if (after['kind'] != ('luks1' if kind == 'luks1' else 'recognized_header') or
                after['signature'] != kind):
            common.conflict()
        return dict(version=2 if scsi else 1, format=kind, header=after)
    except BaseException:
        raise exception.DeviceMutationConflict() from None
    finally:
        key = b''
        passphrase = None


@nova.privsep.sys_admin_pctxt.entrypoint
def initialize(qualified, kind, expected, encryption, passphrase):
    """NVMe initialization with the original fixed v1 proof contract."""
    return _initialize(qualified, kind, expected, encryption, passphrase)


@nova.privsep.sys_admin_pctxt.entrypoint
def initialize_scsi(qualified, kind, expected, encryption, passphrase):
    """SCSI initialization retains the complete v2 transport graph proof."""
    return _initialize(qualified, kind, expected, encryption, passphrase, scsi=True)
