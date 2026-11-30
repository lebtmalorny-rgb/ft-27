# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Owned serial probes with synthetic sockets only."""
import errno
from types import SimpleNamespace

from oslo_utils.fixture import uuidsentinel as uuids

from nova.virt.libvirt import lifecycle_serial
from nova.compute import lun_startup
from nova.console import serial
from nova import test
from nova import exception


class OwnedSerialTest(test.NoDBTestCase):
    def prepare(self, binds=(), close_error=None):
        self.helper = lifecycle_serial
        self.flags(port_range='10000:10002', proxyclient_address='127.0.0.1',
                   group='serial_console')
        self.stub_out('nova.console.serial.ALLOCATED_PORTS', set())
        self.stub_out('nova.virt.libvirt.lifecycle_serial._PENDING', {})
        self.stub_out('nova.console.serial.OWNED_PORTS', {})
        self.stub_out('nova.virt.libvirt.lifecycle_serial._INHERITED', [])
        self.calls, self.sockets = [], []
        outcomes = iter(binds)
        testcase = self

        class Socket:
            def bind(self, address):
                testcase.calls.append(('bind', address))
                error = next(outcomes, None)
                if error is not None:
                    raise error

            def close(self):
                testcase.calls.append(('close',))
                if close_error is not None:
                    raise close_error

        def create():
            self.calls.append(('create',))
            value = Socket()
            self.sockets.append(value)
            return value
        self.stub_out('nova.virt.libvirt.lifecycle_serial.socket_factory', create)
        session = SimpleNamespace(record=dict(instance_uuid=uuids.instance))
        self.scope = lun_startup.Invocation(session,
            dict(id=uuids.grant, phase='guest_serial:0'), {})
        self.entry = dict(slot='0', host='127.0.0.1', range=[10000, 10002],
                          incarnation=lifecycle_serial.incarnation())

    def allocate(self):
        return self.scope.run(lambda: self.helper.acquire(self.scope, self.entry))

    def test_success_closes_before_reserving(self):
        self.prepare()
        self.assertEqual(10000, self.allocate())
        self.assertEqual([('create',), ('bind', ('127.0.0.1', 10000)),
                          ('close',)], self.calls)
        self.assertEqual({('127.0.0.1', 10000)}, serial.ALLOCATED_PORTS)
        self.assertEqual({}, self.helper._PENDING)

    def test_only_eaddrinuse_allows_next_candidate(self):
        self.prepare([OSError(errno.EADDRINUSE, 'synthetic busy')])
        self.assertEqual(10001, self.allocate())
        self.assertEqual(2, len(self.sockets))
        self.assertEqual(2, self.calls.count(('close',)))
        self.assertFalse(self.scope.uncertain)

    def test_unexpected_bind_error_retains_socket_without_cleanup_or_retry(self):
        self.prepare([OSError(errno.EACCES, 'synthetic denied')])
        self.assertRaises(OSError, self.allocate)
        self.assertTrue(self.scope.uncertain)
        self.assertEqual(1, len(self.sockets))
        self.assertNotIn(('close',), self.calls)
        self.assertEqual([self.sockets[0]], list(self.helper._PENDING.values()))
        self.assertEqual(set(), serial.ALLOCATED_PORTS)

    def test_unknown_close_retains_owner_without_reservation_or_retry(self):
        self.prepare(close_error=RuntimeError('synthetic lost close'))
        self.assertRaises(RuntimeError, self.allocate)
        self.assertTrue(self.scope.uncertain)
        self.assertEqual(1, len(self.sockets))
        self.assertEqual(1, self.calls.count(('close',)))
        self.assertEqual([self.sockets[0]], list(self.helper._PENDING.values()))
        self.assertEqual(set(), serial.ALLOCATED_PORTS)

    def fresh_scope(self, instance_uuid=uuids.instance):
        self.scope = lun_startup.Invocation(SimpleNamespace(record=dict(
            instance_uuid=instance_uuid)),
            dict(id=uuids.release_grant, phase='stop_serial:0'), {})

    def test_settled_owned_release_allows_reuse(self):
        self.prepare()
        port = self.allocate()
        endpoint = dict(host=self.entry['host'], port=port)
        self.fresh_scope()
        self.scope.run(lambda: self.helper.release(self.scope, endpoint))
        self.assertEqual(set(), serial.ALLOCATED_PORTS)
        self.assertEqual({}, serial.OWNED_PORTS)
        self.fresh_scope()
        self.assertEqual(port, self.allocate())

    def test_unscoped_release_cannot_drop_owned_reservation(self):
        self.prepare()
        port = self.allocate()
        self.assertRaises(exception.DeviceMutationConflict,
                          serial.release_port, self.entry['host'], port)
        self.assertIn((self.entry['host'], port), serial.ALLOCATED_PORTS)

    def test_foreign_instance_cannot_release_owned_reservation(self):
        self.prepare()
        port = self.allocate()
        self.fresh_scope(uuids.other_instance)
        self.assertRaises(exception.DeviceMutationConflict, self.scope.run,
            lambda: self.helper.release(self.scope,
                dict(host=self.entry['host'], port=port)))
        self.assertIn((self.entry['host'], port), serial.ALLOCATED_PORTS)

    def test_new_process_segregates_inherited_reservations_and_sockets(self):
        self.prepare()
        self.allocate()
        inherited = object()
        self.helper._PENDING['parent'] = inherited
        old = self.entry['incarnation']
        self.stub_out('nova.virt.libvirt.lifecycle_serial._PID', -1)
        self.assertNotEqual(old, self.helper.incarnation())
        self.assertEqual({}, serial.OWNED_PORTS)
        self.assertEqual({}, self.helper._PENDING)
        self.assertEqual(set(), serial.ALLOCATED_PORTS)
        self.assertIn(inherited, self.helper._INHERITED[-1].values())
        self.assertRaises(exception.DeviceMutationConflict, self.allocate)

    def test_unscoped_legacy_release_is_unchanged(self):
        self.prepare()
        address = (self.entry['host'], 10001)
        serial.ALLOCATED_PORTS.add(address)
        serial.release_port(*address)
        self.assertEqual(set(), serial.ALLOCATED_PORTS)
