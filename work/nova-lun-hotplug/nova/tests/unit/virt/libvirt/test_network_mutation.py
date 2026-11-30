# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

from nova import exception
from nova import test
from nova.tests.unit.virt.libvirt import test_lun_topology as fixture
from nova.virt.libvirt import device_mutation as subject


NIC = '''<interface type="bridge"><mac address="fa:16:3e:00:00:08"/>
<source bridge="br-test"/><model type="virtio"/><target dev="tap-test"/>
<address type="pci" domain="0" bus="0" slot="7" function="0"/></interface>'''
BINDING = dict(port_id=fixture.VOLUME, mac='fa:16:3e:00:00:08')


class NetworkDescriptorTest(test.NoDBTestCase):
    def test_unmanaged_exact_interface_while_independent_disk_appears(self):
        baseline = subject.capture_network(fixture.UUID,
            {'config': fixture.XML}, running=False, topology=None)
        other = '<disk><target dev="vdc"/></disk>'
        after = fixture.XML.replace('</devices>', NIC + other + '</devices>')
        proof = subject.network_attach(baseline, {'config': after}, BINDING,
                                        NIC)
        self.assertEqual('interface:fa:16:3e:00:00:08',
            proof['delta']['identity'])
        self.assertRaises(exception.DeviceMutationConflict,
            subject.network_attach, baseline,
            {'config': after.replace('br-test', 'wrong-bridge')}, BINDING, NIC)

    def test_detach_requires_exact_seen_target_then_no_target_in_every_scope(
        self):
        before = fixture.XML.replace('</devices>', NIC + '</devices>')
        baseline = subject.capture_network(fixture.UUID,
            {'config': before, 'live': before}, running=True, topology=None)
        proof = subject.network_detach(baseline,
            {'config': fixture.XML, 'live': fixture.XML}, BINDING, NIC)
        self.assertEqual('interface_detach', proof['kind'])
        self.assertRaises(exception.DeviceMutationConflict,
            subject.network_detach, baseline,
            {'config': fixture.XML, 'live': before}, BINDING, NIC)
        self.assertRaises(exception.DeviceMutationConflict,
            subject.network_detach, baseline,
            {'config': fixture.XML, 'live': fixture.XML}, BINDING,
            NIC.replace('br-test', 'wrong-bridge'))

    def test_managed_no_change_rejects_source_drift(self):
        baseline = subject.capture(fixture.UUID, {'config': fixture.XML},
                                   running=False, topology=None)
        # A retained topology revision selects the actual managed branch.
        baseline['topology_revision'] = 7
        after = fixture.XML.replace('<interface type="bridge">',
            '<interface type="bridge"><source bridge="wrong"/>')
        self.assertRaises(exception.DeviceMutationConflict,
            subject.network_no_change, baseline, {'config': after})
