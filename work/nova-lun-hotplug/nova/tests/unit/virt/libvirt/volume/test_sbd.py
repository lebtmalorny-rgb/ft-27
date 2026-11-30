# prober-sber-header-placeholder # noqa: H102

from unittest import mock

from nova.tests.unit.virt.libvirt.volume import test_volume
from nova.virt.libvirt.volume import sbd as nova_sbd

import storage_client


class LibvirtVSBDVolumeDriverTestCase(test_volume.LibvirtVolumeBaseTestCase):
    """Tests for the VSBD volume driver"""

    def setUp(self):
        super(LibvirtVSBDVolumeDriverTestCase, self).setUp()

    @mock.patch.object(storage_client, 'StorageTool')
    def test_libvirt_vsbd_driver(self, mock_tool):
        mock_tool.vhost = mock.MagicMock()

        test_cluster_id = '123'
        test_volume = '1234567890abcdef'
        test_uuid = "457cf150-5d89-4f36-a35e-4dbff33dff54"
        test_sock = f'{test_cluster_id}-{test_volume}-{test_uuid}.sock'
        test_membership = '/etc/storage/mds_list.yml'
        test_sock_path = '/var/lib/storage/' + test_sock

        mock_vm_instance = mock.Mock()
        mock_vm_instance.uuid = test_uuid

        vsbd_driver = nova_sbd.LibvirtVSBDVolumeDriver(self.fake_host)

        connection_info = {'data': {'cluster_id': test_cluster_id,
                                    'volume': test_volume,
                                    'membership': test_membership}}
        mock_tool.return_value.vhost.attach.return_value = {
            'result': {'socket': test_sock_path}
        }

        vsbd_driver.connect_volume(connection_info, mock_vm_instance)
        mock_tool.return_value.vhost.attach.assert_called_once_with(
            vol_id=connection_info['data']['volume'],
            socket=test_sock,
            lease="exclusive",
        )
        self.assertEqual(connection_info['data']['device_path'],
                         test_sock_path)

        vsbd_driver.disconnect_volume(connection_info, mock_vm_instance)
        mock_tool.return_value.vhost.detach.assert_called_once_with(
            socket=test_sock_path)
