# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
import sys
import types
from unittest import mock

from lxml import etree

from nova.compute import device_mutation_contract as common
from nova.tests.unit.virt.libvirt import test_lun_firmware_observer as peers
from nova.virt.libvirt import firmware_observer
from nova.virt.libvirt import firmware_protocol as wire
from nova.virt.libvirt import lun_boot


class InitialFirmwareTest(peers.unittest.TestCase):
    fixture = peers.ObserverTest.fixture

    def test_initial_purpose_accepts_only_sealed_running_live_and_config(self):
        inputs, request = self.fixture()
        request['purpose'] = 'initial_lun_attach'
        root = etree.fromstring(('<domain type="kvm"><uuid>%s</uuid><os>'
            '<type arch="x86_64" machine="pc-q35-8.2">hvm</type></os>'
            '<features><smm state="on"/></features><devices><emulator>'
            '/usr/bin/qemu-system-x86_64</emulator></devices></domain>' %
            inputs['instance_uuid']).encode())
        lun_boot.apply(root, inputs['topology']['machine']['boot'])
        xml = etree.tostring(root).decode()
        inputs['source'] = dict(live=common.digest(xml),
                                config=common.digest(xml))
        wire.request(request)
        firmware_observer.binding(request, inputs, dict(host='compute1',
            node='node1', cell_uuid=inputs['cell_uuid']))
        connection = mock.Mock()
        domain = connection.lookupByUUIDString.return_value
        domain.UUIDString.return_value = inputs['instance_uuid']
        domain.isActive.return_value = True
        domain.isPersistent.return_value = True
        domain.info.return_value = (1, 0, 0, 0, 0)
        domain.XMLDesc.return_value = xml
        with mock.patch.dict(sys.modules, libvirt=types.SimpleNamespace(
                libvirtError=RuntimeError, VIR_ERR_NO_DOMAIN=42,
                VIR_DOMAIN_XML_INACTIVE=2, VIR_DOMAIN_RUNNING=1)):
            observed = firmware_observer._domain(connection, inputs, True,
                dict(uid=1001, gid=1002))
            self.assertEqual('running', observed['state'])
            domain.XMLDesc.assert_any_call(0)
            domain.XMLDesc.assert_any_call(2)
            domain.XMLDesc.side_effect = [xml, xml + ' ']
            self.assertRaises(wire.Refused, firmware_observer._domain,
                connection, inputs, True, dict(uid=1001, gid=1002))
            domain.XMLDesc.side_effect = None
            domain.isActive.return_value = False
            self.assertRaises(wire.Refused, firmware_observer._domain,
                connection, inputs, True, dict(uid=1001, gid=1002))
