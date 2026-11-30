# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Finite public external-crypto policy; never receives password material."""
import posixpath
import re

from os_brick import utils as brick_utils

from nova.compute import device_mutation_contract as common

_HASHES = {'sha1', 'sha224', 'sha256', 'sha384', 'sha512', 'ripemd160', 'md5'}
_KEYS = {'aes': (128, 192, 256), 'serpent': (128, 192, 256),
         'twofish': (128, 192, 256), 'cast5': (128,)}


def cipher_policy(cipher, key_size):
    if not isinstance(cipher, str) or type(key_size) is not int:
        common.conflict()
    match = re.fullmatch(r'(aes|serpent|twofish|cast5)-(cbc|xts|ctr|ecb)-'
                         r'(plain|plain64|essiv)(?::([a-z0-9]+))?', cipher)
    if not match:
        common.conflict()
    algorithm, mode, iv, digest = match.groups()
    bits = key_size // 2 if mode == 'xts' else key_size
    if (mode == 'xts' and key_size % 2 or bits not in _KEYS[algorithm] or
            digest is not None and digest not in _HASHES or
            iv == 'essiv' and (digest is None or algorithm == 'cast5')):
        common.conflict()


def plain_policy(defaults, encryption):
    common.exact(defaults, ('cipher', 'key_size', 'hash'))
    if defaults['hash'] not in _HASHES:
        common.conflict()
    cipher_policy(defaults['cipher'], defaults['key_size'])
    result = dict(defaults)
    for name in ('cipher', 'key_size'):
        if encryption.get(name) is not None:
            result[name] = encryption[name]
    cipher_policy(result['cipher'], result['key_size'])
    return result


def plain_resource_policy(defaults, encryption, capacity):
    if type(capacity) is not int or not 0 < capacity < 2 ** 64 or capacity % 512:
        common.conflict()
    return dict(plain_policy(defaults, encryption), offset=0, iv_offset=0,
                sector_size=512, sectors=capacity // 512)


def plain_defaults(output):
    if not isinstance(output, str) or len(output) > 131072 or '\x00' in output:
        common.conflict()
    lines = output.splitlines()
    versions = [line for line in lines if line.startswith('cryptsetup ')]
    if (len(versions) != 1 or not re.fullmatch(
            r'cryptsetup 2\.7\.0(?: flags: [A-Z0-9_ -]+)?', versions[0])):
        common.conflict()
    candidates = [line for line in lines if line.lstrip().startswith('plain:')]
    if len(candidates) != 1:
        common.conflict()
    match = re.fullmatch(r'\tplain: ([a-z0-9:-]+), Key: ([0-9]+) bits, '
                         r'Password hashing: ([a-z0-9]+)', candidates[0])
    if not match:
        common.conflict()
    cipher, bits, digest = match.groups()
    return plain_policy(dict(cipher=cipher, key_size=int(bits), hash=digest), {})


def publication(source):
    if not isinstance(source, str) or not source.isascii():
        common.conflict()
    prefix = brick_utils.CUSTOM_LINK_PREFIX
    raw = brick_utils._device_path_from_symlink(source)
    if (not raw.startswith('/dev/') or raw.startswith(prefix) or '+' in raw or
            not re.fullmatch(r'/dev/[A-Za-z0-9_./:@-]+', raw) or
            posixpath.normpath(raw) != raw or len(raw) > 255):
        common.conflict()
    link = brick_utils._symlink_name_from_device_path(raw)
    if (brick_utils._device_path_from_symlink(link) != raw or
            source.startswith(prefix) and source != link or
            len(posixpath.basename(link)) > 255):
        common.conflict()
    name = 'crypt-' + posixpath.basename(link)
    if len(name) >= 128:
        common.conflict()
    return dict(raw=raw, link=link, name=name, mapper='/dev/mapper/' + name)


def mapping_uuid(kind, name, header_uuid=None):
    if (not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_+:@.-]+', name)
            or len(name) >= 128):
        common.conflict()
    if kind == 'plain' and header_uuid is None:
        value = 'CRYPT-PLAIN-' + name
    elif kind == 'luks2':
        common.uuid(header_uuid)
        value = 'CRYPT-LUKS2-' + header_uuid.replace('-', '') + '-' + name
    else:
        common.conflict()
    # cryptsetup2.7 dm_prepare_uuid uses snprintf into DM_UUID_LEN129.
    # Full mapper name is separately bound; a bounded UUID is never identity alone.
    return value[:128]


