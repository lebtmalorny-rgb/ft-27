# Copyright 2026
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from nova import test
from nova.virt.libvirt import config as vconfig
from nova.virt.libvirt import driver as libvirt_driver


class TestInstanceBootOrderLun(test.NoDBTestCase):
    def test_lun_bdm_uses_disk_api_type(self):
        guest = vconfig.LibvirtConfigGuest()
        guest.os_boot_dev = ['hd']
        lun_config = vconfig.LibvirtConfigGuestDisk()
        lun_config.source_type = 'block'
        lun_config.source_device = 'lun'
        lun_config.source_path = '/dev/sdb'
        lun_config.target_dev = 'sdb'
        lun_config.target_bus = 'scsi'
        block_device_info = {
            'block_device_mapping': [{
                'mount_device': '/dev/sdb',
                'device_type': 'lun',
                'uuid': 'bdm-lun-id',
                'volume_id': 'bdm-lun-id',
            }],
            'boot_order': [{
                'device_type': 'disk',
                'device_id': 'bdm-lun-id',
                'boot_index': 0,
            }],
        }

        libvirt_driver.LibvirtDriver._apply_instance_boot_order(
            guest, {}, block_device_info, [lun_config], [])

        self.assertEqual('1', lun_config.boot_order)
        self.assertEqual([], guest.os_boot_dev)
        self.assertEqual('1', lun_config.format_dom().find('boot').get('order'))
