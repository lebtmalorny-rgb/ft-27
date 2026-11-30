# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Upper crypto inside an exact live legacy NVMe permit, never replayable."""
import posixpath
import uuid

from os_brick import encryptors

from nova.privsep import ordinary_nvme_crypto as privileged
from nova.privsep import ordinary_nvme_header as header_reader

from nova import exception
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md_runtime
from nova.compute import ordinary_nvme_legacy
from nova.compute import volume_secret_contract
from nova.virt.libvirt import host
from nova.virt.libvirt import ordinary_nvme_guard as guard
from nova.virt.libvirt import ordinary_nvme_native as native
from nova.virt.libvirt import ordinary_secret
from nova.virt.libvirt import ordinary_scsi_attach


def _owner(driver, instance, ci, permit, action, context):
    if (not isinstance(permit, (guard.Permit, guard.LegacyPermit)) and
            type(permit) not in (guard.ScopedAttachPermit, ordinary_scsi_attach.Permit)):
        common.conflict()
    scope = permit.scope
    permit.check(driver._host, instance, ci, action)
    if type(permit) in (guard.ScopedAttachPermit, ordinary_scsi_attach.Permit):
        permit.original_driver(driver, instance, ci)
        if context is not permit.call.context:
            common.conflict()
    if scope._owner_thread != ordinary_md_runtime.THREAD.get_ident(): common.conflict()
    with scope._lock:
        if scope._workers != 1 or scope._settled or scope._uncertain: common.conflict()
    volume = ordinary_nvme_legacy.volume_id(ci)
    if volume is not None: common.uuid(volume)
    return scope, volume


def _existing(driver, scope, volume):
    if volume is None: return None, None, None
    call = lambda function, *args: native._leaf(scope, function, *args)
    connection = call(driver._host.get_connection)
    secret = call(ordinary_secret.lookup, connection.secretLookupByUsage,
                  host.libvirt.VIR_SECRET_USAGE_TYPE_VOLUME, volume)
    if secret is None:
        return connection, None, None
    identifier = call(secret.UUIDString)
    common.uuid(identifier)
    intent = dict(secret_uuid=identifier, usage_id=volume,
                  secret_xml=volume_secret_contract.secret_xml(identifier, volume))
    ordinary_secret.identity(secret, intent, call)
    same = call(ordinary_secret.lookup, connection.secretLookupByUUIDString, identifier)
    ordinary_secret.identity(same, intent, call)
    return connection, secret, intent


def _metadata(driver, context, ci, encryption, scope):
    try:
        if encryption is None:
            encryption = driver._get_volume_encryption(context, ci)
        if not isinstance(encryption, dict): common.conflict()
        for field in ('provider', 'control_location'):
            if encryption.get(field) is not None and not isinstance(encryption[field], str):
                common.conflict()
        return encryption
    except BaseException:
        scope.mark_incomplete()
        raise native.Uncertain() from None


def _noop(encryption):
    location = encryption.get('control_location')
    if not location or location.lower() != 'front-end': return True
    provider = encryption.get('provider')
    return provider is None or provider in encryptors.LEGACY_PROVIDER_CLASS_TO_FORMAT_MAP and encryptors.LEGACY_PROVIDER_CLASS_TO_FORMAT_MAP[provider] is None



def _kind(encryption):
    provider = encryption.get('provider')
    kinds = {'plain': 'plain', 'luks': 'luks1', 'luks2': 'luks2',
        'os_brick.encryptors.cryptsetup.CryptsetupEncryptor': 'plain',
        'os_brick.encryptors.luks.LuksEncryptor': 'luks1',
        'os_brick.encryptors.luks.Luks2Encryptor': 'luks2'}
    if provider not in kinds: raise exception.DeviceMutationUnsupported()
    return kinds[provider]


def _command(scope, profile, kind, action, *, name=None, path=None,
             cipher=None, key_size=None, passphrase=None):
    result = native._leaf(scope, privileged.execute, profile,
        dict(version=1, action=action, kind=kind, path=path, name=name,
             cipher=cipher, key_size=key_size), passphrase)
    common.exact(result, ('version', 'exit_code'))
    if type(result['version']) is not int or result['version'] != 1 or type(result['exit_code']) is not int or result['exit_code'] not in range(6):
        common.conflict()
    return result['exit_code']