def profile_binding(value):
    common.exact(value, ('version', 'native_version', 'kind', 'binary', 'defaults'))
    binary = value['binary']
    common.exact(binary, ('path', 'dev', 'ino', 'size', 'mtime_ns', 'ctime_ns', 'sha256'))
    if (type(value['version']) is not int or value['version'] != 1 or
            value['native_version'] != '2.7.0' or value['kind'] not in ('luks2', 'plain') or
            binary['path'] not in ('/usr/sbin/cryptsetup', '/sbin/cryptsetup',
                                   '/usr/bin/cryptsetup', '/bin/cryptsetup') or
            any(type(binary[k]) is not int or binary[k] < 0 for k in
                ('dev', 'ino', 'size', 'mtime_ns', 'ctime_ns')) or
            not 0 < binary['size'] <= 64 * 1024 * 1024 or
            not isinstance(binary['sha256'], str) or
            not re.fullmatch('[0-9a-f]{64}', binary['sha256'])):
        common.conflict()
    if value['kind'] == 'plain':
        plain_policy(value['defaults'], {})
    elif value['defaults'] is not None:
        common.conflict()


def link_evidence(value, publication):
    if value == {'state': 'absent'}:
        return
    common.exact(value, ('state', 'dev', 'ino', 'target'))
    if (value['state'] != 'symlink' or any(type(value[key]) is not int or
            value[key] < 0 for key in ('dev', 'ino')) or
            value['target'] not in (publication['raw'], publication['mapper'])):
        common.conflict()


def header_evidence(value, ci, evidence, encryption, profile):
    from nova.compute import ordinary_power_contract as ordinary
    ordinary.scsi_evidence(ci, evidence)
    field = 'policy' if profile['kind'] == 'plain' else 'header'
    common.exact(value, ('kind', 'source', 'path', 'identity', 'number', 'capacity', field))
    common.exact(value['identity'], ('dev', 'ino', 'rdev'))
    graph = evidence['graph']
    if (value['kind'] != 'block' or value['source'] != ci['data']['device_path'] or
            not isinstance(value['path'], str) or not value['path'].startswith('/dev/') or
            any(type(v) is not int or v < 0 for v in value['identity'].values()) or
            value['number'] != graph['number'] or
            type(value['capacity']) is not int or value['capacity'] != graph['sectors'] * 512):
        common.conflict()
    if field == 'policy':
        if value['policy'] != plain_resource_policy(profile['defaults'], encryption,
                                                    value['capacity']):
            common.conflict()
        return
    header = value['header']
    common.exact(header, ('version', 'uuid', 'cipher', 'key_size', 'offset', 'sectors',
                          'iv_offset', 'sector_size', 'dynamic', 'keyslots', 'digests'))
    common.uuid(header['uuid'])
    cipher_policy(header['cipher'], header['key_size'])
    if (header['version'] != 2 or type(header['version']) is not int or
            type(header['dynamic']) is not bool or
            type(header['sector_size']) is not int or header['sector_size'] not in
            (512, 1024, 2048, 4096) or any(type(header[k]) is not int or header[k] < 0
                for k in ('offset', 'sectors', 'iv_offset')) or not header['sectors'] or
            (header['offset'] + header['sectors']) * 512 > value['capacity'] or
            header['sectors'] * 512 % header['sector_size'] or
            header['dynamic'] and (header['offset'] + header['sectors']) * 512 != value['capacity']):
        common.conflict()
    for key, expected in (('cipher', header['cipher']), ('key_size', header['key_size'])):
        if encryption.get(key) is not None and encryption[key] != expected:
            common.conflict()
    if not isinstance(header['keyslots'], list) or not 1 <= len(header['keyslots']) <= 32:
        common.conflict()
    slots, usable, ranges = set(), set(), []
    for slot in header['keyslots']:
        common.exact(slot, ('id', 'key_size', 'priority', 'offset', 'size'))
        if (not isinstance(slot['id'], str) or not re.fullmatch(r'0|[1-9][0-9]?', slot['id']) or
                int(slot['id']) >= 32 or slot['id'] in slots or
                slot['key_size'] != header['key_size'] or type(slot['priority']) is not int or
                slot['priority'] not in (0, 1, 2) or any(type(slot[k]) is not int or
                slot[k] <= 0 or slot[k] % 512 for k in ('offset', 'size')) or
                slot['offset'] + slot['size'] > header['offset'] * 512 or any(
                    slot['offset'] < end and begin < slot['offset'] + slot['size']
                    for begin, end in ranges)):
            common.conflict()
        slots.add(slot['id'])
        ranges.append((slot['offset'], slot['offset'] + slot['size']))
        if slot['priority']:
            usable.add(slot['id'])
    if not usable or not isinstance(header['digests'], list) or not 1 <= len(header['digests']) <= 32:
        common.conflict()
    covered, digest_ids = set(), set()
    for digest in header['digests']:
        common.exact(digest, ('id', 'keyslots', 'segments'))
        if (not isinstance(digest['id'], str) or not re.fullmatch(r'0|[1-9][0-9]?', digest['id']) or
                int(digest['id']) >= 32 or digest['id'] in digest_ids or digest['segments'] != ['0'] or
                not isinstance(digest['keyslots'], list) or not digest['keyslots'] or
                any(not isinstance(key, str) for key in digest['keyslots']) or
                len(set(digest['keyslots'])) != len(digest['keyslots']) or
                set(digest['keyslots']) - slots):
            common.conflict()
        digest_ids.add(digest['id']); covered.update(digest['keyslots'])
    if covered != slots:
        common.conflict()


