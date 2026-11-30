# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Finite Linux6.8 candidate observations, never installed-build attestation.

The deployment gate must independently qualify the selected build and module
stability. In particular /proc/crypto cannot prove the synchronous skcipher
request-size filter. No allocation, module load or secret probe belongs here.
"""
import hashlib
import math
import os
import re
import stat
import zlib

from nova.compute import device_mutation_contract as common
from nova import exception
from nova.privsep import ceph_config
from nova.virt.libvirt import firmware_runtime

_MODES = ('legacy', 'crc', 'secure', 'prefer-crc', 'prefer-secure')
_CONFIG = ('KEYS', 'CRYPTO', 'CEPH_LIB', 'CEPH_FS', 'CEPH_FS_POSIX_ACL',
           'CEPH_FSCACHE', 'FS_ENCRYPTION', 'CRYPTO_FIPS', 'SYSFS', 'MODULES')
_NAME = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.()+-]{0,255}')


def _text(text, limit=2 * 1024 * 1024):
    if not isinstance(text, str) or len(text) > limit or '\0' in text:
        common.conflict()
    return text


def crypto(text, mode, dummy_encryption=None):
    """Actual eligible algorithm records, excluding only volatile refcounts."""
    if mode not in _MODES or dummy_encryption not in (None, 'v1', 'v2'):
        common.conflict()
    required = {'cbc(aes)': 'skcipher'}
    if mode != 'legacy':
        required['hmac(sha256)'] = 'shash'
    if mode in ('secure', 'prefer-crc', 'prefer-secure'):
        required['gcm(aes)'] = 'aead'
    if dummy_encryption == 'v2':
        required['hmac(sha512)'] = 'shash'
    selected = []
    records = re.split(r'\n\s*\n', _text(text).strip())
    if len(records) > 4096:
        common.conflict()
    for block in records:
        record = {}
        for line in block.splitlines():
            if ':' not in line:
                common.conflict()
            key, value = (part.strip() for part in line.split(':', 1))
            if not key or key in record or len(key) > 64 or len(value) > 256:
                common.conflict()
            record[key] = value
        name = record.get('name')
        if name not in required:
            continue
        if (record.get('type') != required[name] or
                record.get('selftest') != 'passed' or
                record.get('internal') != 'no' or
                record.get('fips', 'yes') != 'yes' or
                (name == 'cbc(aes)' and record.get('async') != 'no')):
            continue
        for key in ('name', 'driver', 'module'):
            if not _NAME.fullmatch(record.get(key, '')):
                common.conflict()
        if not re.fullmatch(r'-?[0-9]{1,10}', record.get('priority', '')):
            common.conflict()
        if not re.fullmatch(r'[0-9]{1,10}', record.get('refcnt', '')):
            common.conflict()
        expected = {'cbc(aes)': dict(blocksize='16', ivsize='16'),
                    'hmac(sha256)': dict(blocksize='64', digestsize='32'),
                    'hmac(sha512)': dict(blocksize='128', digestsize='64'),
                    'gcm(aes)': dict(blocksize='1', ivsize='12', maxauthsize='16')}[name]
        if any(record.get(key) != value for key, value in expected.items()):
            common.conflict()
        if name == 'cbc(aes)':
            if (not record.get('min keysize', '').isdigit() or
                    not record.get('max keysize', '').isdigit() or
                    not 0 < int(record['min keysize']) <= 16 or
                    not 32 <= int(record['max keysize']) <= 4096):
                common.conflict()
        record.pop('refcnt')
        selected.append(record)
    if set(item['name'] for item in selected) != set(required):
        common.conflict()
    identities = [(item['name'], item['driver']) for item in selected]
    if len(identities) != len(set(identities)):
        common.conflict()
    return sorted(selected, key=lambda item: (item['name'], item['driver']))


def config(text):
    result = {}
    for line in _text(text).splitlines():
        match = re.fullmatch(r'CONFIG_([A-Z0-9_]+)=([ymn])', line)
        absent = re.fullmatch(r'# CONFIG_([A-Z0-9_]+) is not set', line)
        if match or absent:
            name, value = (match[1], match[2]) if match else (absent[1], 'n')
            if name in _CONFIG:
                if name in result:
                    common.conflict()
                result[name] = value
    # Dependent optional Kconfig entries may be absent, never imply enabled.
    for name in _CONFIG:
        result.setdefault(name, 'n')
    if (result['KEYS'] != 'y' or result['CRYPTO'] != 'y' or
            any(result[name] not in ('y', 'm') for name in ('CEPH_LIB', 'CEPH_FS'))):
        common.conflict()
    return result


def modules(text):
    """Loaded module sizes/state; references/users and addresses are dynamic."""
    result = {}
    lines = _text(text).splitlines()
    if len(lines) > 4096:
        common.conflict()
    for line in lines:
        fields = line.split()
        if (len(fields) not in (6, 7) or not _NAME.fullmatch(fields[0]) or
                fields[0] in result or not fields[1].isdigit() or
                not re.fullmatch(r'(?:-|-[0-9]+|[0-9]+)', fields[2]) or
                fields[4] not in ('Live', 'Loading', 'Unloading') or
                not re.fullmatch(r'0x[0-9a-fA-F]{1,16}', fields[5])):
            common.conflict()
        if fields[2] == '-' and fields[3] != '-':
            common.conflict()
        if fields[3] != '-' and not re.fullmatch(
                r'(?:[A-Za-z0-9_-]+,)*(?:\[permanent\],)?', fields[3]):
            common.conflict()
        taint = fields[6] if len(fields) == 7 else None
        if taint is not None and not re.fullmatch(r'\(P?F?C?O?E?K?X?T?N?[-+]?\)', taint):
            common.conflict()
        result[fields[0]] = dict(size=int(fields[1]), state=fields[4], taint=taint)
    return result


def _read(path, limit=2 * 1024 * 1024, magic=0x9fa0):
    pinned = os.open(path, os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW)
    fd = None
    try:
        observed = os.fstat(pinned)
        if not stat.S_ISREG(observed.st_mode) or firmware_runtime._magic(pinned) != magic:
            common.conflict()
        fd = os.open(firmware_runtime._object_path(pinned),
                     os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK)
        reopened = os.fstat(fd)
        if (firmware_runtime._magic(fd) != magic or
                (observed.st_dev, observed.st_ino, observed.st_mode) != (
                    reopened.st_dev, reopened.st_ino, reopened.st_mode)):
            common.conflict()
        data = bytearray()
        while len(data) <= limit:
            chunk = os.read(fd, min(65536, limit + 1 - len(data)))
            if not chunk:
                break
            data.extend(chunk)
        if len(data) > limit:
            common.conflict()
        current = os.fstat(fd)
        if (observed.st_dev, observed.st_ino, observed.st_mode) != (
                current.st_dev, current.st_ino, current.st_mode):
            common.conflict()
        return bytes(data)
    finally:
        if fd is not None:
            os.close(fd)
        os.close(pinned)


def _configuration(release):
    try:
        packed = _read('/proc/config.gz')
    except FileNotFoundError:
        path = '/boot/config-' + release
        with ceph_config._config_fd(path) as (fd, identity, check):
            data = bytearray()
            while len(data) <= 2 * 1024 * 1024:
                chunk = os.read(fd, min(65536, 2 * 1024 * 1024 + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            if len(data) > 2 * 1024 * 1024:
                common.conflict()
            check()
            origin = dict(path=path, identity=identity)
            raw = bytes(data)
    else:
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        raw = decoder.decompress(packed, 2 * 1024 * 1024 + 1)
        if (len(raw) > 2 * 1024 * 1024 or not decoder.eof or
                decoder.unused_data or decoder.unconsumed_tail):
            common.conflict()
        origin = dict(path='/proc/config.gz', identity=None)
    # Kernel build configuration only, never ceph.conf or credential content.
    return dict(origin, sha256=hashlib.sha256(raw).hexdigest(),
                values=config(raw.decode('ascii')))


def _module(name, loaded):
    if not re.fullmatch(r'[A-Za-z0-9_]{1,255}', name):
        common.conflict()
    if loaded is not None and loaded['state'] != 'Live':
        common.conflict()
    base = '/sys/module/' + name
    fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        observed = os.fstat(fd)
        if not stat.S_ISDIR(observed.st_mode) or firmware_runtime._magic(fd) != 0x62656572:
            common.conflict()
        result = dict(name=name, loaded=loaded,
                      identity=dict(dev=observed.st_dev, ino=observed.st_ino))
        for field in ('srcversion', 'version', 'taint', 'initstate'):
            try:
                value = _read(base + '/' + field, limit=512, magic=0x62656572).decode('ascii')
            except FileNotFoundError:
                value = None
            if value is not None:
                if not value.endswith('\n') or '\n' in value[:-1] or '\0' in value:
                    common.conflict()
                value = value[:-1]
            result[field] = value
        if loaded is not None and result['initstate'] != 'live':
            common.conflict()
        # Hold the directory while observing attributes and refuse replacement.
        current = os.stat(base, follow_symlinks=False)
        if (current.st_dev, current.st_ino) != (observed.st_dev, observed.st_ino):
            common.conflict()
        return result
    finally:
        os.close(fd)


def _uname():
    value = os.uname()
    if (value.sysname != 'Linux' or value.machine != 'x86_64' or
            not re.fullmatch(r'6\.8(?:\.[0-9]+)?(?:[-+][A-Za-z0-9_.+-]{1,200})?', value.release)):
        common.conflict()
    _text(value.version, 1024)
    return dict(sysname=value.sysname, machine=value.machine,
                release=value.release, version=value.version)


def _memory():
    page = os.sysconf('SC_PAGE_SIZE')
    lines = re.findall(r'^MemTotal:\s+([0-9]+) kB$', _read('/proc/meminfo').decode('ascii'), re.M)
    if page != 4096 or len(lines) != 1:
        common.conflict()
    kib = int(lines[0])
    if not 0 < kib <= 2**50 or kib % (page // 1024):
        common.conflict()
    scaled = (16 * math.isqrt(kib // (page // 1024))) * (page // 1024)
    if scaled > 2**31 - 1:
        common.conflict()
    return dict(page_size=page, memtotal_kb=kib,
                default_congestion_kb=min(scaled, 262144))


def capture(mode, dummy_encryption=None):
    """Observe fixed candidate inputs; no mount/crypto allocation occurs."""
    try:
        uname = _uname()
        boot = _read('/proc/sys/kernel/random/boot_id', limit=64).decode('ascii')
        if not boot.endswith('\n'):
            common.conflict()
        common.uuid(boot[:-1])
        configuration = _configuration(uname['release'])
        if configuration['values']['SYSFS'] != 'y':
            common.conflict()
        filesystems = _read('/proc/filesystems', limit=65536).decode('ascii')
        if [line.split() for line in filesystems.splitlines()
                if line.split() and line.split()[-1] == 'ceph'] != [['nodev', 'ceph']]:
            common.conflict()
        memory = _memory()
        if dummy_encryption is not None and configuration['values']['FS_ENCRYPTION'] != 'y':
            common.conflict()
        algorithms = crypto(_read('/proc/crypto').decode('ascii'), mode, dummy_encryption)
        if configuration['values']['MODULES'] == 'y':
            loaded = modules(_read('/proc/modules').decode('ascii'))
        elif configuration['values']['MODULES'] == 'n':
            try:
                _read('/proc/modules')
            except FileNotFoundError:
                loaded = {}
            else:
                common.conflict()
        else:
            common.conflict()
        crypto_modules = {item['module'] for item in algorithms if item['module'] != 'kernel'}
        if not crypto_modules <= set(loaded):
            common.conflict()
        names = {'ceph', 'libceph'} | crypto_modules
        if any(configuration['values'][setting] == 'm' and name not in loaded
               for name, setting in (('ceph', 'CEPH_FS'), ('libceph', 'CEPH_LIB'))):
            common.conflict()
        if any(name in loaded and loaded[name]['state'] != 'Live' for name in names):
            common.conflict()
        observed = [_module(name, loaded.get(name)) for name in sorted(names)]
        fips = None
        if configuration['values']['CRYPTO_FIPS'] == 'y':
            fips = _read('/proc/sys/crypto/fips_enabled', limit=8).decode('ascii')
            if fips not in ('0\n', '1\n'):
                common.conflict()
            fips = int(fips.strip())
        if any(item.get('fips') != ('yes' if fips == 1 else None)
               for item in algorithms):
            common.conflict()
        # These are bounded current observations, not an atomic kernel snapshot.
        if (_uname() != uname or _memory() != memory or
                _read('/proc/sys/kernel/random/boot_id', limit=64).decode('ascii') != boot):
            common.conflict()
        return dict(version=1, source='linux:v6.8', mode=mode, uname=uname,
                    dummy_encryption=dummy_encryption,
                    boot_id=boot[:-1], configuration=configuration,
                    filesystem=['nodev', 'ceph'], modules=observed,
                    algorithms=algorithms, fips=fips, **memory)
    except Exception:
        raise exception.DeviceMutationConflict() from None


def revalidate(expected):
    if capture(expected['mode'], expected['dummy_encryption']) != expected:
        common.conflict()
