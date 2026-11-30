# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""The LUN transport cannot select an ordinary backend or borrow its scope."""
from types import SimpleNamespace
from unittest import mock

from nova import exception
from nova import test
from nova.virt.libvirt import scsi_transport


class ScsiTransportBoundaryTest(test.NoDBTestCase):
    def test_unsupported_transports_never_construct_or_execute_connector(self):
        with mock.patch.object(scsi_transport, 'iscsi_connector') as iscsi, \
                mock.patch.object(scsi_transport, 'fc_connector') as fc, \
                mock.patch.object(scsi_transport.rootwrap, 'execute') as run:
            for protocol in ('nfs', 'rbd', 'nvmeof', 'local', None):
                with self.subTest(protocol=protocol):
                    self.assertRaises(exception.DeviceMutationUnsupported,
                        scsi_transport.volume_driver, None, SimpleNamespace(),
                        {'driver_volume_type': protocol, 'data': {}})
            iscsi.assert_not_called()
            fc.assert_not_called()
            run.assert_not_called()

    def test_encryption_and_foreign_bindings_cannot_select_core_factory(self):
        with mock.patch.object(scsi_transport, '_volume_driver') as factory:
            for protocol in ('iscsi', 'fibre_channel'):
                ci = {'driver_volume_type': protocol, 'data': {}}
                self.assertRaises(exception.DeviceMutationUnsupported,
                    scsi_transport.volume_driver, None, SimpleNamespace(),
                    dict(ci, data={'encrypted': True}))
                self.assertRaises(exception.DeviceMutationUnsupported,
                    scsi_transport.volume_driver, None,
                    SimpleNamespace(plain_crypto={}), ci)
                for field in ('_ordinary_attach_driver', '_ordinary_incoming'):
                    self.assertRaises(exception.DeviceMutationConflict,
                        scsi_transport.volume_driver, None,
                        SimpleNamespace(**{field: object()}), ci)
            factory.assert_not_called()

    def test_core_disconnect_refuses_crypto_before_os_brick(self):
        # Exercise the real owned removal entry without constructing a device.
        scope = SimpleNamespace(require_removal=mock.Mock())
        connector = object.__new__(scsi_transport._FCConnector)
        connector._mutation_scope = scope
        with mock.patch.object(scsi_transport.fibre_channel.FibreChannelConnector,
                               'disconnect_volume') as disconnect:
            self.assertRaises(exception.DeviceMutationUnsupported,
                connector._disconnect_owned, {'encrypted': True}, None,
                False, False)
            scope.plain_crypto = {}
            self.assertRaises(exception.DeviceMutationUnsupported,
                connector._disconnect_owned, {}, None, False, False)
            disconnect.assert_not_called()
