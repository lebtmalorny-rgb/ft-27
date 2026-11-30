#    Licensed under the Apache License, Version 2.0 (the "License"); you may
#    not use this file except in compliance with the License. You may obtain
#    a copy of the License at
#
#         http://www.apache.org/licenses/LICENSE-2.0
#
#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
#    WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
#    License for the specific language governing permissions and limitations
#    under the License.

import copy

import nova.conf
from nova.virt.libvirt import ordinary_nvme_guard, ordinary_nvme_native
from nova import utils
from nova.virt.libvirt.volume import volume as libvirt_volume

from os_brick import initiator
from os_brick.initiator import connector

from oslo_log import log as logging

LOG = logging.getLogger(__name__)

CONF = nova.conf.CONF


class LibvirtNVMEVolumeDriver(libvirt_volume.LibvirtVolumeDriver):
    """Driver to attach NVMe volumes to libvirt."""

    def __init__(self, connection):
        super(LibvirtNVMEVolumeDriver,
              self).__init__(connection)

        self.connector = connector.InitiatorConnector.factory(
            initiator.NVME, utils.get_root_helper(),
            use_multipath=CONF.libvirt.volume_use_multipath,
            device_scan_attempts=CONF.libvirt.num_nvme_discover_tries,
            enforce_multipath=CONF.libvirt.volume_enforce_multipath)

    def connect_volume(self, connection_info, instance):
        permit = ordinary_nvme_guard.owned(self.host, instance, connection_info, 'connect')
        if type(permit) is ordinary_nvme_guard.ScopedAttachPermit:
            permit.before_connect(self, connection_info)
        before = copy.deepcopy(connection_info) if permit is not None else None
        device_info = (ordinary_nvme_native.call(permit.scope, self.connector,
            'connect', connection_info['data']) if permit is not None else
            self.connector.connect_volume(connection_info['data']))
        LOG.debug("Connecting NVMe volume with device_info %s",
                  device_info, instance=instance)

        if permit is not None:
            realized = copy.deepcopy(connection_info)
            realized['data']['device_path'] = device_info['path']
            permit.connected(self.host, instance, before, realized, device_info)
        connection_info['data']['device_path'] = device_info['path']

    def disconnect_volume(self, connection_info, instance, force=False):
        """Detach the volume from the instance."""
        permit = ordinary_nvme_guard.owned(self.host, instance, connection_info, 'disconnect')
        LOG.debug("Disconnecting NVMe disk", instance=instance)
        if permit is not None:
            ordinary_nvme_native.call(permit.scope, self.connector, 'disconnect',
                                      connection_info['data'], force=force)
        else:
            self.connector.disconnect_volume(connection_info['data'], None, force=force)
        super(LibvirtNVMEVolumeDriver,
              self).disconnect_volume(connection_info, instance, force=force)

    def extend_volume(self, connection_info, instance, requested_size):
        """Extend the volume."""
        permit = ordinary_nvme_guard.owned(self.host, instance, connection_info, 'extend')
        LOG.debug("calling os-brick to extend NVMe Volume", instance=instance)
        new_size = (ordinary_nvme_native.call(permit.scope, self.connector,
            'extend', connection_info['data']) if permit is not None else
            self.connector.extend_volume(connection_info['data']))
        if permit is not None:
            permit.extended(self.host, instance, connection_info, new_size)
        LOG.debug("Extend NVMe Volume %s; new_size=%s",
                  connection_info['data'].get('device_path'),
                  new_size, instance=instance)
        return new_size