def _selection(scope, ci, kind, *, scsi=False):
    path = ci['data']['device_path']
    old = posixpath.basename(path)
    default = 'crypt-' + old
    names = [old]
    wwn = ci['data'].get('multipath_id')
    if wwn and wwn != old: names.append(wwn)
    if default not in names: names.append(default)
    profile = native._leaf(scope, privileged.candidate)
    observe_paths = privileged.paths_scsi if scsi else privileged.paths
    before = native._leaf(scope, observe_paths, path, names)
    selected = default
    for name in names:
        if name == default: break
        if before['candidates'][names.index(name)]['device'] is not None:
            if _command(scope, profile, kind, 'status', name=name) == 0:
                selected = name
                break
    current = native._leaf(scope, observe_paths, path, names)
    if current != before: common.conflict()
    selected_device = before['candidates'][names.index(selected)]['device']
    if selected_device is not None:
        source_device = before['source']['device']
        if source_device is None or source_device['number'] != selected_device['number']:
            common.conflict()
    binding = native._leaf(scope, privileged.mapping, selected, kind)
    if (binding is None) != (selected_device is None): common.conflict()
    if binding is not None and binding['mapping']['number'] != selected_device['number']:
        common.conflict()
    return profile, selected, before, names, binding



def _header(driver, instance, ci, encryption, permit):
    scope = permit.scope
    path = permit.realization(driver._host, instance, ci)
    if type(permit) is ordinary_scsi_attach.Permit:
        from nova.compute import storage_contract
        ready = native._leaf(scope, header_reader.ready_scsi,
                             path, storage_contract.connection_mapping(ci))
        header_reader.validate_scsi_ready(ready)
        if ready != permit.call._scsi_new['ready']:
            common.conflict()
        proof = native._leaf(scope, header_reader.inspect_scsi, path, ready,
            {key: encryption.get(key) for key in ('cipher', 'key_size')})
        header_reader.validate_scsi(proof, encryption)
        if not header_reader.same(proof['ready'], ready):
            common.conflict()
        return proof
    ready = native._leaf(scope, header_reader.ready, path)
    if ready['source']['path'] != path: common.conflict()
    proof = native._leaf(scope, header_reader.inspect, path, ready,
        {key: encryption.get(key) for key in ('cipher', 'key_size')})
    header_reader.validate(proof, encryption)
    if not header_reader.same(proof['ready'], ready): common.conflict()
    return proof


def _same_header(before, current):
    return (header_reader.same(before['ready'], current['ready']) and
        {key: value for key, value in before.items() if key != 'ready'} ==
        {key: value for key, value in current.items() if key != 'ready'})


def _key(context, encryption, scope):
    try:
        return ordinary_secret.fetch(context, dict(encryption=encryption))
    except BaseException:
        scope.mark_incomplete()
        raise native.Uncertain() from None


def _extend_disk(guest, host, instance, ci, volume, frontend=None):
    from nova.compute import power_state
    info = guest.get_info(host)
    if guest.uuid != instance.uuid: common.conflict()
    if info.state not in (power_state.RUNNING, power_state.PAUSED): return None
    if type(info.internal_id) is not int or info.internal_id < 0: common.conflict()
    disks = guest.get_all_disks()
    if len(disks) > 1024: common.conflict()
    path = ci['data'].get('device_path')
    selected = [disk for disk in disks if (disk.source_path == path if path is not None
                else volume is not None and disk.serial == volume)]
    if len(selected) != 1: common.conflict()
    disk = selected[0]
    if frontend is not None:
        from nova.compute import ordinary_nvme_swap
        ordinary_nvme_swap.frontend_reference(frontend)
        ref = frontend['frontend']
        if (ref['instance_uuid'] != instance.uuid or ref['volume_id'] != volume or
                disk.target_dev != ref['target'][5:] or disk.serial != ref['serial'] or
                [value for value in disks if value.target_dev == disk.target_dev] != [disk] or
                disk.serial is not None and [value for value in disks if value.serial == disk.serial] != [disk]):
            common.conflict()
    elif volume is not None and disk.serial not in (None, volume):
        common.conflict()
    return dict(id=info.internal_id, path=path if path is not None else disk.target_dev,
                xml=disk.to_xml())


