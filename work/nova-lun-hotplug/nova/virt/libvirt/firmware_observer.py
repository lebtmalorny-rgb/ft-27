# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Finite authority and role derivation beside libvirt."""
import copy
import posixpath

from nova.compute import device_mutation_contract as common
from nova.virt.libvirt import firmware_protocol as wire
from nova.virt.libvirt import lun_boot

# Actual module execution retained for the finite firmware observer.
import sys as _firmware_sys
_FIRMWARE_CODE = _firmware_sys._getframe().f_code


def canonical_path(path):
    wire.require(isinstance(path, str) and path.startswith('/') and
        not path.startswith('//') and path == posixpath.normpath(path) and
        len(path.encode()) <= 4095 and '\x00' not in path, 'resource_path')
    for prefix in ('/dev', '/proc', '/sys', '/run', '/var/run',
                   '/var/lib/libvirt/qemu'):
        wire.require(path != prefix and not path.startswith(prefix + '/'),
                     'namespace_scratch_path')
    return path


def roles(inputs):
    boot = lun_boot.saved(inputs['topology'])
    wire.require(boot is not None, 'missing_accepted_boot')
    os = boot['os']
    loader, nvram = os['loader'], os['nvram']
    if not loader and not nvram and not os['features'] and os[
            'firmware'] in (None, 'bios'):
        return {}
    wire.require(loader is not None and os['firmware'] in (None, 'efi'),
                 'unsupported_firmware')
    attrs = loader['attributes']
    wire.require(attrs.get('type') == 'pflash' and
                 attrs.get('readonly') == 'yes', 'unsupported_loader')
    result = dict(loader=canonical_path(loader['path']))
    if attrs.get('stateless') == 'yes':
        wire.require(nvram is None, 'stateless_nvram')
    else:
        wire.require(nvram is not None, 'missing_existing_nvram')
        attrs = nvram['attributes']
        wire.require(set(attrs) <= {'template', 'format'} and
                     attrs.get('format', 'raw') == 'raw',
                     'unsupported_nvram_format')
        wire.require('template' in attrs, 'missing_accepted_template')
        result['template'] = canonical_path(attrs['template'])
        result['nvram'] = canonical_path(nvram['path'])
    wire.require(len(set(result.values())) == len(result), 'role_alias')
    return result


def binding(request, inputs, identity):
    wire.request(request)
    fields = ('version', 'token_id', 'operation_revision', 'owner',
              'instance_uuid', 'host', 'node', 'cell_uuid', 'topology')
    extra = (() if request['purpose'] == 'same_host_reuse' else
             ('local_power',) if request['purpose'] == 'local_power' else
             ('source',))
    wire.exact(inputs, fields + extra)
    if request['purpose'] not in ('same_host_reuse', 'local_power'):
        wire.exact(inputs['source'], ('live', 'config'))
        wire.require(all(wire.digest(v) for v in inputs['source'].values()),
                     'protected_source')
    wire.require(inputs['version'] == 1 and
                 type(inputs['operation_revision']) is int and
                 inputs['operation_revision'] >= 0, 'operation_revision')
    for key in ('token_id', 'instance_uuid', 'owner'):
        wire.require(inputs[key] == request[key], 'protected_' + key)
    for key in ('host', 'node', 'cell_uuid'):
        wire.require(inputs[key] == identity[key], 'observer_' + key)
    topology = inputs['topology']
    wire.require(type(topology) is dict and
        topology['instance_uuid'] == inputs['instance_uuid'] and
        topology['revision'] == request['topology_revision'] and
        common.digest(topology) == request['topology_sha256'],
        'protected_topology')
    boot = lun_boot.saved(topology)
    wire.require(boot is not None and common.digest(boot) == request[
        'boot_sha256'], 'protected_boot')
    wire.require(boot['origin'] == dict(host=inputs['host'],
        node=inputs['node'], instance_uuid=inputs['instance_uuid']),
        'foreign_firmware_origin')
    wire.require(inputs['owner']['host'] == inputs['host'], 'owner_host')


def projection(evidence):
    """Exclude phase freshness; keep incarnation sealed."""
    ignored = {'operation_revision'}
    if evidence.get('purpose') == 'local_power':
        ignored |= {'nonce', 'domain'}
    return {key: copy.deepcopy(value) for key, value in evidence.items()
            if key not in ignored}


