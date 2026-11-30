# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Actual same-host firmware observer consumption for prepared startup."""
import copy
import secrets

import nova.conf
from nova.virt.libvirt import firmware_observer
from nova.virt.libvirt import firmware_protocol as wire
from nova.virt.libvirt import firmware_transport
from nova.compute import device_mutation_contract as common
from nova.virt.libvirt import lun_boot


def observe(topology, instance, owner, token_id, purpose='same_host_reuse'):
    boot = lun_boot.saved(topology)
    if boot is None:
        # Schema1 contains no complete firmware before-image.
        raise lun_boot.ResourceUnavailable()
    os = boot['os']
    if (os['firmware'] in (None, 'bios') and not os['loader'] and
            not os['nvram'] and not os['features']):
        return dict(profile='bios_no_files_v1', instance_uuid=instance.uuid,
                    token_id=token_id, owner=dict(owner),
                    topology_revision=topology['revision'])
    return _observe_local_file_dac_v1(topology, instance, owner, token_id,
                                       purpose)


def _observe_local_file_dac_v1(topology, instance, owner, token_id, purpose):
    if not nova.conf.CONF.libvirt.lun_firmware_observer_enabled:
        raise Unavailable(reason='observer_disabled')
    request = dict(version=1, purpose=purpose,
        nonce=secrets.token_hex(32), token_id=token_id,
        instance_uuid=instance.uuid, owner=copy.deepcopy(owner),
        topology_revision=topology['revision'],
        topology_sha256=common.digest(topology),
        boot_sha256=common.digest(lun_boot.saved(topology)))
    context = instance._context
    try:
        before = firmware_observer.protected_inputs(context, request)
        firmware_observer.binding(request, before, dict(host=instance.host,
            node=instance.node, cell_uuid=before['cell_uuid']))
        result = firmware_transport.observe(request)
        _validate_local_file_dac_v1(result, topology, instance.uuid, owner,
                                     token_id, purpose)
        if purpose != 'same_host_reuse':
            wire.require(result['nonce'] == request['nonce'], 'stale_nonce')
        after = firmware_observer.protected_inputs(context, request)
        if purpose == 'local_power':
            wire.require(result['domain']['stage'] == before['local_power'][
                'stage'] and result['domain'][
                    'source_sha256'] == common.digest(
                    before['local_power']['source']),
                        'local_power_domain_binding')
        wire.require(before == after and result['operation_revision'] ==
                     after['operation_revision'], 'client_authority_drift')
        return result
    except wire.Refused as exc:
        raise Unavailable(reason=str(exc)) from exc


def validate(evidence, topology, instance_uuid, owner, token_id,
             purpose='same_host_reuse'):
    """Conductor consumes exactly the profile the fixed observer produces."""
    boot = lun_boot.saved(topology)
    if boot is None:
        common.conflict()
    os = boot['os']
    if (os['firmware'] in (None, 'bios') and not os['loader'] and
            not os['nvram'] and not os['features']):
        if evidence != dict(profile='bios_no_files_v1',
                instance_uuid=instance_uuid, token_id=token_id,
                owner=owner, topology_revision=topology['revision']):
            common.conflict()
        return
    _validate_local_file_dac_v1(evidence, topology, instance_uuid, owner,
                               token_id, purpose)


def _validate_local_file_dac_v1(evidence, topology, instance_uuid, owner,
                                token_id, purpose='same_host_reuse'):
    try:
        extra = () if purpose == 'same_host_reuse' else ('purpose', 'nonce')
        if extra:
            wire.require(evidence.get('purpose') == purpose and
                         wire.digest(evidence.get('nonce')), 'source_purpose')
        wire.exact(evidence, extra + (
            'profile', 'token_id', 'instance_uuid', 'owner',
            'operation_revision', 'topology_revision', 'topology_sha256',
            'boot_sha256', 'domain', 'provenance', 'resources', 'approved',
            'observer_incarnation'))
        boot = lun_boot.saved(topology)
        expected = dict(profile='local_file_dac_v1', token_id=token_id,
            instance_uuid=instance_uuid, owner=owner,
            topology_revision=topology['revision'],
            topology_sha256=common.digest(topology),
            boot_sha256=common.digest(boot))
        wire.require(all(evidence[k] == v for k, v in expected.items()) and
            type(evidence['operation_revision']) is int and
            evidence['operation_revision'] >= 0 and
            wire.digest(evidence['observer_incarnation']), 'firmware_binding')
        selected = firmware_observer.roles(dict(topology=topology))
        wire.require(set(evidence['resources']) == set(selected),
                     'firmware_roles')
        for role, path in selected.items():
            resource = evidence['resources'][role]
            fields = {'dev', 'ino', 'uid', 'gid', 'mode', 'readonly',
                'mount_id', 'acl_sha256', 'file_caps', 'ancestors',
                'role', 'path', 'kernel'}
            if role != 'nvram':
                fields |= {'size', 'mtime_ns', 'ctime_ns', 'sha256'}
            wire.exact(resource, fields)
            wire.require(resource['role'] == role and resource['path'] == path,
                         'firmware_path_binding')
        approved = evidence['approved']
        wire.exact(approved, ('os', 'arch', 'machine', 'emulator',
                             'requires_smm', 'descriptor',
                                 'capabilities_sha256'))
        from nova.virt.libvirt import firmware_runtime
        wire.require(approved['os'] == boot['os'] and
            approved['arch'] == topology['machine']['arch'] and
            approved['machine'] == topology['machine']['type'] and
            approved['emulator'] == firmware_runtime.QEMU and
            type(approved['requires_smm']) is bool and
            wire.digest(approved['capabilities_sha256']),
            'approved_firmware_binding')
        wire.exact(approved['descriptor'], ('path', 'identity'))
        wire.require(wire.digest(approved['descriptor']['identity']['sha256']),
                     'descriptor_digest')
        domain = evidence['domain']
        if purpose == 'local_power':
            wire.exact(domain, ('state', 'stage', 'instance_uuid',
                'source_sha256', 'raw', 'active', 'live_id', 'config_sha256'))
            wire.require(domain['state'] == 'local_power' and
                domain['stage'] in ('original', 'off', 'defined') and
                domain['instance_uuid'] == instance_uuid and
                wire.digest(domain['source_sha256']), 'source_domain')
        elif purpose != 'same_host_reuse':
            wire.exact(domain, ('state', 'instance_uuid', 'live', 'config'))
            wire.require(domain['state'] == 'running' and
                domain['instance_uuid'] == instance_uuid and
                wire.digest(domain['live']) and wire.digest(domain['config']),
                'source_domain')
        else:
            wire.require(domain.get('state') in ('absent', 'inactive') and
                domain.get('instance_uuid') == instance_uuid, 'source_domain')
            wire.exact(domain, ('state', 'instance_uuid', 'xml_sha256') if
                       domain['state'] == 'inactive' else ('state',
                           'instance_uuid'))
    except (wire.Refused, TypeError, KeyError, ValueError):
        common.conflict()


