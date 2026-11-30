# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Private source replacement proof, not a libvirt/runtime qualification."""
from types import SimpleNamespace

from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception, test
from nova.virt.libvirt import ordinary_swap_xml as xml


class SwapXMLTest(test.NoDBTestCase):
    auth = '<auth username="nova"><secret type="ceph" uuid="' + uuids.secret + '"/></auth>'

    def disk(self, source, kind='block', fmt='raw', auth='', backing='', cache='writeback'):
        return ('<disk type="' + kind + '" device="disk"><driver name="qemu" type="' + fmt +
            '" cache="' + cache + '" io="native"/>' + auth + source + backing +
            '<target dev="vdb" bus="virtio"/><serial>old-serial</serial><alias name="ua-old"/>'
            '<address type="pci" domain="0x0" bus="0x0" slot="0x5" function="0x0"/></disk>')

    def domain(self, disk, live=False):
        return ('<domain type="kvm"' + (' id="9"' if live else '') + '><uuid>' + uuids.instance +
                '</uuid><name>guest</name><devices>' + disk + '</devices></domain>')

    def network(self, index=None, auth=''):
        return ('<source protocol="rbd" name="pool/new"' +
                ('' if index is None else ' index="' + str(index) + '"') +
                '><host name="192.0.2.80" port="6789"/>' + auth + '</source>')

    def scenario(self):
        old = self.disk('<source dev="/dev/old"/>')
        old_live = self.disk('<source dev="/dev/old" index="3"/>')
        new = self.disk(self.network(), kind='network', auth=self.auth, cache='none')
        proof = xml.Proof(uuids.instance, 'vdb',
            dict(live=self.domain(old_live, True), config=self.domain(old)), old, new)
        mirror = ('<mirror type="network" job="copy" ready="yes"><format type="raw"/>' +
                  self.network(11, self.auth) + '</mirror>')
        copying = self.domain(old_live.replace('</disk>', mirror + '</disk>'), True)
        return proof, copying

    def test_new_auth_can_use_either_qualified_location_while_frontend_stays_old(self):
        for nested in (True, False):
            proof, copying = self.scenario()
            self.assertTrue(proof.ready(copying, SimpleNamespace(job=2, cur=4096, end=4096)))
            auth = '' if nested else self.auth
            live = self.disk(self.network(11, self.auth if nested else ''), kind='network', auth=auth)
            config = self.disk(self.network(None, self.auth if nested else ''), kind='network', auth=auth)
            self.assertTrue(proof.verify(dict(live=self.domain(live, True), config=self.domain(config))))

    def test_auth_index_and_frontend_drift_are_not_runtime_normalization(self):
        for changed in ('secret', 'duplicate', 'index', 'cache', 'serial', 'unknown_auth_child'):
            proof, copying = self.scenario()
            self.assertTrue(proof.ready(copying, SimpleNamespace(job=2, cur=4096, end=4096)))
            disk = self.disk(self.network(11, self.auth), kind='network')
            if changed == 'secret':
                disk = disk.replace(uuids.secret, uuids.other_secret)
            elif changed == 'duplicate':
                disk = disk.replace('<source ', self.auth + '<source ')
            elif changed == 'index':
                disk = disk.replace('index="11"', 'index="12"')
            elif changed == 'cache':
                disk = disk.replace('cache="writeback"', 'cache="none"')
            elif changed == 'serial':
                disk = disk.replace('old-serial', 'new-serial')
            else:
                disk = disk.replace('</auth>', '<unknown/></auth>')
            self.assertRaises(exception.DeviceMutationConflict, proof.verify,
                              dict(live=self.domain(disk, True)))

    def test_mirror_identity_drift_and_duplicate_runtime_ids_refuse_before_pivot(self):
        for changed in ('index="3"', 'index="4294967296"', 'index="0"'):
            proof, copying = self.scenario()
            self.assertRaises(exception.DeviceMutationConflict, proof.ready,
                copying.replace('index="11"', changed), SimpleNamespace(job=2, cur=4096, end=4096))
        proof, copying = self.scenario()
        self.assertFalse(proof.ready(copying, SimpleNamespace(job=2, cur=1, end=4096)))
        self.assertRaises(exception.DeviceMutationConflict, proof.ready,
            copying.replace('index="11"', 'index="12"'), SimpleNamespace(job=2, cur=4096, end=4096))

    def test_known_file_backing_and_format_are_source_owned(self):
        backing = ('<backingStore type="file"><format type="raw"/><source file="/images/base"/>'
                   '<backingStore/></backingStore>')
        old = self.disk('<source file="/images/overlay"/>', kind='file', fmt='qcow2', backing=backing)
        new = self.disk('<source dev="/dev/new"/>')
        proof = xml.Proof(uuids.instance, 'vdb', dict(live=self.domain(old, True), config=self.domain(old)), old, new)
        mirror = '<mirror type="block" job="copy" ready="yes"><format type="raw"/><source dev="/dev/new" index="17"/></mirror>'
        self.assertTrue(proof.ready(self.domain(old.replace('</disk>', mirror + '</disk>'), True),
                                   SimpleNamespace(job=2, cur=4096, end=4096)))
        self.assertTrue(proof.verify(dict(live=self.domain(new.replace('dev="/dev/new"',
            'dev="/dev/new" index="17"'), True), config=self.domain(new))))
        self.assertRaises(exception.DeviceMutationConflict, proof.verify,
            dict(config=self.domain(new.replace('</disk>', backing + '</disk>'))))

    def test_file_mirror_legacy_attributes_and_metadata_cache_bind_exactly(self):
        old = self.disk('<source dev="/dev/old"/>')
        cache = '<metadata_cache><max_size unit="bytes">4096</max_size></metadata_cache>'
        new = self.disk('<source file="/images/new"/>', kind='file', fmt='qcow2').replace(
            'io="native"/>', 'io="native">' + cache + '</driver>')
        proof = xml.Proof(uuids.instance, 'vdb', dict(live=self.domain(old, True), config=self.domain(old)), old, new)
        mirror = ('<mirror type="file" file="/images/new" format="qcow2" job="copy" ready="yes">'
                  '<format type="qcow2">' + cache + '</format><source file="/images/new" index="17"/></mirror>')
        copying = self.domain(old.replace('</disk>', mirror + '</disk>'), True)
        self.assertTrue(proof.ready(copying, SimpleNamespace(job=2, cur=4096, end=4096)))
        self.assertTrue(proof.verify(dict(live=self.domain(new.replace('file="/images/new"',
            'file="/images/new" index="17"'), True), config=self.domain(new))))
        for bad in (copying.replace('file="/images/new" format=', 'file="/images/foreign" format='),
                    copying.replace('4096', '8192')):
            self.assertRaises(exception.DeviceMutationConflict, proof.ready, bad,
                              SimpleNamespace(job=2, cur=4096, end=4096))
