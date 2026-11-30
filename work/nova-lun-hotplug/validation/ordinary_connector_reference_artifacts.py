"""Offline reference-byte check; no ELF/loader/RPM execution or target access.

Run through validation/run-unit.py with companion PYTHONPATH. ROCKY98_REFERENCE
may locate a separately downloaded/extracted reference tree with the documented
reference-manifest.json and dependencies/dependency-manifest.json. Files are NOT
bundled into production code. This validates the pinned static inventory, not
runtime image equality, initializer review or an executable grant.
"""
import json
import os
from pathlib import Path
import unittest

from os_brick.privileged import ordinary_connector as origin
from os_brick.privileged import ordinary_connector_cache as cache
from os_brick.privileged import ordinary_connector_reference as reference


class ReferenceArtifacts(unittest.TestCase):
    def test_ten_extracted_references_and_equal_length_tampering(self):
        base = Path(os.environ.get('ROCKY98_REFERENCE', '/private/tmp/lun-rocky98-reference'))
        primary = json.loads((base / 'reference-manifest.json').read_text())
        dependencies = json.loads((base / 'dependencies/dependency-manifest.json').read_text())
        entries = []
        for role, member in (
                ('nvme', 'binary/usr/sbin/nvme'),
                ('libnvme.so.1', 'binary/usr/lib64/libnvme.so.1.16.1'),
                ('libnvme-mi.so.1', 'binary/usr/lib64/libnvme-mi.so.1.16.1')):
            item = primary['artifacts'][member]
            entries.append((role, base / member, item['bytes'], item['sha256'],
                            tuple(item['needed']), item['rpath']))
        for package in dependencies['packages']:
            for item in package['elf']:
                self.assertEqual(1, len(item['soname']))
                # Use only the known artifact member's basename in this local
                # reference tree, not a manifest-supplied arbitrary local path.
                path = base / 'dependencies/elf' / Path(item['member']).name
                entries.append((item['soname'][0], path, item['size'],
                                item['sha256'], tuple(item['needed']), item['rpath']))
        roles = [entry[0] for entry in entries]
        self.assertEqual(10, len(roles))
        self.assertEqual(10, len(set(roles)))
        self.assertEqual(set(reference._REFERENCES), set(roles))
        self.assertEqual(set(cache._REQUIRED), {role.encode() for role in roles if role != 'nvme'})
        positives = altered = truncated = foreign = 0
        for role, path, size, digest, needed, rpath in entries:
            with self.subTest(role=role):
                self.assertEqual((), tuple(rpath))
                self.assertEqual(reference._REFERENCES[role], (size, digest, needed))
                self.assertTrue(set(needed) <= set(roles))
                data = path.read_bytes()
                self.assertEqual(b'\x7fELF', data[:4])
                self.assertIsNone(reference.verify(role, data))
                positives += 1
                changed = data[:-1] + bytes((data[-1] ^ 1,))
                self.assertEqual(len(data), len(changed))
                self.assertRaises(origin.ObservationIncomplete, reference.verify, role, changed)
                altered += 1
                self.assertRaises(origin.ObservationIncomplete, reference.verify, role, data[:-1])
                truncated += 1
                other = 'libc.so.6' if role != 'libc.so.6' else 'nvme'
                self.assertRaises(origin.ObservationIncomplete, reference.verify, other, data)
                foreign += 1
        self.assertEqual((10, 10, 10, 10), (positives, altered, truncated, foreign))
        print('REFERENCE ONLY: 10 actual byte matches; 10 equal-length changes, '
              '10 truncations and 10 foreign-role files refused; no execution.')
