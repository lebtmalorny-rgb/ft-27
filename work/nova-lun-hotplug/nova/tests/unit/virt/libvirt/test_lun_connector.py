# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Selected connector observation with only native read peers replaced."""
import contextlib
import copy
import io
from types import SimpleNamespace
from unittest import mock

from os_brick.initiator import connector
from os_brick.initiator import linuxfc
from os_brick.initiator.connectors import nvmeof

from nova.compute import storage_contract
from nova import exception
from nova import test
from nova.virt.libvirt import storage_adapters


@contextlib.contextmanager
def read_peers(case, local, missing=False):
    case.flags(my_block_storage_ip=local['ip'])
    hostpath = '/sys/class/fc_host/host7'
    attributes = dict(port_name='0x' + local['wwpns'][0],
                      node_name='0x' + local['wwnns'][0], port_state='Online')
    reads = []

    def read_attribute(path, mode):
        case.assertEqual('rt', mode)
        case.assertTrue(path.startswith(hostpath + '/'))
        reads.append(path)
        return io.StringIO(attributes[path.rsplit('/', 1)[1]])

    def read_command(*args, **kwargs):
        case.assertEqual(('cat', '/etc/iscsi/initiatorname.iscsi'), args)
        case.assertEqual({'run_as_root': True,
                          'root_helper':
                              storage_adapters.utils.get_root_helper()},
                         kwargs)
        return ('' if missing else
                'InitiatorName=' + local['initiator'] + '\n'), ''

    with mock.patch.object(connector, 'get_connector_properties',
                           return_value=copy.deepcopy(local)) as generic, \
            mock.patch.object(nvmeof.NVMeOFConnector,
                              'get_connector_properties') as nvme, \
            mock.patch.object(linuxfc.glob, 'glob',
                              return_value=[] if missing else
                              [hostpath]) as glob, \
            mock.patch.object(linuxfc, 'open', side_effect=read_attribute,
                              create=True), \
            mock.patch.object(storage_adapters.rootwrap, 'execute',
                              side_effect=read_command) as execute:
        yield SimpleNamespace(generic=generic, nvme=nvme, execute=execute,
                              glob=glob, reads=reads)
        generic.assert_not_called()
        nvme.assert_not_called()
        if not missing:
            case.assertTrue(reads)
        case.assertTrue(execute.called)
        for call in glob.call_args_list:
            case.assertEqual(('/sys/class/fc_host/*',), call.args)


class ReadonlyConnectorTest(test.NoDBTestCase):
    def test_driver_lun_connector_uses_only_selected_scsi_reader(self):
        from nova.virt.libvirt import driver
        local = self.local()
        with read_peers(self, local), mock.patch.object(
                storage_adapters, 'readonly_connector_properties',
                side_effect=AssertionError('mixed storage reader')):
            result = driver.LibvirtDriver.get_lun_connector(None, None)
        self.assertEqual(local, result)

    def test_lun_target_support_uses_scsi_qualification(self):
        from nova.virt.libvirt import driver
        self.flags(device_mutation_enabled=True, group='compute')
        self.flags(virt_type='kvm', group='libvirt')
        disk = SimpleNamespace(supported=True, buses=['scsi'],
                               device_types={'disk', 'lun'})
        host = SimpleNamespace(
            get_capabilities=lambda: SimpleNamespace(
                host=SimpleNamespace(cpu=SimpleNamespace(arch='x86_64'))),
            get_domain_capabilities=lambda: {'x86_64': {
                'machine': SimpleNamespace(devices=SimpleNamespace(disk=disk))}})
        with mock.patch.object(storage_adapters, 'qualify_selected',
                               side_effect=AssertionError('mixed readiness')):
            self.assertTrue(driver.LibvirtDriver.supports_lun_target(
                SimpleNamespace(_host=host)))

    def local(self):
        self.flags(host='compute1')
        return dict(host='compute1', ip='192.0.2.1',
                    initiator='iqn.2026-01.test:source',
                    wwpns=['1000000000000001'], wwnns=['2000000000000001'])

    def test_actual_selected_getters_return_local_evidence(self):
        local = self.local()
        with read_peers(self, local) as peers:
            result = storage_adapters.readonly_connector_properties()
        self.assertEqual(local, result)
        self.assertEqual(6, len(peers.reads))
        self.assertEqual(1, peers.execute.call_count)
        evidence = storage_contract.connector_evidence(result, 'compute1')
        self.assertEqual({'initiator': local['initiator']}, evidence['iscsi'])
        self.assertEqual(local['wwpns'], evidence['fibre_channel']['wwpns'])

    def test_missing_selected_identity_refuses_without_setup(self):
        with read_peers(self, self.local(), missing=True):
            raw = storage_adapters.readonly_connector_properties()
            self.assertRaises(exception.DeviceMutationConflict,
                              storage_contract.connector_evidence,
                              raw, 'compute1')

    def test_invalid_selected_identity_refuses_without_setup(self):
        local = self.local()
        local['wwpns'] = ['invalid']
        with read_peers(self, local):
            raw = storage_adapters.readonly_connector_properties()
            self.assertRaises(exception.DeviceMutationConflict,
                              storage_contract.connector_evidence,
                              raw, 'compute1')

    def test_read_executor_denies_other_commands_paths_or_options(self):
        allowed = dict(run_as_root=True,
                       root_helper=storage_adapters.utils.get_root_helper())
        read = ('cat', '/etc/iscsi/initiatorname.iscsi')
        cases = [
            (('tee', '/etc/iscsi/initiatorname.iscsi'), allowed),
            (('cat', '/etc/nvme/hostnqn'), allowed),
            (read, dict(allowed, process_input='write')),
            (read, dict(allowed, run_as_root=1)),
            (read, dict(allowed, root_helper='different-helper')),
        ]
        with mock.patch.object(
                storage_adapters.rootwrap, 'execute') as execute:
            for args, kwargs in cases:
                self.assertRaises(exception.DeviceMutationUnsupported,
                                  storage_adapters._readonly_connector_execute,
                                  *args, **kwargs)
        execute.assert_not_called()
