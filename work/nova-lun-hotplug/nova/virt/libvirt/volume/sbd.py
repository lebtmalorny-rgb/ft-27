# prober-sber-header-placeholder # noqa: H102

from oslo_log import log as logging

import nova.conf
from nova.virt.libvirt.volume import volume as libvirt_volume

import uuid

import storage_client

LOG = logging.getLogger(__name__)

CONF = nova.conf.CONF


class LibvirtSBDVolumeDriver(libvirt_volume.LibvirtBaseVolumeDriver):
    """Attaches SBD volumes to libvirt"""

    def __init__(self, host):
        super(LibvirtSBDVolumeDriver, self).__init__(host, is_block_dev=False)

    def get_config(self, connection_info, disk_info):
        """Returns xml for libvirt."""
        conf = super(LibvirtSBDVolumeDriver, self).get_config(
            connection_info, disk_info)
        conf.source_type = 'network'
        conf.source_protocol = 'sbd'
        conf.source_name = connection_info['data'].get('name')
        # volume stored without 0x prefix, but sbd in libvirt expect 0x prefix
        conf.source_volume = f"0x{connection_info['data']['volume']}"
        conf.source_membership = connection_info['data'].get('membership')

        # When other connection_info fields are filled by cinder,
        # ['data']['client'] filled by Nova itself, when
        # LibvirtSBDVolumeDriver.connect_volume
        # is called
        conf.source_client = connection_info['data'].get('client')
        if conf.source_client is None:
            LOG.warning('No client ID is available! This is abnormal!')

        return conf

    @staticmethod
    def instance_uuid_to_client_id(instance_uuid: str):
        """Convert Instance UUID to client ID."""
        uuid_obj = uuid.UUID(instance_uuid)
        # Total size of client ID is 8 bytes
        # but highest byte is used for special purposes,
        # so we are dropping 9 bytes in total from UUID
        return int.from_bytes(
            uuid_obj.bytes[0:7], byteorder='big', signed=False)

    def connect_volume(self, connection_info, instance):
        super().connect_volume(connection_info, instance)
        connection_info['data']['client'] = str(
            LibvirtSBDVolumeDriver.instance_uuid_to_client_id(instance.uuid))

    def disconnect_volume(self, connection_info, instance, force=False):
        connection_info['data'].pop('client', None)
        super().disconnect_volume(connection_info, instance)

    def extend_volume(self, connection_info, instance, requested_size):
        # There is nothing to do for sbd volume. Cinder already
        # extended the volume and there is no local block device which
        # needs to be refreshed.
        return requested_size


class LibvirtVSBDVolumeDriver(libvirt_volume.LibvirtBaseVolumeDriver):
    """Attach SBD volume to libvirt using vhostd server"""

    def __init__(self, host):
        super(LibvirtVSBDVolumeDriver, self).__init__(host, is_block_dev=False)

    def get_config(self, connection_info, disk_info):
        """Returns xml for libvirt"""
        conf = super(LibvirtVSBDVolumeDriver, self).get_config(
            connection_info, disk_info)
        conf.driver_cache = None  # driver cache have no support in vhostuser
        conf.serial = None  # serial have no support in vhostuser
        conf.source_type = 'vhostuser'
        conf.source_path = connection_info['data']['device_path']
        conf.shareable = False
        LOG.debug('vsbd: source_type = %s, source_path = %s',
                  conf.source_type, conf.source_path)
        return conf

    def connect_volume(self, connection_info, instance):
        """Connect volume as VHOST attachment"""
        super().connect_volume(connection_info, instance)
        volume_id = connection_info['data']['volume']
        cluster_id = connection_info['data']['cluster_id']
        sock_name = f'{cluster_id}-{volume_id}-{instance.uuid}.sock'
        if connection_info.get('multiattach', False):
            lease = 'shared-rw'
        else:
            lease = 'exclusive'
        LOG.debug('vsbd: attach volume (%s:%s) to socket (%s)', cluster_id,
                  volume_id, sock_name)
        tool = storage_client.StorageTool(
            mds=storage_client.MetadataServerInfo(
                connection_info['data'].get('membership')
            ),
            creds=storage_client.CredentialInfo(
                connection_info['data'].get('secret_file')
            ),
            commander=storage_client.ShellCommander,
        )
        try:
            resp = tool.vhost.attach(
                vol_id=volume_id,
                socket=sock_name,
                lease=lease,
            )
        except storage_client.errors.StorageToolError as ste:
            if "already attached" not in str(ste):
                raise
            # NOTE(dvkubatkin): do reattach if attach options changed
            tool.vhost.detach(socket=sock_name)
            resp = tool.vhost.attach(
                vol_id=volume_id,
                socket=sock_name,
                lease=lease,
            )
        LOG.debug('vsbd: attach response: (%s)', repr(resp))
        connection_info['data']['device_path'] = resp['result']['socket']

    def disconnect_volume(self, connection_info, instance, force=False):
        """Disconnect volume from VHOST server"""
        tool = storage_client.StorageTool(
            mds=storage_client.MetadataServerInfo(
                connection_info['data'].get('membership')
            ),
            creds=storage_client.CredentialInfo(
                connection_info['data'].get('secret_file')
            ),
            commander=storage_client.ShellCommander,
        )
        try:
            resp = tool.vhost.detach(
                socket=connection_info['data']['device_path'])
            LOG.debug('vsbd: detach response: (%s)', repr(resp))
        except storage_client.StorageToolError as exp:
            LOG.warning('vsbd: ignore vhost detach failure: (%s)', exp)
        super().disconnect_volume(connection_info, instance)

    def extend_volume(self, connection_info, instance, requested_size):
        # Use -1 as indicator that no work from hypervisor needed
        return -1