def _capabilities(connection, inputs):
    from lxml import etree
    from nova.virt.libvirt import firmware_runtime
    machine = inputs['topology']['machine']
    xml = connection.getDomainCapabilities(firmware_runtime.QEMU,
        machine['arch'], machine['type'], 'kvm', 0)
    wire.require(isinstance(xml, str) and len(xml.encode()) <= wire.MAX_BYTES,
                 'domain_capabilities_size')
    root = etree.fromstring(xml.encode(), parser=etree.XMLParser(
        resolve_entities=False, no_network=True))
    loader = root.find('./os/loader')
    boot = lun_boot.saved(inputs['topology'])['os']
    wire.require(root.findtext('path') == firmware_runtime.QEMU and
        root.findtext('arch') == machine['arch'] and
        root.findtext('machine') == machine['type'] and loader is not None and
        loader.get('supported') == 'yes', 'domain_capabilities_binding')
    values = [v.text for v in loader.findall('value')]
    enums = {e.get('name'): [v.text for v in e.findall('value')]
             for e in loader.findall('enum')}
    wire.require(boot['loader']['path'] in values and
        'pflash' in enums.get('type', []) and
        'yes' in enums.get('readonly', []) and
        (boot['loader']['attributes'].get('secure') != 'yes' or
         'yes' in enums.get('secure', [])), 'loader_capabilities')
    return common.digest(xml)


def _domain(connection, inputs, requires_smm, principal):
    if 'local_power' in inputs:
        return _local_power_domain(connection, inputs, requires_smm, principal)
    import libvirt
    try:
        domain = connection.lookupByUUIDString(inputs['instance_uuid'])
    except libvirt.libvirtError as exc:
        if exc.get_error_code() == libvirt.VIR_ERR_NO_DOMAIN:
            wire.require('source' not in inputs, 'running_source_required')
            return dict(state='absent', instance_uuid=inputs['instance_uuid'])
        raise wire.Refused('domain_lookup_failed') from exc
    wire.require(domain.UUIDString() == inputs['instance_uuid'],
                 'domain_identity_or_state')
    if 'source' in inputs:
        wire.require(domain.isActive() and domain.isPersistent() and
            domain.info()[0] == libvirt.VIR_DOMAIN_RUNNING,
            'running_source_required')
        xmls = dict(live=domain.XMLDesc(0),
                    config=domain.XMLDesc(libvirt.VIR_DOMAIN_XML_INACTIVE))
        hashes = {scope: common.digest(xml) for scope, xml in xmls.items()}
        wire.require(hashes == inputs['source'], 'running_source_drift')
        for xml in xmls.values():
            _domain_xml(xml, inputs, requires_smm, principal)
        return dict(state='running', instance_uuid=inputs['instance_uuid'],
                    **hashes)
    wire.require(not domain.isActive(), 'domain_identity_or_state')
    xml = domain.XMLDesc(libvirt.VIR_DOMAIN_XML_INACTIVE)
    _domain_xml(xml, inputs, requires_smm, principal)
    return dict(state='inactive', instance_uuid=inputs['instance_uuid'],
                xml_sha256=common.digest(xml))


def _local_power_domain(connection, inputs, requires_smm, principal):
    import libvirt
    from lxml import etree
    power = inputs['local_power']
    wire.exact(power, ('stage', 'source', 'definition'))
    source, stage = power['source'], power['stage']
    wire.require(stage in ('original', 'off', 'defined') and
                 source['view'] == inputs['topology'], 'local_power_source')
    try:
        domain = connection.lookupByUUIDString(inputs['instance_uuid'])
    except libvirt.libvirtError as exc:
        wire.require(exc.get_error_code() == libvirt.VIR_ERR_NO_DOMAIN and
            source['mode'] == 'absent' and stage != 'defined',
            'local_power_domain_missing')
        return dict(state='local_power', stage=stage,
            instance_uuid=inputs['instance_uuid'],
            source_sha256=common.digest(source), raw=None, active=False,
            live_id=None, config_sha256=None)
    wire.require(domain.UUIDString() == inputs['instance_uuid'] and
                 domain.isPersistent(), 'local_power_domain_identity')
    raw, active = domain.info()[0], bool(domain.isActive())
    live = domain.XMLDesc(0)
    config = domain.XMLDesc(libvirt.VIR_DOMAIN_XML_INACTIVE)
    root = etree.fromstring(live.encode())
    live_id = root.get('id')
    live_id = int(live_id) if live_id not in (None, '-1') else None
    expected = inputs
    if stage == 'defined':
        definition = power['definition']
        wire.exact(definition, ('config_sha256', 'boot'))
        wire.require(not active and raw == 5 and live_id is None and
            common.digest(config) == definition['config_sha256'],
            'local_power_definition_drift')
        expected = copy.deepcopy(inputs)
        expected['topology']['machine']['boot'] = definition['boot']
    else:
        wire.require(source['mode'] == 'present' and
            common.digest(config) == source['source']['config'],
            'local_power_original_config_drift')
        before = source['before']
        if stage == 'original':
            wire.require(raw == before['raw'] and active == before[
                'active'] and
                live_id == before['live_id'] and common.digest(live) ==
                source['source']['live'], 'local_power_original_run_drift')
        else:
            wire.require(not active and raw == 5 and live_id is None,
                         'local_power_original_not_off')
    for xml in (live, config):
        _domain_xml(xml, expected, requires_smm, principal)
    return dict(state='local_power', stage=stage,
        instance_uuid=inputs['instance_uuid'], source_sha256=common.digest(
            source),
        raw=raw, active=active, live_id=live_id,
            config_sha256=common.digest(config))


