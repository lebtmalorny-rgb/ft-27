# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Private PVS source relation; no libvirt, Ceph or secret operations."""
import copy
import importlib

from lxml import etree
from oslo_utils.fixture import uuidsentinel as uuids

from nova import exception, test
from nova.compute import pvs_resize


class RbdResizeRelationTest(test.NoDBTestCase):
    def connection(self):
        return dict(driver_volume_type='rbd', data=dict(name='pool/volume',
            hosts=['192.0.2.80'], ports=['6789'], auth_enabled=True,
            auth_username='cinder-user', secret_type='ceph', secret_uuid=uuids.cinder_secret))

    def disk(self, auth, source_auth=True):
        root = etree.fromstring(('<domain><uuid>' + uuids.instance + '</uuid><devices><disk type="network" device="disk"><driver type="raw"/>'
            '<source protocol="rbd" name="pool/volume" index="7"><host name="192.0.2.80" port="6789"/></source>'
            '<serial>historical-serial</serial><target dev="vdb" bus="virtio"/><address type="pci" domain="0x0000" bus="0x00" slot="0x05" function="0x0"/></disk></devices></domain>').encode())
        disk = root.find('./devices/disk')
        if auth is not None:
            parent = disk.find('source') if source_auth else disk
            node = etree.SubElement(parent, 'auth', username=auth[0])
            etree.SubElement(node, 'secret', type=auth[1], uuid=auth[2])
        return root, disk

    def test_original_auth_producer_precedence_and_both_locations(self):
        relation = importlib.import_module('nova.virt.libvirt.ordinary_rbd_resize')
        self.flags(rbd_user='local-user', rbd_secret_uuid=uuids.local_secret, group='libvirt')
        ci = self.connection()
        for enabled, secret, expected in (
                (True, uuids.cinder_secret, ('cinder-user', 'ceph', uuids.cinder_secret)),
                (True, None, ('local-user', 'ceph', uuids.local_secret)),
                (False, uuids.cinder_secret, ('local-user', 'ceph', uuids.local_secret))):
            ci['data'].update(auth_enabled=enabled, secret_uuid=secret)
            value = relation.expected(ci, pvs_resize.source(ci))
            for nested in (False, True):
                root, disk = self.disk(expected, nested)
                before = etree.tostring(root)
                relation.check(root, disk, value)
                self.assertEqual(before, etree.tostring(root))
        self.flags(rbd_secret_uuid=None, group='libvirt')
        value = relation.expected(ci, pvs_resize.source(ci))
        root, disk = self.disk(None)
        relation.check(root, disk, value)

    def test_wrong_auth_deep_secret_hosts_name_and_indices_refuse(self):
        relation = importlib.import_module('nova.virt.libvirt.ordinary_rbd_resize')
        ci = self.connection()
        value = relation.expected(ci, pvs_resize.source(ci))
        for change in ('username', 'uuid', 'nested', 'duplicate_auth', 'host', 'name', 'index', 'duplicate_index'):
            root, disk = self.disk(('cinder-user', 'ceph', uuids.cinder_secret))
            source = disk.find('source'); auth = source.find('auth')
            if change == 'username': auth.set('username', 'foreign-user')
            elif change == 'uuid': auth.find('secret').set('uuid', uuids.foreign_secret)
            elif change == 'nested': etree.SubElement(auth.find('secret'), 'foreign')
            elif change == 'duplicate_auth': disk.append(copy.deepcopy(auth))
            elif change == 'host': source.find('host').set('name', '192.0.2.99')
            elif change == 'name': source.set('name', 'pool/foreign')
            elif change == 'index': source.set('index', '4294967296')
            else: root.find('devices').append(copy.deepcopy(disk))
            self.assertRaises(exception.DeviceMutationConflict, relation.check, root, disk, value)

    def test_specialized_capture_keeps_actual_scope_hashes_generic_stays_strict(self):
        from nova.compute import device_mutation_contract as common
        from nova.virt.libvirt import device_mutation as descriptors
        ci = self.connection()
        root, disk = self.disk(('cinder-user', 'ceph', uuids.cinder_secret))
        live = etree.tostring(root, encoding='unicode')
        disk.find('source').attrib.pop('index')
        config = etree.tostring(root, encoding='unicode')
        observations = dict(config=config, live=live)
        binding = dict(bdm_uuid=uuids.bdm, volume_id=uuids.volume, attachment_id=uuids.attachment,
            device_name='/dev/vdb', device_type='disk', disk_bus='virtio', connection_info_hash=common.digest(ci))
        source = pvs_resize.source(ci)
        self.assertRaises(exception.DeviceMutationConflict, descriptors.capture_disk_detach,
            uuids.instance, observations, binding, source, running=True, topology=None, connection_info=ci)
        result = descriptors.capture_rbd_resize(uuids.instance, observations, binding, source,
            running=True, topology=None, connection_info=ci)
        descriptors.check_before(result, observations)
        changed = dict(observations, live=live.replace('index="7"', 'index="8"'))
        self.assertRaises(exception.DeviceMutationConflict, descriptors.check_before, result, changed)
        changed = dict(observations, live=live.replace(uuids.cinder_secret, uuids.foreign_secret))
        self.assertRaises(exception.DeviceMutationConflict, descriptors.check_before, result, changed)


