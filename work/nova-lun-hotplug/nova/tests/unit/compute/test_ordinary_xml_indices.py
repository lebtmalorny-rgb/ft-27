# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Source-bound libvirt blockdev indices, independent of resource identity."""
from lxml import etree

from nova import exception
from nova import test
from nova.compute import ordinary_xml as xml


class StorageIndicesTest(test.NoDBTestCase):
    source = """<domain><devices><disk type="file"><source file="/export/a"/>
      <target dev="vda"/><backingStore type="file"><format type="raw"/>
      <source file="/export/b"/><backingStore/></backingStore></disk>
      <disk type="file"><source file="/export/c"/><target dev="vdb"/></disk>
      <controller type="scsi" index="0"/></devices></domain>"""

    def indexed(self):
        root = xml.parse(self.source)
        root.find('./devices/disk/source').set('index', '41')
        root.find('./devices/disk/backingStore').set('index', '89')
        root.findall('./devices/disk')[1].find('source').set('index', '103')
        return root

    def serialize(self, root):
        return etree.tostring(root, encoding='unicode')

    def test_finite_indices_normalize_only_qualified_storage_slots(self):
        indexed = self.serialize(self.indexed())
        self.assertTrue(xml.matches(self.source, indexed, None))
        self.assertNotEqual(xml.semantic_digest(self.source), xml.semantic_digest(indexed))
        self.assertEqual([dict(disk='vda', level=0, index=41),
            dict(disk='vda', level=1, index=89), dict(disk='vdb', level=0, index=103)],
            xml.storage_indices(indexed))
        for change in (lambda root: root.find('./devices/controller').set('index', '1'),
                       lambda root: root.find('./devices/disk/backingStore/source').set('file', '/foreign')):
            root = self.indexed()
            change(root)
            self.assertFalse(xml.matches(self.source, self.serialize(root), None))

    def test_bad_duplicate_or_misplaced_index_is_refused(self):
        changes = [lambda root, value=value: root.find('./devices/disk/source').set('index', value)
                   for value in ('0', '-1', '4294967296', '1x')]
        changes += [lambda root: root.find('./devices/disk/backingStore').set('index', '41'),
                    lambda root: root.find('./devices/disk/backingStore/source').set('index', '150'),
                    lambda root: root.find('./devices/disk/backingStore/backingStore').set('index', '150')]
        for change in changes:
            root = self.indexed()
            change(root)
            self.assertRaises(exception.DeviceMutationConflict, xml.storage_indices, self.serialize(root))

    def test_shutdown_may_remove_but_not_replace_storage_id(self):
        before = dict(live_xml=self.serialize(self.indexed()), config_xml=self.serialize(self.indexed()))
        after = dict(live_xml=self.source, config_xml=self.source)
        xml.stopped_storage(before, after)
        xml.stopped_storage(before, before)
        changed = self.indexed()
        changed.find('./devices/disk/source').set('index', '42')
        after['config_xml'] = self.serialize(changed)
        self.assertRaises(exception.DeviceMutationConflict, xml.stopped_storage, before, after)