def _domain_xml(xml, inputs, requires_smm, principal):
    from lxml import etree
    wire.require(len(xml.encode()) <= wire.MAX_BYTES, 'domain_xml_size')
    root = etree.fromstring(xml.encode(), parser=etree.XMLParser(
        resolve_entities=False, no_network=True))
    topology = inputs['topology']
    machine = topology['machine']
    wire.require(root.findtext('uuid') == inputs['instance_uuid'] and
        root.get('type') == 'kvm' and
        root.find('./os/type').get('arch') == machine['arch'] and
        root.find('./os/type').get('machine') == machine['type'],
        'domain_machine_binding')
    lun_boot.check(root, topology)
    from nova.virt.libvirt import firmware_runtime
    wire.require(root.findtext(
        './devices/emulator') == firmware_runtime.QEMU and
        not root.nsmap, 'domain_security_override')
    seen = set()
    for label in root.findall('.//seclabel'):
        wire.require(label.getparent() is root and
            label.get('model') not in seen, 'resource_security_override')
        seen.add(label.get('model'))
        if label.get('model') == 'none':
            wire.require(label.get('type') == 'none' and not len(label) and
                set(label.attrib) <= {'model', 'type', 'relabel'} and
                label.get('relabel', 'no') == 'no', 'domain_security_override')
            continue
        wire.require(label.get('model') == 'dac' and label.get('type') in
            ('dynamic', 'static') and set(label.attrib) <=
            {'model', 'type', 'relabel'} and label.get('relabel', 'yes') in
            ('yes', 'no'), 'domain_security_override')
        if label.get('type') == 'static':
            wire.require(label.find('label') is not None, 'missing_dac_label')
        for child in label:
            wire.require(child.tag in ('label', 'imagelabel') and
                not child.attrib and not len(child) and child.text in (
                    '%s:%s' % (principal['uid'], principal['gid']),
                    '+%s:+%s' % (principal['uid'], principal['gid'])),
                'domain_dac_principal_override')
    smm = root.findall('./features/smm')
    wire.require((not smm and not requires_smm) or
        (len(smm) == 1 and requires_smm and dict(smm[0].attrib) ==
         {'state': 'on'} and not len(smm[0])), 'domain_smm_conflict')


def protected_inputs(context, request):
    from nova import objects
    if request['purpose'] == 'same_host_reuse':
        return objects.InstanceDeviceMutation.startup_firmware_inputs(
            context, request['token_id'], request['owner'])
    if request['purpose'] == 'initial_lun_attach':
        return objects.VolumeHotplugOperation.initial_firmware_inputs(
            context, request['token_id'], request['owner'])
    if request['purpose'] == 'local_power':
        return objects.InstanceDeviceMutation.local_power_firmware_inputs(
            context, request['token_id'], request['owner'])
    if request['purpose'] == 'lun_adoption':
        return objects.InstanceDeviceMutation.adoption_firmware_inputs(
            context, request['token_id'], request['owner'])
    raise wire.Refused('unsupported_purpose')


