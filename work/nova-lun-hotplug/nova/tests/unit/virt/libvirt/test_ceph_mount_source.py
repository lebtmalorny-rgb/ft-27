# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Public numeric Ceph source realization, no network or mount calls."""
import copy

from nova import exception
from nova import test


class CephMountSourceTest(test.NoDBTestCase):
    def test_hostname_multi_address_ipv6_and_service_ports(self):
        from nova.compute import ceph_mount_source as source
        tokens, path = source.parse('mon-a:ceph;[2001:db8::1]:3300 mon-b:/vol//share/')
        self.assertEqual('/vol//share/', path)
        self.assertEqual([
            dict(host='mon-a', service='ceph', bracketed=False),
            dict(host='2001:db8::1', service='3300', bracketed=True),
            dict(host='mon-b', service=None, bracketed=False)], tokens)
        replies = [
            [dict(family='ipv4', address='192.0.2.4', port=6789),
             dict(family='ipv6', address='2001:db8::2', port=6789)],
            [dict(family='ipv6', address='2001:db8::1', port=3300)],
            [dict(family='ipv4', address='192.0.2.5', port=0)]]
        value = source.realization('mon-a:ceph;[2001:db8::1]:3300 mon-b:/vol//share/', replies)
        self.assertEqual('192.0.2.4:6789,[2001:db8::2]:6789,[2001:db8::1]:3300,192.0.2.5:/vol//share/', value['source'])
        source.validate(value)
        changed = copy.deepcopy(value)
        changed['source'] = changed['source'].replace('192.0.2.4', '192.0.2.6')
        self.assertRaises(exception.DeviceMutationConflict, source.validate, changed)

    def test_omitted_and_explicit_zero_port_remain_distinct(self):
        from nova.compute import ceph_mount_source as source
        value = source.realization('192.0.2.1/192.0.2.2:0:/', [
            [dict(family='ipv4', address='192.0.2.1', port=0)],
            [dict(family='ipv4', address='192.0.2.2', port=0)]])
        self.assertEqual('192.0.2.1,192.0.2.2:0:/', value['source'])
        source.validate(value)

    def test_no_truncation_unknown_family_or_kernel_dns_authority(self):
        from nova.compute import ceph_mount_source as source
        answer = dict(family='ipv4', address='192.0.2.4', port=0)
        for replies in ([], [[]], [[answer] * 32],
                [[dict(answer, address='another-host')]],
                [[dict(answer, family='unix')]],
                [[dict(answer, port=65536)]]):
            with self.subTest(replies=replies):
                self.assertRaises(exception.DeviceMutationConflict,
                    source.realization, 'mon:/share', replies)

    def test_numeric_original_cannot_be_resolved_to_another_address(self):
        from nova.compute import ceph_mount_source as source
        self.assertRaises(exception.DeviceMutationConflict, source.realization,
            '192.0.2.1:/share', [[dict(family='ipv4', address='192.0.2.2', port=0)]])