def extend_guest(driver, context, instance, ci, permit, size):
    """Upper extension on the same live owner as the successful lower call."""
    scope, volume = _owner(driver, instance, ci, permit, 'extend', context)
    if type(permit) is not guard.LegacyPermit or permit._extension is not size:
        common.conflict()
    path = permit.realization(driver._host, instance, ci)
    capacity = int(size)
    guest = native._leaf(scope, driver._host.get_guest, instance)
    before = native._leaf(scope, _extend_disk, guest, driver._host, instance, ci, volume, permit.frontend)
    if before is None: return
    device = guest.get_block_device(before['path'])
    encryption = _metadata(driver, context, ci, None, scope)
    final_check = None
    if encryption:
        if driver._allow_native_luksv1(encryption):
            proof = _header(driver, instance, ci, encryption, permit)
            if proof['kind'] != 'luks1' or proof['capacity'] != capacity: common.conflict()
            capacity -= proof['header']['payload_sector'] * 512
            def check_native_header():
                if not _same_header(proof, _header(driver, instance, ci, encryption, permit)):
                    common.conflict()
            final_check = check_native_header
        else:
            if _noop(encryption):
                raise exception.VolumeExtendFailed(volume_id=volume, reason='Encryptor extend failed.')
            kind = _kind(encryption)
            if kind == 'plain': raise NotImplementedError()
            profile, name, unused, names, binding = _selection(scope, ci, kind)
            if binding is None: common.conflict()
            ready = native._leaf(scope, header_reader.ready, path)
            observation = native._leaf(scope, privileged.resize_observation, profile,
                path, ready, binding, encryption, capacity)
            key = None
            try:
                key = _key(context, encryption, scope)
                after = native._leaf(scope, privileged.resize_mapping, profile, observation, encryption, key)
            finally:
                key = None
            if after['capacity'] != capacity or after['sectors'] != observation['sectors']:
                common.conflict()
            def check_external_mapping():
                current = native._leaf(scope, privileged.resize_observation, profile,
                    path, after['ready'], after['binding'], encryption, after['capacity'])
                if current != after: common.conflict()
            final_check = check_external_mapping
            capacity = after['sectors'] * 512
    if type(capacity) is not int or not 0 < capacity <= int(size): common.conflict()
    if final_check is not None: final_check()
    if native._leaf(scope, _extend_disk, guest, driver._host, instance, ci, volume, permit.frontend) != before:
        common.conflict()
    native._leaf(scope, device.resize, capacity)



def _format_capability(driver, instance, ci, permit):
    from nova.virt.libvirt import ordinary_nvme_initialization
    scope = permit.scope
    if type(permit) is ordinary_scsi_attach.Permit:
        permit.original_driver(driver, instance, ci)
        permit.realization(driver._host, instance, ci)
        if (not getattr(permit.call, '_lower_complete', False) or
                ci['data'].get('encrypted') is not True):
            common.conflict()
        return permit
    if type(permit) is guard.ScopedAttachPermit:
        original = permit.original_driver(driver, instance, ci)
        claim, call = permit.initialization, permit.call
        if (type(claim) is not ordinary_nvme_initialization._Claim or
                claim is not call._initialization_claim or
                claim.context is not call._initialization or
                not getattr(call, '_lower_complete', False) or
                claim.context.inputs != [call._discovery_connection] or
                claim.audit() != dict(version=1, origin='attach',
                                      volume_id=ordinary_nvme_legacy.volume_id(ci))):
            common.conflict()
        claim.check(original, instance, scope)
        return claim
    if type(permit) is not guard.LegacyPermit or type(permit.initialization) is not ordinary_nvme_initialization._Claim:
        common.conflict()
    claim = permit.initialization
    claim.check(driver, instance, scope)
    request = scope.intent.get('request')
    ordinary_nvme_legacy.validate_request(request)
    if (scope.grant.get('phase') != 'legacy_nvme_connect' or
            scope.intent.get('action') != 'connect' or request['action'] != 'connect' or
            request['arguments'] != dict(initialization=claim.audit()) or
            request['consumer'] != dict(instance_uuid=instance.uuid, project_id=instance.project_id,
                                       volume_id=ordinary_nvme_legacy.volume_id(ci))):
        common.conflict()
    return claim


