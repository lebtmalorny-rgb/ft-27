# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
import unittest
from lxml import etree
from nova.virt.libvirt import config


class FirmwareConfigTest(unittest.TestCase):
    def test_smm_serializes_single_state_element(self):
        root = config.LibvirtConfigGuestFeatureSMM().format_dom()
        self.assertEqual('smm', root.tag)
        self.assertEqual({'state': 'on'}, dict(root.attrib))
        self.assertEqual(0, len(root))

    def test_exact_loader_nvram_features_roundtrip(self):
        source = etree.fromstring(b'''<domain type="kvm"><os firmware="efi">
          <type arch="x86_64" machine="pc-q35-8.2">hvm</type>
          <loader type="pflash" readonly="yes" secure="no"
                  stateless="no">/CODE.fd</loader>
          <nvram template="/VARS.fd" format="raw"
                 templateFormat="raw">/guest.fd</nvram>
          <firmware><feature name="secure-boot" enabled="no"/></firmware>
          </os><features><smm state="on"/></features>
          <devices><emulator>/usr/bin/qemu-system-x86_64</emulator></devices>
          </domain>''')
        guest = config.LibvirtConfigGuest()
        guest.parse_dom(source)
        actual = guest.format_dom()
        for path in ('./os/loader', './os/nvram', './os/firmware/feature',
                     './features/smm', './devices/emulator'):
            self.assertIsNotNone(actual.find(path))
            self.assertEqual(dict(source.find(path).attrib),
                             dict(actual.find(path).attrib))
            self.assertEqual(source.find(path).text, actual.find(path).text)
        self.assertEqual('x86_64', actual.find('./os/type').get('arch'))

    def test_stateless_serialization_has_no_nvram(self):
        guest = config.LibvirtConfigGuest()
        guest.virt_type = 'kvm'
        guest.os_type = 'hvm'
        guest.os_loader = '/CODE.fd'
        guest.os_loader_type = 'pflash'
        guest.os_loader_stateless = True
        self.assertIsNone(guest.format_dom().find('./os/nvram'))

    def test_ordinary_smm_vocabulary_roundtrips_without_losing_devices(
            self):
        from unittest import mock
        from nova.virt.libvirt import guest as guest_module
        for smm in ('<smm state="off"/>', '<smm/>',
                    '<smm state="on"><tseg unit="MiB">16</tseg></smm>'):
            xml = ('<domain type="kvm"><os><type>hvm</type></os>'
                   '<features>' + smm + '</features><devices>'
                   '<disk type="file" device="disk"><source file="/disk"/>'
                   '<target dev="vda" bus="virtio"/></disk>'
                   '</devices></domain>')
            with self.subTest(smm=smm):
                domain = mock.Mock()
                domain.XMLDesc.return_value = xml
                with mock.patch.object(guest_module, 'libvirt', mock.Mock()):
                    guest = guest_module.Guest(domain)
                self.assertEqual(1, len(guest.get_all_devices()))
                parsed = guest.get_config()
                actual = parsed.format_dom().find('./features/smm')
                self.assertEqual(etree.tostring(etree.fromstring(smm)),
                                 etree.tostring(actual))
