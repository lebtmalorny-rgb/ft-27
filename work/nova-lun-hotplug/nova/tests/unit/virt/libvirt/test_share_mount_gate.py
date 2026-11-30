# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Deterministic external-gate/use-count ordering; no scheduling proof."""
import contextlib
from types import SimpleNamespace
from unittest import mock
from nova import test
from nova.compute import lun_startup
from nova.virt.libvirt.volume import mount


class ShareMountGateTest(test.NoDBTestCase):
    def test_legacy_gate_precedes_use_count_and_covers_both_consumers(self):
        manager = mount._HostMountStateManager()
        state = mock.Mock(generation=0)
        manager.state = state
        entered = []
        @contextlib.contextmanager
        def gate(host):
            self.assertEqual('compute1', host)
            # A restore that wins here can drain: this caller owns no use_count.
            self.assertEqual(0, manager.use_count)
            entered.append('gate')
            yield
            self.assertEqual(0, manager.use_count)
            entered.append('exit')
        def effect(*args, **kwargs):
            self.assertTrue(entered, 'native consumer entered without host gate')
            self.assertEqual('gate', entered[-1])
            self.assertEqual(1, manager.use_count)
        state.mount.side_effect = effect
        state.umount.side_effect = effect
        instance = SimpleNamespace(host='compute1')
        with mock.patch.object(mount, '__manager__', manager), \
                mock.patch.object(manager, 'refresh_reservations') as refresh, \
                mock.patch.object(lun_startup, 'mount_gate', gate):
            mount.mount('nfs', 'server:/export', 'volume', '/nova/share', instance)
            mount.umount('volume', '/nova/share', instance)
        self.assertEqual(['gate', 'exit', 'gate', 'exit'], entered)
        self.assertEqual(2, refresh.call_count)

    def test_scoped_consumer_does_not_nest_owning_session_gate(self):
        manager = mount._HostMountStateManager()
        manager.state = mock.Mock(generation=0)
        scope = object()
        instance = SimpleNamespace(host='compute1')
        with mock.patch.object(mount, '__manager__', manager), \
                mock.patch.object(lun_startup, 'mount_gate', side_effect=AssertionError('nested gate')):
            mount.mount('nfs', 'server:/export', 'volume', '/nova/share', instance,
                        mutation_scope=scope)
            mount.umount('volume', '/nova/share', instance, mutation_scope=scope)
        self.assertEqual(0, manager.use_count)

    def test_start_share_publication_holds_external_gate_through_reply(self):
        from nova import objects
        from nova.compute import lun_local_power
        session = object.__new__(lun_local_power.LocalPowerSession)
        session.context, session.owner = object(), {}
        session.record = dict(id='operation', revision=4, admitted_host='compute1')
        active = []
        @contextlib.contextmanager
        def gate(host):
            self.assertEqual('compute1', host)
            active.append(True)
            yield
            active.pop()
        def published(*args):
            self.assertEqual([True], active, 'publication escaped shared mount gate')
            return dict(session.record, revision=5)
        with mock.patch.object(lun_startup, 'mount_gate', gate), \
                mock.patch.object(objects.InstanceDeviceMutation, 'local_power_prepare_start', side_effect=published):
            result = session.action('prepare_start', dict(shares=[{}]))
        self.assertEqual(5, result['revision'])
        self.assertEqual([], active)