class Unavailable(lun_boot.ResourceUnavailable):
    msg_fmt = 'Qualified same-host firmware observation refused: %(reason)s.'


def same(current, sealed):
    return firmware_observer.projection(
        current) == firmware_observer.projection(
        sealed)


def configure(guest, evidence):
    """Consume the observed subtree and descriptor selection."""
    from nova.virt.libvirt import config
    approved = evidence['approved']
    if (guest.os_arch != approved['arch'] or
            guest.os_mach_type != approved['machine']):
        common.conflict()
    guest.emulator = approved['emulator']
    os = approved['os']
    loader, nvram = os['loader'], os['nvram']
    guest.os_firmware = os['firmware']
    guest.os_loader = loader['path']
    attrs = loader['attributes']
    guest.os_loader_type = attrs.get('type')
    for field in ('readonly', 'secure', 'stateless'):
        value = attrs.get(field)
        setattr(guest, 'os_loader_' + field,
                None if value is None else value == 'yes')
    guest.os_nvram = nvram['path'] if nvram else None
    attrs = nvram['attributes'] if nvram else {}
    guest.os_nvram_template = attrs.get('template')
    guest.os_nvram_format = attrs.get('format')
    guest.os_nvram_template_format = attrs.get('templateFormat')
    guest.os_firmware_features = copy.deepcopy(os['features'])
    if any(feature.root_name == 'smm' for feature in guest.features):
        common.conflict()
    if approved['requires_smm']:
        guest.features.append(config.LibvirtConfigGuestFeatureSMM())


def validate_xml(root, evidence):
    if evidence['profile'] == 'bios_no_files_v1':
        return
    approved = evidence['approved']
    if root.findtext('./devices/emulator') != approved['emulator']:
        common.conflict()
    nodes = root.findall('./features/smm')
    if approved['requires_smm']:
        if (len(nodes) != 1 or dict(nodes[0].attrib) != {'state': 'on'} or
                len(nodes[0])):
            common.conflict()
    elif nodes:
        common.conflict()


def file_backed(topology):
    boot = lun_boot.saved(topology)
    return boot is not None and not (
        boot['os']['firmware'] in (None, 'bios') and
        not boot['os']['loader'] and not boot['os']['nvram'] and
        not boot['os']['features'])


class _RetainedFirmware:
    """Finite local readiness for one retained inactive startup invocation."""
    def __init__(self, session, instance):
        session.action('guest_inputs')
        self.session, self.instance = session, instance
        self.topology = copy.deepcopy(session.topology)
        self.owner = copy.deepcopy(session.owner)
        self.token_id = session.record['id']
        self.evidence = observe(self.topology, instance, self.owner,
                                self.token_id)
        self.ready = False

    def require(self, session, instance):
        if (type(
            self) is not _RetainedFirmware or session is not self.session or
                instance is not self.instance or session.topology !=
                self.topology or session.owner != self.owner or
                session.record['id'] != self.token_id):
            common.conflict()

    def check(self, session, instance):
        self.require(session, instance)
        self.ready = False
        if not same(observe(self.topology, instance, self.owner,
                            self.token_id), self.evidence):
            common.conflict()
        self.ready = True


def prepare_retained(session, instance):
    if file_backed(session.topology):
        session._retained_firmware = _RetainedFirmware(session, instance)


def check_retained(session, instance):
    retained = getattr(session, '_retained_firmware', None)
    if retained is not None:
        if type(retained) is not _RetainedFirmware:
            common.conflict()
        retained.check(session, instance)


def require_retained(session, instance):
    # Called inside the native closure: no conductor or provider I/O here.
    if file_backed(session.topology):
        retained = getattr(session, '_retained_firmware', None)
        if type(retained) is not _RetainedFirmware or not retained.ready:
            common.conflict()
        retained.require(session, instance)
