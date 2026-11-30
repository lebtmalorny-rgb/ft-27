# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Pure finite candidate schema for the needed Ceph mount child.

No runtime qualification bit, credential, arbitrary command or observation I/O.
Actual selected source/build equivalence remains the deployment qualification.
"""
import math
import re
import stat

from nova.compute import ceph_mount_options as options
from nova.compute import device_mutation_contract as common
from nova.privsep import ceph_config
from nova.privsep import ceph_kernel


def _integer(value, low=0, high=2**64 - 1):
    if type(value) is not int or not low <= value <= high:
        common.conflict()


def _text(value, maximum=4096):
    if not isinstance(value, str) or len(value.encode('utf-8')) > maximum or '\0' in value:
        common.conflict()


def _hash(value, length=64):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{%d}' % length, value):
        common.conflict()


def _identity(value):
    common.exact(value, ('dev', 'ino', 'mode', 'uid', 'gid', 'size', 'mtime_ns', 'ctime_ns'))
    for key in value:
        _integer(value[key], 1 if key in ('ino', 'size') else 0)
    if (not stat.S_ISREG(value['mode']) or value['mode'] > 0xffff or
            value['uid'] != 0 or value['gid'] >= 2**32 or value['mode'] & 0o022 or
            value['size'] > 4 * 1024 * 1024):
        common.conflict()


def configuration(value):
    common.exact(value, ('version', 'explicit', 'requested_cluster', 'selection',
        'profile', 'absent', 'path', 'cluster', 'identity', 'fsid'))
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    selected = value['selection']
    common.exact(selected, ('version', 'explicit', 'cluster', 'environment', 'cwd', 'candidates'))
    common.exact(selected['environment'], ('HOME', 'CEPH_CONF'))
    if (selected != ceph_config.selection(value['explicit'], value['requested_cluster'],
            selected['environment'], selected['cwd']) or value['path'] not in selected['candidates'] or
            value['cluster'] != ceph_config.cluster_for(selected, value['path']) or
            value['absent'] != selected['candidates'][:selected['candidates'].index(value['path'])]):
        common.conflict()
    common.uuid(value['fsid'])
    if value['fsid'] == '00000000-0000-0000-0000-000000000000':
        common.conflict()
    _identity(value['identity'])
    profile = value['profile']
    common.exact(profile, ('version', 'git', 'release', 'release_type', 'binary'))
    if profile['version'] != '19.2.0':
        common.conflict()
    _hash(profile['git'], 40)
    for name in ('release', 'release_type'):
        if not isinstance(profile[name], str) or not re.fullmatch('[a-z]{1,64}', profile[name]):
            common.conflict()
    binary = profile['binary']
    common.exact(binary, ('path', 'dev', 'ino', 'size', 'mtime_ns', 'ctime_ns', 'sha256'))
    if binary['path'] not in ('/usr/bin/ceph-conf', '/bin/ceph-conf'):
        common.conflict()
    for key in ('dev', 'ino', 'size', 'mtime_ns', 'ctime_ns'):
        _integer(binary[key], 1 if key in ('ino', 'size') else 0)
    if binary['size'] > 64 * 1024 * 1024:
        common.conflict()
    _hash(binary['sha256'])


def kernel(value):
    common.exact(value, ('version', 'source', 'mode', 'dummy_encryption', 'uname', 'boot_id',
        'configuration', 'filesystem', 'modules', 'algorithms', 'fips', 'page_size',
        'memtotal_kb', 'default_congestion_kb'))
    if (type(value['version']) is not int or value['version'] != 1 or
            value['source'] != 'linux:v6.8' or value['filesystem'] != ['nodev', 'ceph']):
        common.conflict()
    common.uuid(value['boot_id'])
    uname = value['uname']
    common.exact(uname, ('sysname', 'machine', 'release', 'version'))
    if (uname['sysname'] != 'Linux' or uname['machine'] != 'x86_64' or
            not isinstance(uname['release'], str) or not re.fullmatch(
                r'6\.8(?:\.[0-9]+)?(?:[-+][A-Za-z0-9_.+-]{1,200})?', uname['release'])):
        common.conflict()
    _text(uname['version'], 1024)
    build = value['configuration']
    common.exact(build, ('path', 'identity', 'sha256', 'values'))
    _hash(build['sha256'])
    if build['path'] == '/proc/config.gz':
        if build['identity'] is not None:
            common.conflict()
    elif build['path'] == '/boot/config-' + uname['release']:
        _identity(build['identity'])
    else:
        common.conflict()
    common.exact(build['values'], ceph_kernel._CONFIG)
    if (any(setting not in ('y', 'm', 'n') for setting in build['values'].values()) or
            ceph_kernel.config('\n'.join('CONFIG_%s=%s' % pair for pair in build['values'].items())) != build['values'] or
            build['values']['SYSFS'] != 'y' or build['values']['MODULES'] not in ('y', 'n')):
        common.conflict()
    _integer(value['page_size'], 4096, 4096)
    _integer(value['memtotal_kb'], 4, 2**50)
    _integer(value['default_congestion_kb'], 0, 262144)
    if (value['memtotal_kb'] % 4 or value['default_congestion_kb'] !=
            min(64 * math.isqrt(value['memtotal_kb'] // 4), 262144)):
        common.conflict()
    algorithms = value['algorithms']
    if not isinstance(algorithms, list) or not 1 <= len(algorithms) <= 4096:
        common.conflict()
    blocks = []
    for item in algorithms:
        if not isinstance(item, dict) or not 1 <= len(item) <= 32 or 'refcnt' in item:
            common.conflict()
        common_fields = ('name', 'driver', 'module', 'priority', 'selftest', 'internal', 'type')
        typed_fields = {
            'skcipher': ('async', 'blocksize', 'min keysize', 'max keysize', 'ivsize',
                         'chunksize', 'walksize', 'statesize'),
            'shash': ('blocksize', 'digestsize'),
            'aead': ('async', 'blocksize', 'ivsize', 'maxauthsize', 'geniv'),
        }.get(item.get('type'))
        if typed_fields is None:
            common.conflict()
        common.exact(item, common_fields + typed_fields + (('fips',) if 'fips' in item else ()))
        for field in typed_fields:
            if field in ('async', 'geniv'):
                if item[field] not in (('yes', 'no') if field == 'async' else ('<none>',)):
                    common.conflict()
            elif (not isinstance(item[field], str) or not re.fullmatch(r'0|[1-9][0-9]{0,9}', item[field]) or
                    int(item[field]) >= 2**32):
                common.conflict()
        for name, field in item.items():
            _text(name, 64)
            _text(field, 256)
            if not name or ':' in name or '\n' in name or '\n' in field:
                common.conflict()
        blocks.append('\n'.join('%s : %s' % pair for pair in item.items()) + '\nrefcnt : 0')
    if ceph_kernel.crypto('\n\n'.join(blocks), value['mode'], value['dummy_encryption']) != algorithms:
        common.conflict()
    if (value['dummy_encryption'] is not None and build['values']['FS_ENCRYPTION'] != 'y'):
        common.conflict()
    if build['values']['CRYPTO_FIPS'] == 'y':
        _integer(value['fips'], 0, 1)
    elif value['fips'] is not None:
        common.conflict()
    if any(item.get('fips') != ('yes' if value['fips'] == 1 else None) for item in algorithms):
        common.conflict()
    modules = value['modules']
    crypto_modules = {item['module'] for item in algorithms if item['module'] != 'kernel'}
    names = sorted({'ceph', 'libceph'} | crypto_modules)
    if not isinstance(modules, list) or len(modules) != len(names):
        common.conflict()
    for name, module in zip(names, modules):
        common.exact(module, ('name', 'loaded', 'identity', 'srcversion', 'version', 'taint', 'initstate'))
        if module['name'] != name:
            common.conflict()
        common.exact(module['identity'], ('dev', 'ino'))
        for field in module['identity'].values():
            _integer(field, 1)
        for field in ('srcversion', 'version', 'taint', 'initstate'):
            if module[field] is not None:
                _text(module[field], 511)
                if '\n' in module[field]:
                    common.conflict()
        loaded = module['loaded']
        required = name in crypto_modules or build['values'][{'ceph': 'CEPH_FS', 'libceph': 'CEPH_LIB'}.get(name, 'CEPH_FS')] == 'm'
        if loaded is None:
            if required:
                common.conflict()
        else:
            common.exact(loaded, ('size', 'state', 'taint'))
            _integer(loaded['size'], 1)
            if (build['values']['MODULES'] != 'y' or loaded['state'] != 'Live' or
                    module['initstate'] != 'live' or (loaded['taint'] is not None and
                    (not isinstance(loaded['taint'], str) or not re.fullmatch(r'\(P?F?C?O?E?K?X?T?N?[-+]?\)', loaded['taint'])))):
                common.conflict()


def validate(value):
    common.exact(value, ('version', 'configuration', 'kernel', 'options', 'namespace', 'lsm'))
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    common.exact(value['namespace'], ('dev', 'ino'))
    for number in value['namespace'].values():
        _integer(number, 1)
    if value['lsm'] not in (['capability'], ['capability', 'yama']):
        common.conflict()
    configuration(value['configuration'])
    kernel(value['kernel'])
    wanted = options.prepare(value['options']['configured'], value['configuration']['fsid'], value['kernel'])
    if (wanted != value['options'] or wanted['conf'] != value['configuration']['explicit'] or
            wanted['mode'] != value['kernel']['mode'] or
            wanted['dummy_encryption'] != value['kernel']['dummy_encryption']):
        common.conflict()
