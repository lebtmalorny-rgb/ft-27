# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Native regular-file graph versus independently supplied Guest XML."""
import copy
import os

import fixtures
from lxml import etree
from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception
from nova import test
from nova.privsep import ordinary_local_file as local
from nova.tests.unit.privsep import test_ordinary_luks as luks_fixture
from nova.tests.unit.privsep.test_ordinary_nfs_graph import NfsGraphFiles, NfsPinnedABI
from nova.virt.libvirt import ordinary_local_xml as xml


class OrdinaryLocalXMLTest(test.NoDBTestCase):
    def setUp(self):
        super().setUp()
        directory = os.path.realpath(self.useFixture(fixtures.TempDir()).path)
        self.useFixture(NfsPinnedABI()).local_mount(directory)
        os.mkdir(os.path.join(directory, 'instance'))
        os.mkdir(os.path.join(directory, '_base'))
        self.base = os.path.join(directory, '_base/base')
        with open(self.base, 'wb') as stream:
            stream.write(b'cache-data')
        self.path = os.path.join(directory, 'instance/disk')
        NfsGraphFiles(os.path.dirname(self.path)).image('disk', backing='../_base/base',
                                                       encrypted=False, backing_format='raw')
        self.proof = local._observe(self.path, 'qcow2')
        self.disk = etree.Element('disk', type='file', device='disk')
        etree.SubElement(self.disk, 'driver', type='qcow2')
        etree.SubElement(self.disk, 'source', file=self.path)

    def explicit(self, path=None, fmt='raw'):
        backing = etree.SubElement(self.disk, 'backingStore', type='file', index='2')
        etree.SubElement(backing, 'format', type=fmt)
        etree.SubElement(backing, 'source', file=path or self.base)
        return backing

    def test_omitted_and_explicit_chain_have_same_semantics(self):
        before = etree.tostring(self.disk)
        omitted = xml.source(self.disk, self.proof)
        self.assertEqual(before, etree.tostring(self.disk))
        self.explicit()
        explicit = etree.tostring(self.disk)
        self.assertEqual(omitted, xml.source(self.disk, self.proof))
        self.assertEqual(explicit, etree.tostring(self.disk))

    def test_exact_header_path_is_corroborated_without_mutating_xml(self):
        expected = xml.source(self.disk, self.proof)
        self.explicit(self.proof['nodes'][1]['source'])
        before = etree.tostring(self.disk)
        self.assertEqual(expected, xml.source(self.disk, self.proof))
        self.assertEqual(before, etree.tostring(self.disk))

    def test_explicit_empty_chain_cannot_hide_native_backing(self):
        etree.SubElement(self.disk, 'backingStore')
        self.assertRaises(exception.DeviceMutationConflict, xml.source, self.disk, self.proof)

    def test_wrong_backing_file_is_refused(self):
        self.explicit(self.base + '.other')
        self.assertRaises(exception.DeviceMutationConflict, xml.source, self.disk, self.proof)

    def test_wrong_backing_format_is_refused(self):
        self.explicit(fmt='qcow2')
        self.assertRaises(exception.DeviceMutationConflict, xml.source, self.disk, self.proof)

    def test_xml_only_backing_is_refused(self):
        child = etree.SubElement(self.explicit(), 'backingStore', type='file')
        etree.SubElement(child, 'format', type='raw')
        etree.SubElement(child, 'source', file=self.base)
        self.assertRaises(exception.DeviceMutationConflict, xml.source, self.disk, self.proof)

    def test_terminal_empty_backing_is_consistent(self):
        expected = xml.source(self.disk, self.proof)
        etree.SubElement(self.explicit(), 'backingStore')
        self.assertEqual(expected, xml.source(self.disk, self.proof))

    def test_extra_backing_resources_are_refused(self):
        self.explicit()
        for tag in ('auth', 'encryption', 'mirror', 'dataStore'):
            disk = copy.deepcopy(self.disk)
            etree.SubElement(disk.find('backingStore'), tag)
            self.assertRaises(exception.DeviceMutationConflict, xml.source, disk, self.proof)

    def test_backing_source_children_are_refused(self):
        etree.SubElement(self.explicit().find('source'), 'host', name='foreign')
        self.assertRaises(exception.DeviceMutationConflict, xml.source, self.disk, self.proof)

    def test_malformed_index_is_not_normalized_away(self):
        self.explicit().set('index', 'invalid')
        self.assertRaises(exception.DeviceMutationConflict, xml.source, self.disk, self.proof)

    def test_partial_xml_chain_is_completed_from_native_suffix(self):
        cache = os.path.dirname(self.base)
        NfsGraphFiles(cache).image('base', backing='last', encrypted=False, backing_format='raw')
        with open(os.path.join(cache, 'last'), 'wb') as stream:
            stream.write(b'last-base')
        NfsGraphFiles(os.path.dirname(self.path)).image('disk', backing='../_base/base',
                                                       encrypted=False, backing_format='qcow2')
        proof = local._observe(self.path, 'qcow2')
        expected = xml.source(self.disk, proof)
        self.explicit(fmt='qcow2')
        self.assertEqual(expected, xml.source(self.disk, proof))

    def test_lexically_normalized_symlink_parent_path_is_not_equivalent(self):
        cache, instance = os.path.dirname(self.base), os.path.dirname(self.path)
        os.mkdir(os.path.join(cache, 'sub'))
        os.symlink(os.path.join(cache, 'sub'), os.path.join(instance, 'link'))
        NfsGraphFiles(instance).image('disk', backing='link/../base', encrypted=False, backing_format='raw')
        proof = local._observe(self.path, 'qcow2')
        expected = xml.source(self.disk, proof)
        self.explicit(os.path.join(instance, 'base'))
        self.assertRaises(exception.DeviceMutationConflict, xml.source, self.disk, proof)
        self.disk.find('backingStore/source').set('file', self.base)
        self.assertEqual(expected, xml.source(self.disk, proof))

    def crypto(self, parent, identifier=None):
        node = etree.SubElement(parent, 'encryption', format='luks')
        etree.SubElement(node, 'secret', type='passphrase', uuid=identifier or uuids.local_secret)
        return node

    def encrypted_root(self):
        NfsGraphFiles(os.path.dirname(self.path)).image('disk', backing='../_base/base',
                                                       encrypted=True, backing_format='raw')
        self.crypto(self.disk.find('source'))
        return local._observe(self.path, 'qcow2', [0])

    def test_luks_source_reference_retained_without_mutating_xml(self):
        proof = self.encrypted_root()
        before = etree.tostring(self.disk)
        result = xml.source(self.disk, proof)
        self.assertEqual({0: uuids.local_secret}, result['encryption'])
        self.assertEqual(before, etree.tostring(self.disk))

    def test_disk_and_source_crypto_locations_have_same_meaning(self):
        proof = self.encrypted_root()
        expected = xml.source(self.disk, proof)
        node = self.disk.find('source/encryption')
        self.disk.find('source').remove(node)
        self.disk.append(node)
        self.assertEqual(expected, xml.source(self.disk, proof))

    def test_explicit_qemu_engine_matches_default(self):
        proof = self.encrypted_root()
        expected = xml.source(self.disk, proof)
        self.disk.find('source/encryption').set('engine', 'qemu')
        self.assertEqual(expected, xml.source(self.disk, proof))

    def test_different_secret_is_not_same_exclusion_evidence(self):
        proof = self.encrypted_root()
        expected = xml.source(self.disk, proof)
        self.disk.find('source/encryption/secret').set('uuid', uuids.changed_secret)
        self.assertNotEqual(expected, xml.source(self.disk, proof))

    def test_duplicate_encryption_locations_are_refused(self):
        proof = self.encrypted_root()
        self.crypto(self.disk)
        self.assertRaises(exception.DeviceMutationConflict, xml.source, self.disk, proof)

    def test_malformed_crypto_secret_is_refused(self):
        proof = self.encrypted_root()
        for field, value in (('uuid', 'invalid'), ('type', 'volume'), ('usage', 'foreign')):
            disk = copy.deepcopy(self.disk)
            disk.find('source/encryption/secret').set(field, value)
            self.assertRaises(exception.DeviceMutationConflict, xml.source, disk, proof)

    def test_missing_secret_is_refused(self):
        proof = self.encrypted_root()
        crypto = self.disk.find('source/encryption')
        crypto.remove(crypto.find('secret'))
        self.assertRaises(exception.DeviceMutationConflict, xml.source, self.disk, proof)

    def test_other_crypto_format_and_engine_are_refused(self):
        proof = self.encrypted_root()
        for field, value in (('format', 'luks2'), ('format', 'qcow'), ('engine', 'librbd')):
            disk = copy.deepcopy(self.disk)
            disk.find('source/encryption').set(field, value)
            self.assertRaises(exception.DeviceMutationUnsupported, xml.source, disk, proof)

    def test_creation_parameters_are_not_silently_ignored(self):
        proof = self.encrypted_root()
        etree.SubElement(self.disk.find('source/encryption'), 'cipher', name='aes', size='128')
        self.assertRaises(exception.DeviceMutationConflict, xml.source, self.disk, proof)

    def encrypted_backing(self):
        with open(self.base, 'wb') as stream:
            stream.write(luks_fixture.OrdinaryLuksTest.header(self))
            stream.truncate(8 * 1024 ** 2)
        self.crypto(self.explicit().find('source'), uuids.base_secret)
        return local._observe(self.path, 'qcow2', [1])

    def test_explicit_raw_luks_backing_is_bound_to_its_layer(self):
        proof = self.encrypted_backing()
        before = etree.tostring(self.disk)
        self.assertEqual({1: uuids.base_secret}, xml.source(self.disk, proof)['encryption'])
        self.assertEqual(before, etree.tostring(self.disk))

    def test_omitted_xml_cannot_invent_an_encrypted_backing_reference(self):
        proof = self.encrypted_backing()
        self.disk.remove(self.disk.find('backingStore'))
        self.assertRaises(exception.DeviceMutationConflict, xml.source, self.disk, proof)

    def test_encryption_cannot_be_moved_to_another_layer(self):
        proof = self.encrypted_backing()
        source = self.disk.find('backingStore/source')
        node = source.find('encryption')
        source.remove(node)
        self.disk.find('source').append(node)
        self.assertRaises(exception.DeviceMutationConflict, xml.source, self.disk, proof)

    def test_xml_external_data_is_refused_even_if_header_is_plain(self):
        data = etree.SubElement(self.disk.find('source'), 'dataStore', type='file')
        etree.SubElement(data, 'format', type='raw')
        etree.SubElement(data, 'source', file=self.base)
        self.assertRaises(exception.DeviceMutationUnsupported, xml.source, self.disk, self.proof)
