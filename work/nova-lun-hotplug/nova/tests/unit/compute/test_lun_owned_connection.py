# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Actual LUN journal through installed connectors; only syscall peers fake."""
import builtins
import copy
from unittest import mock

import fixtures
from eventlet import patcher
from os_brick.initiator import linuxscsi
from os_brick.initiator.connectors import fibre_channel
from os_brick.initiator.connectors import iscsi
from oslo_serialization import jsonutils

from nova import exception
from nova import test
from nova.compute import lun_hotplug as execution
from nova.privsep import libvirt as privileged
from nova.tests.unit.compute import test_lun_hotplug as core
from nova.virt.libvirt import lun_hotplug as native
from nova.virt.libvirt import scsi_transport
from nova.virt.libvirt import storage_adapters


def _select_copied_cell(testcase, manager, cell_uuid=None):
    """Bind the copied SQLite fixture through the real API cell mappings."""
    from nova import context, objects
    from nova.db.main import api as db
    host = objects.HostMapping.get_by_host(testcase.context, 'compute1')
    cell = host.cell_mapping
    cell = objects.CellMapping.get_by_uuid(testcase.context, cell.uuid)
    context.CELL_CACHE.pop(cell.uuid, None)
    connection = str(manager.writer.get_engine().url)
    if cell_uuid is not None and cell_uuid != cell.uuid:
        cell = objects.CellMapping(testcase.context, uuid=cell_uuid,
            name='copied-test-cell', database_connection=connection,
            transport_url=cell.transport_url)
        cell.create()
        host.cell_mapping = cell
        host.save()
        instance = objects.InstanceMapping.get_by_instance_uuid(
            testcase.context, testcase.instance.uuid)
        instance.cell_mapping = cell
        instance.save()
    else:
        cell.database_connection = connection
        cell.save()
    db.create_context_manager.__self__._ctxt_mgrs[
        cell.database_connection] = manager
    context.CELL_CACHE.pop(cell.uuid, None)
    context.set_target_cell(testcase.context, cell)