def _initialize(driver, instance, ci, permit, claim, profile, kind, proof, encryption, value):
    scsi = type(permit) is ordinary_scsi_attach.Permit
    # Pure proof grammar, no command or readiness claim.
    (privileged._zero_scsi if scsi else privileged._zero)(proof)
    if scsi and _format_capability(driver, instance, ci, permit) is not claim:
        common.conflict()
    if type(permit) is guard.ScopedAttachPermit:
        if _format_capability(driver, instance, ci, permit) is not claim:
            common.conflict()
        driver = permit.original_driver(driver, instance, ci)
    claim.consume_format(driver, instance, permit.scope, ordinary_nvme_legacy.volume_id(ci))
    initialize = privileged.initialize_scsi if scsi else privileged.initialize
    result = native._leaf(permit.scope, initialize, profile, kind, proof,
        {key: encryption.get(key) for key in ('cipher', 'key_size')}, value)
    common.exact(result, ('version', 'format', 'header'))
    after = result['header']
    (header_reader.validate_scsi if scsi else header_reader.validate)(after, encryption)
    if (type(result['version']) is not int or result['version'] != (2 if scsi else 1) or result['format'] != kind or
            after['signature'] != kind or not header_reader.same(after['ready'], proof['ready']) or
            after['capacity'] != proof['capacity']):
        common.conflict()
    return after


def _native_new(driver, context, instance, ci, encryption, permit, connection, volume):
    scope = permit.scope
    common.uuid(volume)
    common.uuid(scope.grant['token_id'])
    proof = _header(driver, instance, ci, encryption, permit)
    initial = None
    if proof['kind'] == 'zero_regions':
        initial = _format_capability(driver, instance, ci, permit)
    elif proof['kind'] != 'luks1':
        raise exception.DeviceMutationUnsupported()
    value = _key(context, encryption, scope)
    try:
        if initial is not None:
            profile = native._leaf(scope, privileged.candidate)
            proof = _initialize(driver, instance, ci, permit, initial, profile, 'luks1', proof, encryption, value)
        if not _same_header(proof, _header(driver, instance, ci, encryption, permit)):
            common.conflict()
        identifier = str(uuid.uuid5(uuid.UUID(scope.grant['token_id']),
                                   'ordinary-volume-secret:' + volume))
        intent = dict(secret_uuid=identifier, usage_id=volume,
                      secret_xml=volume_secret_contract.secret_xml(identifier, volume))
        call = lambda function, *args: native._leaf(scope, function, *args)
        ordinary_secret.absent(connection, intent, call)
        secret = call(connection.secretDefineXML, intent['secret_xml'])
        ordinary_secret.identity(secret, intent, call)
        current = call(ordinary_secret.lookup, connection.secretLookupByUsage,
                       host.libvirt.VIR_SECRET_USAGE_TYPE_VOLUME, volume)
        ordinary_secret.identity(current, intent, call)
        by_uuid = call(ordinary_secret.lookup, connection.secretLookupByUUIDString, identifier)
        ordinary_secret.identity(by_uuid, intent, call)
        call(ordinary_secret.set_value, by_uuid, value)
    finally:
        value = None