def intent(value, binding):
    from os_brick import encryptors
    common.exact(value, ('mode', 'kind', 'volume_id', 'bdm_uuid', 'operation_id',
        'connection_info', 'raw_ci', 'raw_evidence', 'publication', 'link_before',
        'profile', 'encryption', 'header_before'))
    ci, encryption = binding['connection_info'], value['encryption']
    common.uuid(value['operation_id'])
    common.uuid(encryption.get('encryption_key_id'))
    provider = encryptors.LEGACY_PROVIDER_CLASS_TO_FORMAT_MAP.get(
        encryption.get('provider'), encryption.get('provider'))
    if (value['mode'] != 'external_new' or value['kind'] != provider or provider not in ('luks2', 'plain') or
            value['volume_id'] != binding['volume_id'] or value['bdm_uuid'] != binding['uuid'] or
            value['connection_info'] != ci or ci.get('multiattach') or
            ci['driver_volume_type'] not in ('fibre_channel', 'iscsi') or
            encryption.get('control_location', '').lower() != 'front-end' or
            set(encryption) - {'provider', 'control_location', 'encryption_key_id', 'cipher', 'key_size'}):
        common.conflict()
    expected = dict(ci, data=dict(ci['data']))
    expected['data']['device_path'] = publication(ci['data']['device_path'])['raw']
    if value['raw_ci'] != expected or value['publication'] != publication(ci['data']['device_path']):
        common.conflict()
    profile_binding(value['profile'])
    if value['profile']['kind'] != value['kind']:
        common.conflict()
    link_evidence(value['link_before'], value['publication'])
    header_evidence(value['header_before'], value['raw_ci'], value['raw_evidence'], encryption,
                    value['profile'])


def intent_uuid(intent):
    return mapping_uuid(intent['kind'], intent['publication']['name'],
        intent['header_before']['header']['uuid'] if intent['kind'] == 'luks2' else None)


def opened(value, intent):
    from nova.compute import ordinary_power_contract as ordinary
    common.exact(value, ('opened', 'evidence'))
    expected = dict(outcome='opened', name=intent['publication']['name'],
        number=value['evidence']['graph']['number'], uuid=intent_uuid(intent))
    if value['opened'] != expected:
        common.conflict()
    ordinary.scsi_evidence(intent['raw_ci'], value['evidence'])
    node, raw = value['evidence']['graph'], intent['raw_evidence']['graph']
    header = intent['header_before']['policy' if intent['kind'] == 'plain' else 'header']
    if (node['kind'] != 'dm' or node['slaves'] != [raw] or
            node['sectors'] != header['sectors'] or node['table']['uuid'] != expected['uuid'] or
            node['table']['readonly'] is not False):
        common.conflict()
    options = [] if header['sector_size'] == 512 else ['sector_size:' + str(header['sector_size'])]
    segment = dict(kind='crypt', start=0, sectors=header['sectors'], number=raw['number'],
        offset=header['offset'], cipher=header['cipher'], key_size=header['key_size'],
        iv_offset=header['iv_offset'], options=options)
    if node['table']['segments'] != [segment]:
        common.conflict()