class LunOwnedConnectionTest(core.LunExecutorFixture, test.TestCase):
    _owned_factory_peer = False
    admit = core.LunExecutorTest.admit
    executor = core.LunExecutorTest.executor
    execute = core.LunExecutorTest.execute
    operation = core.LunExecutorTest.operation
    bdm = core.LunExecutorTest.bdm

    def test_lun_attach_does_not_import_ordinary_transport_engines(self):
        self._lun_without_ordinary_engines('fibre_channel')

    def test_iscsi_lun_does_not_import_ordinary_transport_engines(self):
        self._lun_without_ordinary_engines('iscsi')

    def _lun_without_ordinary_engines(self, protocol):
        original = builtins.__import__

        def guarded(name, globals=None, locals=None, fromlist=(), level=0):
            denied = {'storage_adapters', 'ordinary_scoped_attach',
                      'ordinary_nfs_attach', 'ordinary_nvme_swap'}
            if (name.startswith('nova.virt.libvirt') and
                    (name.rsplit('.', 1)[-1] in denied or
                     denied.intersection(fromlist or ()))):
                raise AssertionError('LUN reached an ordinary engine')
            return original(name, globals, locals, fromlist, level)

        with mock.patch.object(builtins, '__import__', guarded):
            self.detach_case(protocol)
        self.assertFalse(self.connected)
        self.assertEqual({}, core.repository.get_topology(
            self.context, core.UUID)['allocations'])

    def test_lun_native_transport_does_not_qualify_luks(self):
        from os_brick.encryptors import luks
        self.prepare_connector()
        with mock.patch.object(luks.LuksEncryptor, 'attach_volume',
                               lambda self: None):
            self.assertRaises(exception.DeviceMutationUnsupported,
                              storage_adapters.qualify_selected)
            result = self.execute(self.admit())
        self.assertEqual('succeeded', result['status'])
        self.assertTrue(self.connected)

    def prepare_connector(self, protocol='fibre_channel', lost=False,
                          multipath=False):
        self.flags(lock_path=self.useFixture(fixtures.TempDir()).path,
                   group='os_brick')
        self.flags(volume_use_multipath=multipath, num_volume_scan_tries=0,
                   group='libvirt')
        self.native_scopes = []
        self.commands = []
        self.removed = False
        self.loss_on_remove = False
        self.thread_ids = []
        self.native_thread = patcher.original('threading')
        self.patch(iscsi.executor, 'Thread', self.native_thread.Thread)
        self.driver._get_volume_driver.side_effect = AssertionError(
            'core LUN reached cached legacy driver')
        if protocol == 'iscsi':
            self.volume_api.connection = dict(
                driver_volume_type='iscsi',
                target_portal='192.0.2.10:3260',
                target_iqn='iqn.2026-01.test:volume',
                target_lun=7,
            )
            if multipath:
                self.volume_api.connection.update(
                    target_portals=['192.0.2.10:3260', '192.0.2.11:3260'],
                    target_iqns=['iqn.2026-01.test:volume'] * 2,
                    target_luns=[7, 7])
        expected = native.connection_identity(dict(
            driver_volume_type=protocol, data=self.volume_api.connection))

        def inspect(path, identity, saved_wwid=None):
            self.assertEqual(expected, identity)
            return dict(protocol=protocol, wwid=core.native_test.WWID,
                        paths=identity['paths'], multipath=multipath)
        self.stub_out('nova.virt.libvirt.lun_hotplug.identity.inspect_device',
                      inspect)
        self.stub_out('nova.virt.libvirt.lun_hotplug.identity.inspect_backing',
                      lambda path, kind: {'wwids': [core.native_test.WWID]}
                      if kind == 'block' else {'wwids': ['3' + '1' * 32]})

        def execute(*args, **kwargs):
            self.assertEqual(1, kwargs['attempts'])
            self.assertTrue(kwargs['raise_timeout'])
            if args[0] == 'multipathd':
                return 'running', ''
            self.commands.append(args)
            self.thread_ids.append(self.native_thread.get_ident())
            if args[0] == 'tee':
                self.removed = True
                if self.loss_on_remove:
                    raise TimeoutError('removal reply lost')
                self.connected = False
            if lost:
                raise TimeoutError('native reply lost')
            return '', ''
        self.patch(storage_adapters.rootwrap, 'execute', execute)
        original = scsi_transport.volume_driver

        def factory(host, scope, ci):
            self.native_scopes.append(scope)
            result = original(host, scope, ci)
            connector = result.connector
            scsi = connector._linuxscsi._helper
            scsi.find_sysfs_multipath_dm = lambda *a: (
                'dm-1' if multipath else None)
            scsi.wait_for_mpath_device = lambda *a: None
            scsi.find_multipath_device_path = lambda *a: '/dev/dm-1'
            scsi.find_multipath_device = lambda *a: dict(
                device='/dev/dm-1', id=core.native_test.WWID)
            scsi.requires_flush = lambda *a: True
            scsi.get_dm_name = lambda *a: core.native_test.WWID
            if protocol == 'iscsi':
                def login(props):
                    connector._execute('iscsiadm', '--login')
                    self.connected = True
                    return '1', True
                connector._connect_to_iscsi_portal = login
                scsi.get_hctl = lambda *a: ('1', '0', '0', '7')
                scsi.scan_iscsi = lambda *a: None
                scsi.device_name_by_hctl = lambda *a: 'sdb'
                scsi.get_sysfs_wwn = lambda *a: core.native_test.WWID
            else:
                connector._linuxfc._helper.get_fc_hbas_info = lambda: [
                    dict(
                        device_path=('/sys/devices/pci0000:00/'
                                     '0000:00:01.0/host1/fc_host/host1'),
                        host_device='host1',
                        port_name='1234',
                        node_name='5678',
                    )
                ]

                def valid(path):
                    connector._execute('read-device', path)
                    self.connected = True
                    return True
                connector.check_valid_device = valid
                scsi.get_scsi_wwn = lambda *a: core.native_test.WWID
            return result
        self.factory = mock.Mock(side_effect=factory)
        self.patch(scsi_transport, 'volume_driver', self.factory)
        self.patch(iscsi.ISCSIConnector, '_get_iscsi_nodes',
                   lambda *a: [('192.0.2.10:3260', 'iqn.2026-01.test:volume')])
        self.patch(iscsi.ISCSIConnector, '_get_iscsi_sessions_full',
                   lambda *a: [('tcp:', '1', '192.0.2.10:3260', '',
                                'iqn.2026-01.test:volume')])
        self.patch(iscsi.glob, 'glob', lambda pattern: [
            '/sys/class/scsi_host/host1/device/session1/target1:0:0/'
            '1:0:0:7/block/sdb'] if '/session1/' in pattern else [])
        original_realpath = linuxscsi.os.path.realpath
        self.patch(linuxscsi.os.path, 'realpath', lambda path, **kw:
            '/dev/sdb' if isinstance(path, str) and
            path.startswith('/dev/disk/by-path/') else
                   original_realpath(path, **kw))

        def preimage(path, names):
            self.assertEqual(['sdb'], names)
            self.assertFalse(self.removed)
            self.assertIn('detach_disk_live', self.events)
            self.assertIn('detach_disk_config', self.events)
            return dict(version=1, names=names)

        def absence(proof):
            self.assertTrue(self.removed)
            return True
        self.patch(privileged, 'inspect_connection_devices', preimage)
        self.patch(privileged, 'connection_devices_absent', absence)
        original_exists = fibre_channel.os.path.exists
        self.patch(fibre_channel.os.path, 'exists', lambda path:
                   not self.removed if isinstance(path, str) and (
                       path.startswith('/dev/disk/by-path/') or path in (
                           '/dev/sdb', '/sys/block/sdb/device/delete')) else
                   original_exists(path))

    def test_fc_core_uses_installed_owned_factory(self):
        self.prepare_connector()
        op = self.admit()
        result = self.execute(op)
        self.assertEqual('succeeded', result['status'])
        self.assertEqual(1, self.factory.call_count)
        self.assertEqual(0, self.native_scopes[0]._workers)
        self.assertFalse(self.native_scopes[0].uncertain)
        self.assertEqual('CONFIRMED', self.operation(op)['phases']['connect'])
        self.assertIn('device_path', jsonutils.loads(
            self.bdm().connection_info)['data'])

    def test_iscsi_core_uses_installed_owned_factory(self):
        self.prepare_connector('iscsi')
        op = self.admit()
        self.assertEqual('succeeded', self.execute(op)['status'])
        self.assertEqual(1, self.factory.call_count)
        self.assertEqual([('iscsiadm', '--login')], self.commands)
        self.assertEqual(0, self.native_scopes[0]._workers)

    def _connect_lost_reply(self, protocol):
        self.prepare_connector(protocol, lost=True)
        op = self.admit()
        self.assertEqual('needs_reconciliation', self.execute(op)['status'])
        self.assertEqual(1, len(self.commands))
        self.assertEqual('UNKNOWN', self.operation(op)['phases']['connect'])
        self.assertTrue(self.native_scopes[0].uncertain)
        self.assertEqual(0, self.native_scopes[0]._workers)
        self.assertIsNotNone(self.bdm())
        before = copy.deepcopy(self.events)
        commands = copy.deepcopy(self.commands)
        self.execute(op)
        self.assertEqual(before, self.events)
        self.assertEqual(commands, self.commands)
        self.assertEqual(1, self.factory.call_count)
        self.assertNotIn('attachment_delete', self.events)

    def test_fc_lost_reply_blocks_cleanup_and_replay(self):
        self._connect_lost_reply('fibre_channel')

    def test_iscsi_lost_reply_blocks_cleanup_and_replay(self):
        self._connect_lost_reply('iscsi')
        self.assertEqual([('iscsiadm', '--login')], self.commands)

    def detach_case(self, protocol, lost=False, multipath=False, proof=None):
        self.prepare_connector(protocol, multipath=multipath)
        original_fail = execution._Execution.fail

        def debug_fail(current):
            import traceback

            self.addDetail(
                'native_failure',
                __import__('testtools').content.text_content(
                    traceback.format_exc()
                ),
            )
            return original_fail(current)
        self.patch(execution._Execution, 'fail', debug_fail)
        op = self.admit()
        self.assertEqual('succeeded', self.execute(op)['status'])
        self.loss_on_remove = lost
        if proof == 'false':
            self.patch(privileged, 'connection_devices_absent',
                       lambda p: False)
        elif proof == 'missing':
            self.patch(privileged, 'inspect_connection_devices',
                       lambda *a: None)
        elif proof == 'rebound':
            self.patch(privileged, 'connection_devices_absent', mock.Mock(
                side_effect=exception.DeviceMutationConflict()))
        detach, unused = core.repository.admit(
            self.context,
            core.UUID,
            'project',
            core.VOLUME,
            'detach',
            {'version': 1},
            core.uuids.detach_key,
            'compute1',
            'volume_hotplug',
        )
        self.events.clear()
        result = self.execute(detach)
        if lost or proof:
            self.assertEqual('needs_reconciliation', result['status'])
            self.assertEqual('UNKNOWN', self.operation(detach)['phases'][
                'disconnect'])
            self.assertNotIn('attachment_delete', self.events)
            self.assertTrue(self.native_scopes[-1].uncertain)
        else:
            self.assertEqual('succeeded', result['status'])
            self.assertIn('attachment_delete', self.events)
            self.assertEqual(0, self.native_scopes[-1]._workers)
        self.assertEqual(2, self.factory.call_count)
        self.assertEqual(1, sum(args[0] == 'tee' for args in self.commands))

    def test_fc_core_disconnect_requires_physical_and_domain_absence(self):
        self.detach_case('fibre_channel')

    def test_iscsi_core_disconnect_requires_physical_and_domain_absence(self):
        self.detach_case('iscsi')

    def test_fc_core_disconnect_loss_retains_attachment(self):
        self.detach_case('fibre_channel', lost=True)

    def test_iscsi_core_disconnect_loss_retains_attachment(self):
        self.detach_case('iscsi', lost=True)

    def test_fc_multipath_disconnect(self):
        self.detach_case('fibre_channel', multipath=True)

    def test_iscsi_multipath_disconnect(self):
        self.detach_case('iscsi', multipath=True)

    def test_disconnect_false_absence_retains_attachment(self):
        self.detach_case('fibre_channel', proof='false')

    def test_disconnect_missing_preimage_retains_attachment(self):
        self.detach_case('iscsi', proof='missing')

    def test_disconnect_rebound_identity_retains_attachment(self):
        self.detach_case('iscsi', proof='rebound')

    def authority_drift(self, after=False):
        self.prepare_connector()
        original = self.factory.side_effect

        def factory(host, scope, ci):
            result = original(host, scope, ci)
            if after:
                connect = result.connect_volume

                def changed(*args, **kwargs):
                    value = connect(*args, **kwargs)
                    scope._execution.owner['generation'] += 1
                    return value
                result.connect_volume = changed
            else:
                scope._execution._dispatch = ('connect', -1)
            return result
        self.factory.side_effect = factory
        op = self.admit()
        self.assertIn(self.execute(op)['status'],
                      ('running', 'needs_reconciliation'))
        self.assertIn(self.operation(op)['phases']['connect'],
                      ('DISPATCHED', 'UNKNOWN'))
        self.assertTrue(self.native_scopes[0].uncertain)
        self.assertNotIn('attachment_complete', self.events)
        self.assertNotIn('attachment_delete', self.events)
        if not after:
            self.assertEqual([], self.commands)
        before = list(self.commands)
        self.execute(op)
        self.assertEqual(before, self.commands)

    def test_dispatch_revision_drift_before_send(self):
        self.authority_drift()

    def test_owner_drift_after_real_helper_blocks_confirmation(self):
        self.authority_drift(after=True)

    def ci_drift(self, after=False):
        self.prepare_connector()
        original = self.factory.side_effect

        def drift():
            self.volume_api.records[core.uuids.attachment][
                'connection_info']['target_lun'] = 8

        def factory(host, scope, ci):
            result = original(host, scope, ci)
            if after:
                connect = result.connect_volume

                def changed(*args, **kwargs):
                    value = connect(*args, **kwargs)
                    drift()
                    return value
                result.connect_volume = changed
            else:
                drift()
            return result
        self.factory.side_effect = factory
        op = self.admit()
        self.assertEqual('needs_reconciliation', self.execute(op)['status'])
        self.assertEqual('UNKNOWN', self.operation(op)['phases']['connect'])
        self.assertTrue(self.native_scopes[0].uncertain)
        if not after:
            self.assertEqual([], self.commands)
        self.assertNotIn('attachment_delete', self.events)

    def test_ci_drift_before_send_refuses_native_effect(self):
        self.ci_drift()

    def test_ci_drift_after_helper_cannot_confirm_connect(self):
        self.ci_drift(after=True)

    def test_caller_timeout_keeps_original_live_winner(self):
        import eventlet
        self.prepare_connector('iscsi')
        entered, resume = eventlet.event.Event(), eventlet.event.Event()
        original = self.factory.side_effect

        def factory(host, scope, ci):
            result = original(host, scope, ci)
            connect = result.connect_volume

            def delayed(*args, **kwargs):
                value = connect(*args, **kwargs)
                entered.send(True)
                resume.wait()
                return value
            result.connect_volume = delayed
            return result
        self.factory.side_effect = factory
        op = self.admit()
        worker = eventlet.spawn(self.execute, op)
        try:
            with eventlet.Timeout(3):
                entered.wait()
            # Transport waiter times out without cancelling the remote winner.
            with eventlet.Timeout(0.01, False):
                worker.wait()
            self.assertEqual('DISPATCHED', self.operation(op)
                             ['phases']['connect'])
            self.assertFalse(self.native_scopes[0].uncertain)
        finally:
            resume.send(True)
        with eventlet.Timeout(3):
            self.assertEqual('succeeded', worker.wait()['status'])
        before = list(self.commands)
        self.assertEqual('succeeded', self.execute(op)['status'])
        self.assertEqual(before, self.commands)
        self.assertEqual(1, self.factory.call_count)

    def test_unsupported_connector_refuses_before_allocation(self):
        self.prepare_connector()
        self.patch(scsi_transport, 'qualify_scsi', mock.Mock(
            side_effect=exception.DeviceMutationUnsupported()))
        op = self.admit()
        self.assertEqual('failed', self.execute(op)['status'])
        self.assertEqual([], self.events)
        self.factory.assert_not_called()

    def test_iscsi_multipath_real_native_workers_settle(self):
        self.prepare_connector('iscsi', multipath=True)
        op = self.admit()
        self.assertEqual('succeeded', self.execute(op)['status'])
        self.assertTrue(self.thread_ids)
        self.assertTrue(all(t != self.native_thread.get_ident()
                            for t in self.thread_ids))
        self.assertEqual(0, self.native_scopes[0]._workers)
        self.assertEqual('/dev/dm-1', jsonutils.loads(
            self.bdm().connection_info)['data']['device_path'])

    def test_iscsi_multipath_worker_loss_is_sticky(self):
        self.prepare_connector('iscsi', multipath=True, lost=True)
        op = self.admit()
        self.assertEqual('needs_reconciliation', self.execute(op)['status'])
        self.assertEqual([('iscsiadm', '--login')], self.commands)
        self.assertEqual(0, self.native_scopes[0]._workers)
        self.assertTrue(self.native_scopes[0].uncertain)
        self.assertEqual('UNKNOWN', self.operation(op)['phases']['connect'])

    def test_fc_multipath_real_body_preserves_returned_identity(self):
        self.prepare_connector(multipath=True)
        op = self.admit()
        self.assertEqual('succeeded', self.execute(op)['status'])
        data = jsonutils.loads(self.bdm().connection_info)['data']
        self.assertEqual('/dev/dm-1', data['device_path'])
        self.assertEqual(core.native_test.WWID, data['multipath_id'])

    def test_native_cancellation_marks_unknown_and_reraises(self):
        self.prepare_connector()

        def cancel(adapter, *args, scope, **kwargs):
            self.native_scopes.append(scope)
            raise Cancelled()
        self.patch(native.NativeAdapter, 'execute_connection', cancel)
        op = self.admit()
        self.assertRaises(Cancelled, self.execute, op)
        self.assertTrue(self.native_scopes[0].uncertain)
        self.assertEqual('UNKNOWN', self.operation(op)['phases']['connect'])

    def test_new_lun_requires_rollout_gate_before_effect(self):
        self.prepare_connector()
        self.flags(device_mutation_enabled=False, group='compute')
        op = self.admit()
        self.assertEqual('failed', self.execute(op)['status'])
        self.assertEqual([], self.events)
        self.factory.assert_not_called()

    def test_late_worker_and_dropped_result_cannot_confirm(self):
        self.prepare_connector()
        original = self.factory.side_effect
        resume = self.native_thread.Event()
        workers, failures, late_sends = [], [], []

        def factory(host, scope, ci):
            result = original(host, scope, ci)
            registered = scope.worker()
            registered.__enter__()

            def late():
                try:
                    if not resume.wait(3):
                        raise TimeoutError('late worker was not released')
                    scope.native_call(lambda: late_sends.append('send'))
                except BaseException as error:
                    failures.append(error)
                finally:
                    registered.__exit__(None, None, None)
            worker = self.native_thread.Thread(target=late)
            workers.append(worker)
            worker.start()
            return result
        self.factory.side_effect = factory
        op = self.admit()
        try:
            self.assertEqual('needs_reconciliation',
                             self.execute(op)['status'])
            self.assertEqual('UNKNOWN',
                             self.operation(op)['phases']['connect'])
            scope = self.native_scopes[0]
            self.assertTrue(scope.uncertain)
        finally:
            resume.set()
            for worker in workers:
                worker.join(3)
                self.assertFalse(worker.is_alive())
        self.assertEqual([], late_sends)
        self.assertEqual(1, len(failures))
        self.assertIsInstance(failures[0], exception.DeviceMutationConflict)
        self.assertEqual(0, scope._workers)
        self.assertTrue(scope.uncertain)

    def test_cancellation_recording_failure_preserves_original(self):
        self.prepare_connector()

        def cancel(adapter, *args, scope, **kwargs):
            self.native_scopes.append(scope)
            raise Cancelled()
        self.patch(native.NativeAdapter, 'execute_connection', cancel)
        self.patch(execution._Execution, 'fail', mock.Mock(
            side_effect=RuntimeError('recording failure')))
        op = self.admit()
        self.assertRaises(Cancelled, self.execute, op)
        self.assertEqual('DISPATCHED', self.operation(op)['phases']['connect'])
        self.assertTrue(self.native_scopes[0].uncertain)
        self.execute(op)
        self.assertEqual(1, len(self.native_scopes))

    def test_process_exit_retains_dispatched_without_reconstructed_scope(self):
        import subprocess
        import sys
        import textwrap
        from oslo_db.sqlalchemy import enginefacade
        import nova.conf
        from nova.db.main import api as db
        from nova import objects
        self.prepare_connector()
        path = (self.useFixture(fixtures.TempDir()).path +
                '/crashed-cell.sqlite')
        program = textwrap.dedent("""
            import os
            import runpy
            import sqlite3
            import sys
            from unittest import mock
            with mock.patch('unittest.main'):
                runpy.run_path('validation/run-unit.py')
            from oslo_db.sqlalchemy import enginefacade
            import nova.conf
            from nova.db.main import api as db
            from nova.tests.unit.compute.test_lun_owned_connection import (
                LunOwnedConnectionTest, _select_copied_cell)
            from nova.tests.unit.compute.test_lun_hotplug import repository
            fixture = LunOwnedConnectionTest(
                'test_fc_core_uses_installed_owned_factory')
            fixture.setUp()
            cell_manager = db.get_context_manager(fixture.context)
            engine = cell_manager.writer.get_engine()
            raw = engine.raw_connection()
            with sqlite3.connect(sys.argv[1]) as destination:
                raw.driver_connection.backup(destination)
            raw.close()
            manager = enginefacade.transaction_context()
            manager.configure(**db._get_db_conf(nova.conf.CONF.database,
                connection='sqlite:///' + sys.argv[1]))
            _select_copied_cell(fixture, manager, sys.argv[2])
            from nova.db.main import firmware
            firmware.serving(fixture.context, fixture.instance.uuid,
                             'compute1', fixture.context.cell_uuid)
            fixture.prepare_connector()
            original = repository.confirm
            def process_exit(context, op_id, revision, phase, owner, **kwargs):
                if phase == 'connect':
                    os._exit(73)
                return original(context, op_id, revision, phase, owner,
                                **kwargs)
            repository.confirm = process_exit
            fixture.execute(fixture.admit())
            raise AssertionError('process exit seam was not reached')
        """)
        setup, body = program.split('fixture = LunOwnedConnectionTest(', 1)
        program = (setup + 'try:\n' + textwrap.indent(
            'fixture = LunOwnedConnectionTest(' + body, '    ') +
            '\nexcept BaseException:\n'
            '    import traceback\n'
            '    traceback.print_exc(file=sys.__stderr__)\n'
            '    raise\n')
        child = subprocess.run([sys.executable, '-c', program, path,
                                self.context.cell_uuid],
                               capture_output=True, text=True, timeout=20)
        self.assertEqual(73, child.returncode, child.stdout + child.stderr)
        manager = enginefacade.transaction_context()
        manager.configure(**db._get_db_conf(nova.conf.CONF.database,
            connection='sqlite:///' + path))
        _select_copied_cell(self, manager)
        self.addCleanup(self.context.db_connection.writer.get_engine().dispose)
        topology = core.repository.get_topology(self.context, core.UUID)
        operation = core.repository.get_operation(
            self.context, topology['active_operation_id'])
        self.assertEqual('DISPATCHED', operation['phases']['connect'])
        self.assertTrue(operation['executor_id'])
        self.instance = objects.Instance.get_by_uuid(
            self.context, core.UUID, expected_attrs=['system_metadata'])
        self.assertEqual('running', self.execute(operation)['status'])
        self.assertEqual(operation, self.operation(operation))
        self.assertEqual([], self.events)
        self.factory.assert_not_called()
        self.assertIsNotNone(self.bdm())
        self.assertEqual(operation['id'], core.repository.get_topology(
            self.context, core.UUID)['active_operation_id'])


class Cancelled(BaseException):
    pass