def _external_attach(driver, context, instance, ci, encryption, permit):
    if type(permit) in (guard.SwapPermit, ordinary_scsi_attach.Permit) and ci['driver_volume_type'] in ('fibre_channel', 'iscsi'):
        return _external_scsi_attach(driver, context, instance, ci, encryption, permit)
    scope, kind = permit.scope, _kind(encryption)
    path = permit.realization(driver._host, instance, ci)
    profile, name, before, names, existing = _selection(scope, ci, kind)
    if existing is not None: common.conflict()
    initial = None
    if kind == 'plain':
        proof = None
        ready = native._leaf(scope, header_reader.ready, path)
    else:
        proof = _header(driver, instance, ci, encryption, permit)
        if proof['kind'] == 'zero_regions':
            initial = _format_capability(driver, instance, ci, permit)
        ready = proof['ready']
    if ready['source']['path'] != path or ready['source']['device'] != before['source']['device']:
        common.conflict()
    value = _key(context, encryption, scope)
    try:
        if initial is not None:
            proof = _initialize(driver, instance, ci, permit, initial, profile, kind, proof, encryption, value)
            ready = proof['ready']
        if proof is None:
            if not header_reader.same(ready, native._leaf(scope, header_reader.ready, path)):
                common.conflict()
        elif not _same_header(proof, _header(driver, instance, ci, encryption, permit)):
            common.conflict()
        if native._leaf(scope, privileged.paths, ci['data']['device_path'], names) != before:
            common.conflict()
        request = dict(version=1, action='plain_open' if kind == 'plain' else 'open',
            kind=kind, path=path, name=name,
            cipher=encryption.get('cipher') if kind == 'plain' else None,
            key_size=encryption.get('key_size') if kind == 'plain' else None)
        binding = native._leaf(scope, privileged.open_mapping, profile, request, ready, value)
    finally:
        value = None
    if initial is not None and binding['format'] != kind:
        common.conflict()
    segment = binding['table']['segments'][0]
    if (encryption.get('cipher') is not None and encryption['cipher'] != segment['cipher'] or
            encryption.get('key_size') is not None and encryption['key_size'] != segment['key_size'] or
            binding['mapping']['name'] != name or binding['raw']['number'] != ready['source']['device']['number']):
        common.conflict()
    link = ci['data']['device_path']
    absent = native._leaf(scope, privileged.unlink_link, link, before['source'], binding, kind, ready)
    published = native._leaf(scope, privileged.publish_link, link, absent, binding, kind, ready)
    if (published['path'] != link or published['source']['target'] != '/dev/mapper/' + name or
            published['device']['number'] != binding['mapping']['number']):
        common.conflict()


def _external_scsi_attach(driver, context, instance, ci, encryption, permit):
    from nova.compute import storage_contract
    from os_brick import utils
    scope, kind = permit.scope, _kind(encryption)
    permit.check(driver._host, instance, ci, 'connect')
    selected = getattr(permit.call, '_scsi_new', None)
    if selected is None or ci not in permit.realized:
        common.conflict()
    ready, path = selected['ready'], selected['raw']
    header_reader.validate_scsi_ready(ready)
    if (ready['source']['path'] != path or ready['mapping'] != storage_contract.connection_mapping(ci) or
            utils._symlink_name_from_device_path(path) != ci['data']['device_path'] or
            utils._device_path_from_symlink(ci['data']['device_path']) != path):
        common.conflict()
    current = native._leaf(scope, header_reader.ready_scsi, path, ready['mapping'])
    if not header_reader.same(current, ready): common.conflict()
    profile, name, before, names, existing = _selection(scope, ci, kind, scsi=True)
    if existing is not None or before['source'] != selected['publication']:
        common.conflict()
    projection = privileged.scsi_plain if kind == 'plain' else privileged.scsi_header
    initial = None
    if type(permit) is ordinary_scsi_attach.Permit and kind != 'plain':
        proof = _header(driver, instance, ci, encryption, permit)
        if proof['kind'] == 'zero_regions':
            initial = _format_capability(driver, instance, ci, permit)
    expected = native._leaf(scope, projection, profile, ready, encryption) if initial is None else None
    value = None
    try:
        value = _key(context, encryption, scope)
        if initial is not None:
            _initialize(driver, instance, ci, permit, initial, profile, kind, proof, encryption, value)
            expected = native._leaf(scope, projection, profile, ready, encryption)
            if expected['format'] != kind:
                common.conflict()
        if native._leaf(scope, privileged.paths_scsi, ci['data']['device_path'], names) != before:
            common.conflict()
        request = dict(version=1, action='plain_open' if kind == 'plain' else 'open', kind=kind, path=path, name=name,
            cipher=encryption.get('cipher') if kind == 'plain' else None,
            key_size=encryption.get('key_size') if kind == 'plain' else None)
        binding = native._leaf(scope, privileged.open_mapping_scsi, profile, request, expected, encryption, value)
    finally:
        value = None
    link = ci['data']['device_path']
    absent = native._leaf(scope, privileged.unlink_scsi_link, link, before['source'], binding, kind, ready)
    published = native._leaf(scope, privileged.publish_scsi_link, link, absent, binding, kind, ready)
    if (published['path'] != link or published['source']['target'] != '/dev/mapper/' + name or
            published['device']['number'] != binding['mapping']['number']):
        common.conflict()