class FileBlockResizeRelationTest(test.NoDBTestCase):
    def test_actual_baseline_and_exact_source_survive_private_index_relation(self):
        from nova.compute import device_mutation_contract as common
        from nova.virt.libvirt import device_mutation as descriptors
        for protocol, kind, attribute, path in (('nfs', 'file', 'file', '/mnt/nfs/volume'),
                ('iscsi', 'block', 'dev', '/dev/dm-1'), ('fibre_channel', 'block', 'dev', '/dev/sda')):
            ci = dict(driver_volume_type=protocol, data=dict(device_path=path))
            source = pvs_resize.source(ci)
            live = ('<domain><uuid>' + uuids.instance + '</uuid><devices><disk type="' + kind + '" device="disk"><driver type="raw"/>'
                '<source ' + attribute + '="' + path + '" index="7"/><serial>old-serial</serial><target dev="vdb" bus="virtio"/>'
                '<address type="pci" domain="0x0000" bus="0x00" slot="0x05" function="0x0"/></disk></devices></domain>')
            observed = dict(config=live.replace(' index="7"', ''), live=live)
            binding = dict(bdm_uuid=uuids.bdm, volume_id=uuids.volume, attachment_id=uuids.attachment,
                device_name='/dev/vdb', device_type='disk', disk_bus='virtio', connection_info_hash=common.digest(ci))
            args = dict(running=True, topology=None, connection_info=ci)
            self.assertRaises(exception.DeviceMutationConflict, descriptors.capture_disk_detach,
                uuids.instance, observed, binding, source, **args)
            baseline = descriptors.capture_file_block_resize(uuids.instance, observed, binding, source, **args)
            descriptors.check_before(baseline, observed)
            for change in ('path', 'index', 'attribute', 'child', 'duplicate_source', 'duplicate_index'):
                root = etree.fromstring(live.encode()); disk = root.find('./devices/disk'); node = disk.find('source')
                if change == 'path': node.set(attribute, '/foreign')
                elif change == 'index': node.set('index', '4294967296')
                elif change == 'attribute': node.set('foreign', '1')
                elif change == 'child': etree.SubElement(node, 'foreign')
                elif change == 'duplicate_source': disk.append(copy.deepcopy(node))
                else:
                    duplicate = copy.deepcopy(disk); duplicate.find('target').set('dev', 'vdc'); duplicate.find('address').set('slot', '0x06')
                    root.find('devices').append(duplicate)
                changed = dict(observed, live=etree.tostring(root, encoding='unicode'))
                self.assertRaises(exception.DeviceMutationConflict, descriptors.capture_file_block_resize,
                    uuids.instance, changed, binding, source, **args)
            changed = dict(observed, live=live.replace('index="7"', 'index="8"'))
            self.assertRaises(exception.DeviceMutationConflict, descriptors.check_before, baseline, changed)