def plain_removal(value, record, baseline):
    from nova.compute import ordinary_power_contract as ordinary
    current_source = 'current_source' in value
    common.exact(value, ('version', 'operation_id', 'instance_uuid', 'bdm_uuid',
        'volume_id', 'connection_info', 'source_hash', 'encryption', 'raw_ci',
        'raw_evidence', 'evidence', 'publication', 'link', 'mapping', 'profile') +
        (('current_source',) if current_source else ()))
    binding = record['request']['binding']
    ci = binding['connection_info']
    if (type(value['version']) is not int or value['version'] != 1 or
            value['operation_id'] != record['id'] or
            value['instance_uuid'] != record['instance_uuid'] or
            value['bdm_uuid'] != binding['uuid'] or value['volume_id'] != binding['volume_id'] or
            binding['device_type'] == 'lun' or ci.get('multiattach') or
            value['connection_info'] != ci or
            value['source_hash'] != baseline['snapshot']['removal']['source_hash'] or
            value['source_hash'] != common.digest(dict(type='block',
                attributes={'dev': ci['data']['device_path']}, children=[]))):
        common.conflict()
    from os_brick import encryptors
    encryption = value['encryption']
    if encryptors.LEGACY_PROVIDER_CLASS_TO_FORMAT_MAP.get(
            encryption.get('provider'), encryption.get('provider')) != 'plain':
        common.conflict()
    ordinary.crypto_intent(dict(mode='external_retained', volume_id=value['volume_id'],
        connection_info=ci, encryption=encryption, evidence=value['evidence']), binding)
    if current_source:
        return _current_plain_removal(value)
    expected = publication(ci['data']['device_path'])
    if value['publication'] != expected or ci['data']['device_path'] != expected['link']:
        common.conflict()
    raw_ci = dict(ci, data=dict(ci['data'], device_path=expected['raw']))
    if value['raw_ci'] != raw_ci:
        common.conflict()
    ordinary.scsi_evidence(raw_ci, value['raw_evidence'])
    graph = value['evidence']['graph']
    mapping = dict(name=expected['name'], uuid=mapping_uuid('plain', expected['name']),
                   number=graph['number'])
    if (value['mapping'] != mapping or graph['slaves'] != [value['raw_evidence']['graph']] or
            graph['table']['uuid'] != mapping['uuid']):
        common.conflict()
    link_evidence(value['link'], expected)
    if value['link'].get('target') != expected['mapper']:
        common.conflict()
    profile_binding(value['profile'])
    if value['profile']['kind'] != 'plain':
        common.conflict()


def _current_plain_removal(value):
    from nova.compute import ordinary_power_contract as ordinary
    ci, source = value['connection_info'], value['current_source']
    common.exact(source, ('source', 'kind', 'dev', 'ino', 'target', 'resolved', 'number'))
    graph = value['evidence']['graph']
    if (source['source'] != ci['data']['device_path'] or
            source['kind'] not in ('symlink', 'block') or
            any(type(source[k]) is not int or source[k] < 0 for k in ('dev', 'ino')) or
            not isinstance(source['resolved'], str) or not source['resolved'].startswith('/dev/') or
            '\x00' in source['resolved'] or len(source['resolved']) > 4096 or
            source['number'] != graph['number'] or len(graph['slaves']) != 1):
        common.conflict()
    if source['kind'] == 'symlink':
        if (not isinstance(source['target'], str) or not source['target'] or
                len(source['target']) > 4096 or '\x00' in source['target'] or
                value['link'] != dict(state='symlink', dev=source['dev'],
                                     ino=source['ino'], target=source['target'])):
            common.conflict()
    elif source['target'] is not None or value['link'] is not None:
        common.conflict()
    raw = graph['slaves'][0]
    if source['source'].startswith(brick_utils.CUSTOM_LINK_PREFIX):
        expected = publication(source['source'])
        if value['publication'] != expected or source['kind'] != 'symlink':
            common.conflict()
        raw_path = expected['raw']
    else:
        if value['publication'] is not None:
            common.conflict()
        raw_path = '/dev/block/%s:%s' % tuple(raw['number'])
    raw_ci = dict(ci, data=dict(ci['data'], device_path=raw_path))
    if value['raw_ci'] != raw_ci or value['raw_evidence']['graph'] != raw:
        common.conflict()
    ordinary.scsi_evidence(raw_ci, value['raw_evidence'])
    common.exact(value['mapping'], ('name', 'uuid', 'number'))
    mapping = value['mapping']
    if (mapping['number'] != graph['number'] or mapping['uuid'] != graph['table']['uuid'] or
            mapping['uuid'] != mapping_uuid('plain', mapping['name'])):
        common.conflict()
    profile_binding(value['profile'])
    if value['profile']['kind'] != 'plain':
        common.conflict()