def attach(driver, context, instance, ci, encryption, permit):
    scope, volume = _owner(driver, instance, ci, permit, 'connect', context)
    connection, secret, unused = _existing(driver, scope, volume)
    if secret is not None:
        if ci.get('multiattach'): common.conflict()
        return
    encryption = _metadata(driver, context, ci, encryption, scope)
    if not encryption: return
    if ci.get('multiattach'): common.conflict()
    use_native = driver._allow_native_luksv1(encryption=encryption)
    if (use_native or not _noop(encryption)) and ci['data'].get('encrypted') is not True:
        common.conflict()
    if use_native:
        return _native_new(driver, context, instance, ci, encryption, permit, connection, volume)
    if _noop(encryption): return
    return _external_attach(driver, context, instance, ci, encryption, permit)


def detach(driver, context, instance, ci, encryption, permit, *, destroy_secrets=True):
    if type(destroy_secrets) is not bool: common.conflict()
    scope, volume = _owner(driver, instance, ci, permit, 'disconnect', context)
    connection, secret, intent = _existing(driver, scope, volume)
    if secret is not None:
        if ci.get('multiattach'): common.conflict()
        if destroy_secrets:
            result = native._leaf(scope, secret.undefine)
            if type(result) is not int or result != 0: common.conflict()
        return
    encryption = _metadata(driver, context, ci, encryption, scope)
    if not encryption: return
    if ci.get('multiattach'): common.conflict()
    if ci['data'].get('device_path') is None or _noop(encryption): return
    if type(permit) is guard.SwapPermit and ci['driver_volume_type'] in ('iscsi', 'fibre_channel'):
        return _external_scsi_detach(driver, instance, ci, encryption, permit)
    kind = _kind(encryption)
    profile, name, before, names, binding = _selection(scope, ci, kind)
    if native._leaf(scope, privileged.paths, ci['data']['device_path'], names) != before:
        common.conflict()
    if native._leaf(scope, privileged.mapping, name, kind) != binding:
        common.conflict()
    result = native._leaf(scope, privileged.close, profile, kind, name, binding)
    common.exact(result, ('version', 'exit_code'))
    if type(result['version']) is not int or result['version'] != 1 or type(result['exit_code']) is not int or result['exit_code'] not in (0, 4):
        common.conflict()


def _external_scsi_detach(driver, instance, ci, encryption, permit):
    permit.check(driver._host, instance, ci, 'disconnect')
    scope, kind = permit.scope, _kind(encryption)
    selected = getattr(permit.call, '_scsi_old', None)
    if (selected is None or selected['ci'] != ci or selected['grant'] != scope.grant or
            selected['raw_link'] or selected['closed'] is not None):
        common.conflict()
    ready = selected['ready']
    profile, name, before, names, binding = _selection(scope, ci, kind, scsi=True)
    if (binding is None or before['source'] != selected['link'] or
            before['source']['source']['target'] != '/dev/mapper/' + name or
            before['source']['device']['number'] != binding['mapping']['number']):
        common.conflict()
    observed = native._leaf(scope, privileged.scsi_observation, profile, ready, binding, encryption)
    if native._leaf(scope, privileged.paths_scsi, ci['data']['device_path'], names) != before:
        common.conflict()
    result = native._leaf(scope, privileged.close_scsi, profile, observed, encryption)
    common.exact(result, ('version', 'exit_code'))
    if type(result['version']) is not int or result['version'] != 1 or type(result['exit_code']) is not int or result['exit_code'] not in (0, 4):
        common.conflict()
    selected['closed'] = dict(binding=binding, result=result)
