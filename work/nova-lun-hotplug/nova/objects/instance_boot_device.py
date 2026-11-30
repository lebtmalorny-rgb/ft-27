# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

from oslo_utils import uuidutils

from nova.db.main import api as db
from nova.objects import base
from nova.objects import fields


@base.NovaObjectRegistry.register
class InstanceBootDevice(base.NovaTimestampObject, base.NovaObject):
    # Version 1.0: Initial version.
    VERSION = '1.0'

    fields = {
        'id': fields.IntegerField(read_only=True),
        'uuid': fields.UUIDField(nullable=False),
        'instance_uuid': fields.UUIDField(nullable=False),
        'device_type': fields.StringField(nullable=False),
        'device_id': fields.StringField(nullable=False),
        'boot_index': fields.NonNegativeIntegerField(nullable=False),
    }

    @staticmethod
    def _from_db_object(context, boot_device, db_boot_device):
        for field in boot_device.fields:
            setattr(boot_device, field, db_boot_device[field])

        boot_device._context = context
        boot_device.obj_reset_changes()
        return boot_device


@base.NovaObjectRegistry.register
class InstanceBootDeviceList(base.ObjectListBase, base.NovaObject):
    # Version 1.0: Initial version.
    VERSION = '1.0'

    fields = {
        'objects': fields.ListOfObjectsField('InstanceBootDevice'),
    }

    @base.remotable_classmethod
    def get_by_instance_uuid(cls, context, instance_uuid):
        db_boot_devices = db.instance_boot_device_get_by_instance_uuid(
            context,
            instance_uuid,
        )
        return base.obj_make_list(
            context,
            cls(context),
            InstanceBootDevice,
            db_boot_devices,
        )

    @base.remotable_classmethod
    def replace(cls, context, instance_uuid, devices):
        values = [
            {
                'uuid': uuidutils.generate_uuid(),
                'instance_uuid': instance_uuid,
                'device_type': device['device_type'],
                'device_id': device['device_id'],
                'boot_index': boot_index,
            }
            for boot_index, device in enumerate(devices)
        ]

        db_boot_devices = db.instance_boot_device_set(
            context,
            instance_uuid,
            values,
        )
        return base.obj_make_list(
            context,
            cls(context),
            InstanceBootDevice,
            db_boot_devices,
        )

    @base.remotable_classmethod
    def destroy(cls, context, instance_uuid):
        db.instance_boot_device_delete_all(context, instance_uuid)