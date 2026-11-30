# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""CDROM consumers in another Guest, with actual regular-file observations."""
import os
from types import SimpleNamespace

import fixtures
from lxml import etree
from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception, test
from nova.privsep import ordinary_local_file as local
from nova.privsep import ordinary_nfs_graph as graph
from nova.tests.unit.privsep.test_ordinary_nfs_graph import NfsPinnedABI
from nova.virt.libvirt import ordinary_cdrom as cdrom
from nova.virt.libvirt import ordinary_nfs_swap as inventory


class OrdinaryCdromInventoryTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        self.abi = self.useFixture(NfsPinnedABI())
        selected_dir = self.useFixture(fixtures.TempDir()).path
        self.selected = os.path.join(selected_dir, 'volume')
        with open(self.selected, 'wb') as stream:
            stream.truncate(1024 ** 2)
        mounted = self.abi.mount(selected_dir)
        self.slot = dict(path=self.selected, mounted=mounted,
            observed=graph._observe_swap(self.selected, 'raw', mounted))
        self.directory = self.useFixture(fixtures.TempDir()).path
        self.path = os.path.join(self.directory, 'media.iso')
        with open(self.path, 'wb') as stream:
            stream.truncate(1024 ** 2)
        self.abi.local_mount(self.directory)
        self.observe = self.useFixture(fixtures.MockPatchObject(local, 'observe',
            side_effect=local._observe)).mock
        self.views = dict(config=self.domain(), live=self.domain())
        guest = SimpleNamespace(uuid=uuids.peer_instance,
            get_xml_desc=lambda dump_inactive=False: self.views['config' if dump_inactive else 'live'])
        self.host = SimpleNamespace(list_guests=lambda only_running=False: [guest])
        self.guest = guest

    def domain(self, empty=False):
        root = etree.Element('domain')
        etree.SubElement(root, 'uuid').text = uuids.peer_instance
        disk = etree.SubElement(etree.SubElement(root, 'devices'), 'disk', type='file', device='cdrom')
        etree.SubElement(disk, 'driver', name='qemu', type='raw')
        if not empty:
            etree.SubElement(disk, 'source', file=self.path)
        etree.SubElement(disk, 'target', dev='sdc', bus='scsi')
        etree.SubElement(disk, 'readonly')
        return etree.tostring(root).decode()

    def read(self):
        return inventory.current_users(self.host, uuids.instance, '/dev/vdb', self.slot, False)

    def change(self, callback, scope=None):
        for view in (scope,) if scope else ('config', 'live'):
            root = etree.fromstring(self.views[view])
            callback(root.find('./devices/disk'))
            self.views[view] = etree.tostring(root).decode()

    def test_peer_local_iso_is_not_an_nfs_user(self):
        self.assertEqual({}, self.read())
        self.assertEqual(2, self.observe.call_count)

    def test_empty_peer_backing_cannot_hide_nfs_consumer(self):
        self.views = dict(config=self.domain(empty=True), live=self.domain(empty=True))
        def hidden(disk):
            backing = etree.SubElement(disk, 'backingStore', type='file')
            etree.SubElement(backing, 'format', type='raw')
            etree.SubElement(backing, 'source', file=self.selected)
        self.change(hidden)
        self.assertRaises(exception.DeviceMutationUnsupported, self.read)
        self.observe.assert_not_called()

    def test_empty_peer_and_empty_source_need_no_file_observation(self):
        self.views = dict(config=self.domain(empty=True), live=self.domain(empty=True))
        self.change(lambda disk: etree.SubElement(disk, 'source'), scope='live')
        cdrom.require_empty(self.guest, 'sdc')
        self.assertEqual({}, self.read())
        self.observe.assert_not_called()

    def test_missing_path_is_not_enough_to_classify_an_ordinary_disk_as_empty(self):
        self.views = dict(config=self.domain(empty=True), live=self.domain(empty=True))
        self.change(lambda disk: disk.set('device', 'disk'))
        self.assertRaises(exception.DeviceMutationUnsupported, cdrom.require_empty, self.guest, 'sdc')

    def test_startup_empty_proof_checks_live_source_too(self):
        self.views['config'] = self.domain(empty=True)
        self.assertRaises(exception.DeviceMutationConflict, cdrom.require_empty, self.guest, 'sdc')
        self.observe.assert_not_called()

    def test_startup_empty_proof_checks_original_guest_uuid(self):
        self.views = dict(config=self.domain(empty=True), live=self.domain(empty=True))
        self.views['live'] = self.views['live'].replace(uuids.peer_instance, uuids.foreign_instance)
        self.assertRaises(exception.DeviceMutationConflict, cdrom.require_empty, self.guest, 'sdc')

    def test_startup_empty_proof_does_not_ignore_hidden_mirror(self):
        self.views = dict(config=self.domain(empty=True), live=self.domain(empty=True))
        def hidden(disk):
            mirror = etree.SubElement(disk, 'mirror', type='file')
            etree.SubElement(mirror, 'source', file=self.selected)
        self.change(hidden)
        self.assertRaises(exception.DeviceMutationUnsupported, cdrom.require_empty, self.guest, 'sdc')
        self.observe.assert_not_called()

    def test_readonly_is_required_before_file_observation(self):
        self.change(lambda disk: disk.remove(disk.find('readonly')))
        self.assertRaises(exception.DeviceMutationUnsupported, self.read)
        self.observe.assert_not_called()

    def test_qcow2_optical_profile_is_not_inferred_from_root_disk_support(self):
        self.change(lambda disk: disk.find('driver').set('type', 'qcow2'))
        self.assertRaises(exception.DeviceMutationUnsupported, self.read)
        self.observe.assert_not_called()

    def test_block_optical_profile_is_not_silently_skipped(self):
        self.change(lambda disk: disk.set('type', 'block'))
        self.assertRaises(exception.DeviceMutationUnsupported, self.read)
        self.observe.assert_not_called()

    def test_selected_nfs_source_cannot_be_relabelled_as_cdrom(self):
        self.change(lambda disk: disk.find('source').set('file', self.selected))
        self.assertRaises(exception.DeviceMutationConflict, self.read)
        self.observe.assert_not_called()

    def test_local_hardlink_to_selected_nfs_file_is_refused(self):
        os.unlink(self.path)
        os.link(self.selected, self.path)
        self.assertRaises(exception.DeviceMutationConflict, self.read)

    def test_final_symlink_is_not_a_local_media_identity(self):
        os.unlink(self.path)
        os.symlink(self.selected, self.path)
        self.assertRaises(exception.DeviceMutationConflict, self.read)

    def test_replaced_peer_media_is_not_accepted_at_later_inventory(self):
        self.read()
        with open(self.path + '.new', 'wb') as stream:
            stream.truncate(1024 ** 2)
        os.replace(self.path + '.new', self.path)
        self.assertRaises(exception.DeviceMutationConflict, self.read)

    def test_peer_readonly_change_is_refused_at_later_inventory(self):
        self.read()
        self.change(lambda disk: disk.remove(disk.find('readonly')))
        self.assertRaises(exception.DeviceMutationUnsupported, self.read)

    def test_peer_live_media_ejection_cannot_disagree_with_persistent_view(self):
        self.read()
        self.views['live'] = self.domain(empty=True)
        self.assertRaises(exception.DeviceMutationConflict, self.read)

    def test_peer_tray_change_is_not_hidden_by_equal_file_identity(self):
        self.read()
        self.change(lambda disk: disk.find('target').set('tray', 'open'), scope='live')
        self.assertRaises(exception.DeviceMutationConflict, self.read)

    def test_other_nfs_export_is_not_assumed_local(self):
        self.abi.local_mount(self.directory, 'nfs')
        self.assertRaises(exception.DeviceMutationUnsupported, self.read)

    def mount_inventory(self):
        from nova.virt.libvirt import config
        from nova.virt.libvirt.volume import mount
        parsed = config.LibvirtConfigGuestDisk()
        parsed.parse_dom(etree.fromstring(self.views['live']).find('./devices/disk'))
        self.guest.get_all_disks = lambda: [parsed]
        return mount._HostMountState(self.host, 0)

    def test_mount_inventory_does_not_classify_missing_ordinary_path_as_cdrom(self):
        self.views = dict(config=self.domain(empty=True), live=self.domain(empty=True))
        self.change(lambda disk: disk.set('device', 'disk'))
        self.assertRaises(exception.DeviceMutationUnsupported, self.mount_inventory)
        self.observe.assert_not_called()

    def test_mount_inventory_rechecks_hidden_resources_in_original_xml(self):
        self.views = dict(config=self.domain(empty=True), live=self.domain(empty=True))
        def hidden(disk):
            backing = etree.SubElement(disk, 'backingStore', type='file')
            etree.SubElement(backing, 'format', type='raw')
            etree.SubElement(backing, 'source', file=self.selected)
        self.change(hidden)
        self.assertRaises(exception.DeviceMutationUnsupported, self.mount_inventory)
        self.observe.assert_not_called()
