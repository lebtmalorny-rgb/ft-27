# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
import copy
import importlib
import importlib.util
import unittest
from unittest import mock

from nova.compute import device_mutation_contract as common
from nova.virt.libvirt import firmware_protocol as wire


class ObserverTest(unittest.TestCase):
    def module(self):
        name = 'nova.virt.libvirt.firmware_observer'
        self.assertIsNotNone(importlib.util.find_spec(name),
                             'finite observer provider missing')
        return importlib.import_module(name)

    def fixture(self, stateless=False):
        boot = dict(version=1, bindings={}, devices=[],
            origin=dict(host='compute1', node='node1',
                instance_uuid='22222222-2222-4222-8222-222222222222'),
            os=dict(firmware='efi', boot=[], bios=None, bootmenu=None,
                smbios=None, features=[],
                loader=dict(path='/usr/share/OVMF/CODE.fd', attributes=dict(
                    readonly='yes', type='pflash', stateless='yes'
                    if stateless else 'no')),
                nvram=None if stateless else dict(path='/var/lib/libvirt/nvram'
                    '/guest.fd', attributes=dict(template='/usr/share/OVMF/'
                    'VARS.fd', format='raw'))))
        topology = dict(schema_version=2, revision=4,
            instance_uuid=boot['origin']['instance_uuid'],
            machine=dict(uuid=boot['origin']['instance_uuid'],
                domain_type='kvm', arch='x86_64', type='pc-q35-8.2',
                    boot=boot))
        owner = dict(role='compute', id='worker', host='compute1',
            generation=1)
        inputs = dict(version=1,
            token_id='11111111-1111-4111-8111-111111111111',
            operation_revision=5, owner=owner, instance_uuid=topology[
                'instance_uuid'], host='compute1', node='node1',
            cell_uuid='33333333-3333-4333-8333-333333333333',
                topology=topology)
        request = dict(version=1, purpose='same_host_reuse', nonce='a' * 64,
            token_id=inputs['token_id'], instance_uuid=inputs['instance_uuid'],
            owner=owner, topology_revision=4,
            topology_sha256=common.digest(topology),
            boot_sha256=common.digest(boot))
        return inputs, request

    def test_roles_are_derived_from_protected_boot(self):
        p = self.module()
        for stateless in (True, False):
            inputs, request = self.fixture(stateless)
            before = copy.deepcopy(inputs)
            roles = p.roles(inputs)
            self.assertEqual(['loader'] if stateless else
                             ['loader', 'template', 'nvram'], list(roles))
            self.assertEqual(before, inputs)
            self.assertEqual('/usr/share/OVMF/CODE.fd', roles['loader'])

    def test_unsafe_paths_and_unsupported_nvram_format_refuse(self):
        p = self.module()
        for path in ('/dev/nvram', '/proc/x', '/sys/x', '/a/../b',
                     '/var/lib/libvirt/qemu/domain-x/nvram'):
            inputs, request = self.fixture()
            inputs['topology']['machine']['boot']['os']['nvram']['path'] = path
            with self.subTest(path=path), self.assertRaises(wire.Refused):
                p.roles(inputs)
        inputs, request = self.fixture()
        inputs['topology']['machine']['boot']['os']['nvram'][
            'attributes']['format'] = 'qcow2'
        self.assertRaises(wire.Refused, p.roles, inputs)

    def test_binding_checks_independent_protected_host_cell_node_owner(self):
        p = self.module()
        inputs, request = self.fixture()
        host = dict(host='compute1', node='node1',
                    cell_uuid=inputs['cell_uuid'])
        p.binding(request, inputs, host)
        for key in ('host', 'node', 'cell_uuid'):
            with self.subTest(key=key), self.assertRaises(wire.Refused):
                p.binding(request, inputs, dict(host, **{key: 'other'}))
        for changes in ({'owner': dict(inputs['owner'], generation=2)},
                        {'operation_revision': -1}):
            with self.subTest(changes=changes), self.assertRaises(
                wire.Refused):
                p.binding(request, dict(inputs, **changes), host)

    def test_phase_revision_not_stable_resource_identity(self):
        p = self.module()
        a = dict(profile='local_file_dac_v1', operation_revision=5,
                 observer_incarnation='a' * 64, resources={'nvram': {
                     'ino': 1}})
        b = dict(a, operation_revision=6)
        self.assertEqual(p.projection(a), p.projection(b))
        self.assertNotEqual(p.projection(a), p.projection(dict(b,
            observer_incarnation='b' * 64)))

    def test_real_provider_missing_domain_stateless_and_stateful(self):
        p = self.module()
        self.assertTrue(hasattr(p, 'Observer'), 'actual provider missing')
        from nova.tests.unit.virt.libvirt import test_lun_firmware_host
        from nova.virt.libvirt import firmware_helper
        from nova import objects
        import json
        import sys
        import types

        class NoDomain(Exception):
            def get_error_code(self):
                return 42
        libvirt = types.SimpleNamespace(libvirtError=NoDomain,
            VIR_ERR_NO_DOMAIN=42, VIR_DOMAIN_XML_INACTIVE=2)
        for stateless in (False, True):
            inputs, request = self.fixture(stateless)
            with test_lun_firmware_host.HostTest.runtime_peer(
                    self) as (runtime, files, launch), \
                    mock.patch.dict(sys.modules, libvirt=libvirt), \
                    mock.patch.object(objects.InstanceDeviceMutation,
                        'startup_firmware_inputs', return_value=inputs):
                runtime.connection.lookupByUUIDString.side_effect = NoDomain()

                def helper_peer(argv, **kwargs):
                    roles = p.roles(inputs)
                    resources = []
                    for role, path in roles.items():
                        mutable = role == 'nvram'
                        resources.append(dict(role=role, dev_major=0,
                            dev_minor=8, ino=abs(hash(path)),
                                mount_id=2**32 + 4,
                            mount_id_old=1, mount_flags=0,
                            uid=1001 if mutable else 0,
                            gid=1002 if mutable else 0, mode=33188,
                            size=len(files[path]), attributes=0,
                            attributes_mask=52))
                    return mock.Mock(returncode=0, stderr=b'',
                        stdout=json.dumps(
                        dict(version=1, uid=1001, gid=1002, groups=[1002],
                             resources=resources)).encode())
                with mock.patch.object(firmware_helper.subprocess, 'run',
                                       side_effect=helper_peer):
                    observer = p.Observer(runtime, mock.Mock())
                    result = observer.observe(request)
                    self.assertEqual('absent', result['domain']['state'])
                    self.assertEqual(stateless, 'nvram' not in result[
                        'resources'])
                    self.assertTrue(result['approved']['requires_smm'])
                    self.assertEqual(request['boot_sha256'], result[
                        'boot_sha256'])
                    if not stateless:
                        self.assertNotIn('sha256', result['resources'][
                            'nvram'])
                        self.assertNotIn('mtime_ns', result['resources'][
                            'nvram'])
                        files['/var/lib/libvirt/nvram/guest.fd'] += (
                            b'normal write')
                        self.assertEqual(p.projection(result), p.projection(
                            observer.observe(dict(request, nonce='b' * 64))))
                        files['/var/lib/libvirt/nvram/guest.fd'] = (
                            b'raw mutable data')
                        self.assertEqual(p.projection(result), p.projection(
                            observer.observe(dict(request, nonce='c' * 64))))
                    if not stateless:
                        def truncate_peer(*args, **kwargs):
                            result = helper_peer(*args, **kwargs)
                            files['/var/lib/libvirt/nvram/guest.fd'] = b''
                            return result
                        with mock.patch.object(firmware_helper.subprocess,
                                'run', side_effect=truncate_peer):
                            self.assertRaises(wire.Refused, observer.observe,
                                              request)
                        files['/var/lib/libvirt/nvram/guest.fd'] = b'raw data'
                    altered = copy.deepcopy(inputs)
                    altered['owner']['generation'] += 1
                    with mock.patch.object(objects.InstanceDeviceMutation,
                            'startup_firmware_inputs', side_effect=[inputs,
                                altered]):
                        self.assertRaises(wire.Refused, observer.observe,
                            request)

    def test_libvirt_10_0_refuses_newer_template_format_xml_attribute(self):
        p = self.module()
        inputs, unused = self.fixture()
        inputs['topology']['machine']['boot']['os']['nvram'][
            'attributes']['templateFormat'] = 'raw'
        self.assertRaises(wire.Refused, p.roles, inputs)

    def test_actual_domain_caps_binding(self):
        p = self.module()
        self.assertTrue(hasattr(p, '_capabilities'),
                        'actual matching libvirt capabilities missing')
        inputs, unused = self.fixture()
        connection = mock.Mock()
        valid = ('<domainCapabilities><path>/usr/bin/qemu-system-x86_64</path>'
            '<arch>x86_64</arch><machine>pc-q35-8.2</machine>'
            '<os supported="yes">'
            '<loader supported="yes"><value>/usr/share/OVMF/CODE.fd</value>'
            '<enum name="type"><value>pflash</value></enum>'
            '<enum name="readonly"><value>yes</value></enum></loader></os>'
            '</domainCapabilities>')
        connection.getDomainCapabilities.return_value = valid
        self.assertEqual(64, len(p._capabilities(connection, inputs)))
        connection.getDomainCapabilities.return_value = valid.replace(
            'CODE.fd', 'other.fd')
        self.assertRaises(wire.Refused, p._capabilities, connection, inputs)

    def test_existing_domain_identical_dac_and_smm_are_observed(self):
        p = self.module()
        import inspect
        self.assertIn('principal', inspect.signature(p._domain).parameters)
        from lxml import etree
        from nova.virt.libvirt import lun_boot
        inputs, unused = self.fixture()
        root = etree.fromstring(('<domain type="kvm"><uuid>%s</uuid><os>'
            '<type arch="x86_64" machine="pc-q35-8.2">hvm</type></os>'
            '<features><smm state="on"/></features><devices><emulator>'
            '/usr/bin/qemu-system-x86_64</emulator></devices>'
            '<seclabel type="dynamic" model="dac" relabel="yes">'
            '<label>+1001:+1002</label><imagelabel>+1001:+1002</imagelabel>'
            '</seclabel></domain>' % inputs['instance_uuid']).encode())
        lun_boot.apply(root, inputs['topology']['machine']['boot'])
        connection = mock.Mock()
        domain = connection.lookupByUUIDString.return_value
        domain.UUIDString.return_value = inputs['instance_uuid']
        domain.isActive.return_value = False
        domain.XMLDesc.return_value = etree.tostring(root).decode()
        import sys
        import types
        with mock.patch.dict(sys.modules, libvirt=types.SimpleNamespace(
                libvirtError=RuntimeError, VIR_ERR_NO_DOMAIN=42,
                VIR_DOMAIN_XML_INACTIVE=2)):
            # Exact selected DAC is allowed; an override cannot repair access.
            self.assertEqual('inactive', p._domain(connection, inputs, True,
                dict(uid=1001, gid=1002))['state'])
            original = domain.XMLDesc.return_value
            for replacement in ('<smm state="off"/>', '<smm/>',
                    '<smm state="on"><tseg unit="MiB">16</tseg></smm>'):
                domain.XMLDesc.return_value = original.replace(
                    '<smm state="on"/>', replacement)
                self.assertRaises(wire.Refused, p._domain, connection, inputs,
                                  True, dict(uid=1001, gid=1002))
            domain.XMLDesc.return_value = original.replace(
                '+1001:+1002', '+999:+1002')
            self.assertRaises(wire.Refused, p._domain, connection, inputs,
                True,
                              dict(uid=1001, gid=1002))