class Observer:
    """Read-only protected lookup, finite same-host probe, fresh lookup."""
    def __init__(self, runtime, context):
        from nova.virt.libvirt import firmware_runtime
        wire.require(type(runtime) is firmware_runtime.Runtime,
                     'unqualified_runtime')
        self.runtime = runtime
        self.context = context

    def _inputs(self, request):
        inputs = protected_inputs(self.context, request)
        binding(request, inputs, self.runtime.profile)
        return inputs

    def observe(self, request):
        from nova.virt.libvirt import firmware_helper
        from nova.virt.libvirt import firmware_host
        from nova.virt.libvirt import firmware_runtime
        wire.request(request)
        inputs = self._inputs(request)
        before = self.runtime.current()
        resources = roles(inputs)
        boot = lun_boot.saved(inputs['topology'])
        wire.require(bool(resources), 'use_bios_no_file_branch')
        matches = []
        for path in self.runtime.profile['descriptors']:
            data, identity = firmware_runtime.file_snapshot(path, pinned=True)
            wire.require(identity == self.runtime.pins[path],
                         'firmware_descriptor_changed')
            import json
            descriptor = json.loads(data, object_pairs_hook=wire._pairs)
            if firmware_host.descriptor_matches(descriptor, boot['os'],
                    inputs['topology']['machine']):
                matches.append((path, identity, descriptor))
        wire.require(len(matches) == 1, 'firmware_descriptor_selection')
        path, descriptor_identity, descriptor = matches[0]
        smm = 'requires-smm' in descriptor['features']
        capabilities = _capabilities(self.runtime.connection, inputs)
        domain = _domain(self.runtime.connection, inputs, smm,
                         before['principal'])
        observed = {}
        for role, filename in resources.items():
            data, identity = firmware_runtime.file_snapshot(
                filename, immutable=role != 'nvram')
            if role == 'nvram':
                # Explicit/default raw is bound by this exact libvirt source
                # profile and the selected raw descriptor. Raw has no header
                # or backing-chain interpretation; mutable bytes are not an
                # immutable firmware identity or a readiness fingerprint.
                wire.require(identity['size'] > 0, 'empty_nvram')
            observed[role] = firmware_host.resource_projection(dict(
                identity, role=role, path=filename))
        probe = firmware_helper.probe(before['principal'], resources)
        for result in probe['resources']:
            role = result['role']
            source = observed[role]
            import os
            wire.require(source['dev'] == os.makedev(result['dev_major'],
                result['dev_minor']) and source['ino'] == result['ino'] and
                source['mount_id'] == result['mount_id_old'] and
                all(source[k] == result[k] for k in ('uid', 'gid', 'mode')),
                'probe_resource_substitution')
            data, identity = firmware_runtime.file_snapshot(
                resources[role], immutable=role != 'nvram')
            wire.require(role != 'nvram' or identity['size'] > 0,
                         'nvram_became_empty')
            wire.require(firmware_host.resource_projection(dict(identity,
                role=role, path=resources[role])) == source,
                'resource_changed_during_probe')
            source['kernel'] = firmware_host.resource_projection(result)
        wire.require(_capabilities(self.runtime.connection, inputs) ==
                     capabilities, 'domain_capabilities_changed')
        wire.require(_domain(self.runtime.connection, inputs, smm,
                         before['principal']) == domain,
                     'domain_changed_during_probe')
        wire.require(self.runtime.current() == before,
                     'profile_changed_during_probe')
        wire.require(self._inputs(request) == inputs,
                     'authority_changed_during_probe')
        # Nonce is validated by transport and is not durable plan identity.
        result = dict(profile='local_file_dac_v1', token_id=inputs['token_id'],
            instance_uuid=inputs['instance_uuid'], owner=inputs['owner'],
            operation_revision=inputs['operation_revision'],
            topology_revision=request['topology_revision'],
            topology_sha256=request['topology_sha256'],
            boot_sha256=request['boot_sha256'], domain=domain,
            provenance=before, resources=observed,
            approved=dict(os=copy.deepcopy(boot['os']),
                arch=inputs['topology']['machine']['arch'],
                machine=inputs['topology']['machine']['type'],
                emulator=firmware_runtime.QEMU, requires_smm=smm,
                capabilities_sha256=capabilities,
                descriptor=dict(path=path, identity=descriptor_identity)))

        if request['purpose'] != 'same_host_reuse':
            result.update(purpose=request['purpose'], nonce=request['nonce'])
        return result
