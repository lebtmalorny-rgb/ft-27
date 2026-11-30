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

"""Versioned cell repository access with journal transitions in the DB."""


from oslo_serialization import jsonutils
from oslo_utils import versionutils

from nova.db.main import lun_hotplug as db
from nova import exception
from nova.objects import base
from nova.objects import fields


class _JSONValue(fields.FieldType):
    """Preserve nested JSON types without lossy dict-of-strings coercion."""

    @staticmethod
    def coerce(obj, attr, value):
        return jsonutils.loads(
            jsonutils.dumps(value, allow_nan=False, default=None))

    @staticmethod
    def to_primitive(obj, attr, value):
        return _JSONValue.coerce(obj, attr, value)

    @staticmethod
    def from_primitive(obj, attr, value):
        return _JSONValue.coerce(obj, attr, value)

    def get_schema(self):
        return {}


class _BootAnchorValue(_JSONValue):
    @staticmethod
    def coerce(obj, attr, value):
        from nova.compute import boot_policy
        boot_policy.validate_anchor(value)
        return _JSONValue.coerce(obj, attr, value)

    @staticmethod
    def from_primitive(obj, attr, value):
        return _BootAnchorValue.coerce(obj, attr, value)

    @staticmethod
    def to_primitive(obj, attr, value):
        return _BootAnchorValue.coerce(obj, attr, value)


class _JournalObject(
    base.NovaTimestampObject, base.NovaObject, base.NovaObjectDictCompat
):
    MIN_VERSION = '1.0'

    def obj_make_compatible(self, primitive, target_version):
        if (versionutils.convert_version_to_tuple(target_version) <
                versionutils.convert_version_to_tuple(self.MIN_VERSION)):
            raise exception.ObjectActionError(
                action='obj_make_compatible',
                reason='LUN hotplug journal requires object version ' +
                       self.MIN_VERSION,
            )
        super().obj_make_compatible(primitive, target_version)

    @staticmethod
    def _from_db(context, obj, values):
        for field in obj.fields:
            setattr(obj, field, values[field])
        obj._context = context
        obj.obj_reset_changes()
        return obj


@base.NovaObjectRegistry.register
class InstanceLunTopology(_JournalObject):
    # 1.3: complete captured serial/console target model identity.
    # 1.4: finite source-observed local disk slot association.
    VERSION = '1.4'
    MIN_VERSION = '1.4'
    fields = {
        'instance_uuid': fields.UUIDField(),
        'schema_version': fields.IntegerField(),
        'revision': fields.IntegerField(),
        'active_operation_id': fields.UUIDField(nullable=True),
        'controllers': fields.Field(_JSONValue()),
        'allocations': fields.Field(_JSONValue()),
        'machine': fields.Field(_JSONValue(), nullable=True),
        'preserved_devices': fields.Field(_JSONValue()),
        'boot_policy_anchor': fields.Field(_BootAnchorValue(), nullable=True),
    }

    @base.remotable_classmethod
    def get_by_instance_uuid(cls, context, instance_uuid):
        return cls._from_db(
            context, cls(context), db.get_topology(context, instance_uuid)
        )


@base.NovaObjectRegistry.register
class VolumeHotplugOperation(_JournalObject):
    # 1.1: local writes atomically consume their guarded operation revision.
    # This unreleased contract cannot downgrade to the old writer semantics.
    # 1.2: protected initial source/capability before schema2 publication.
    VERSION = '1.2'
    MIN_VERSION = '1.2'
    fields = {
        'id': fields.UUIDField(),
        'instance_uuid': fields.UUIDField(),
        'project_id': fields.StringField(),
        'volume_id': fields.UUIDField(),
        'kind': fields.StringField(),
        'request': fields.Field(_JSONValue()),
        'request_hash': fields.StringField(),
        'idempotency_key': fields.StringField(),
        'revision': fields.IntegerField(),
        'host': fields.StringField(),
        'task_state': fields.StringField(),
        'executor_id': fields.StringField(nullable=True),
        'generation': fields.IntegerField(),
        'status': fields.StringField(),
        'phase': fields.StringField(nullable=True),
        'phases': fields.Field(_JSONValue()),
        'native_intents': fields.Field(_JSONValue()),
        'reason_code': fields.StringField(nullable=True),
        'observations': fields.Field(_JSONValue()),
        'bdm_uuid': fields.UUIDField(nullable=True),
        'attachment_id': fields.UUIDField(nullable=True),
        'recovery_of': fields.UUIDField(nullable=True),
    }

    @base.remotable_classmethod
    def get_by_id(cls, context, operation_id):
        return cls._from_db(
            context, cls(context), db.get_operation(context, operation_id)
        )

    @base.remotable_classmethod
    def get_replay(cls, context, instance_uuid, project_id, volume_id, kind,
                   request, idempotency_key):
        values = db.get_replay(context, instance_uuid, project_id, volume_id,
                               kind, request, idempotency_key)
        if values is not None:
            return cls._from_db(context, cls(context), values)

    @base.remotable_classmethod
    def get_latest_by_instance(cls, context, instance_uuid, project_id,
                               volume_ids):
        return [cls._from_db(context, cls(context), values) for values in
                db.get_latest_by_instance(context, instance_uuid, project_id,
                                          volume_ids)]

    @base.remotable_classmethod
    def admit(
        cls,
        context,
        instance_uuid,
        project_id,
        volume_id,
        kind,
        request,
        idempotency_key,
        host,
        task_state,
    ):
        values, replay = db.admit(
            context,
            instance_uuid,
            project_id,
            volume_id,
            kind,
            request,
            idempotency_key,
            host,
            task_state,
        )
        return cls._from_db(context, cls(context), values), replay

    @base.remotable
    def initial_source_inputs(self, revision, owner):
        self._require_initial_source_version()
        from nova.db.main import lun_initial_source
        self._from_db(self._context, self, lun_initial_source.inputs(
            self._context, self.id, revision, owner))

    @base.remotable
    def initial_source_candidate(self, revision, owner, xmls, source_context):
        self._require_initial_source_version()
        from nova.db.main import lun_initial_source
        self._from_db(self._context, self, lun_initial_source.candidate(
            self._context, self.id, revision, owner, xmls, source_context))

    @base.remotable
    def initial_source_publish(self, revision, owner, xmls, evidence):
        self._require_initial_source_version()
        from nova.db.main import lun_initial_source
        self._from_db(self._context, self, lun_initial_source.publish(
            self._context, self.id, revision, owner, xmls, evidence))

    @base.remotable_classmethod
    def initial_firmware_inputs(cls, context, operation_id, owner):
        from nova.db.main import lun_initial_source
        return lun_initial_source.firmware_inputs(context, operation_id, owner)

    @base.remotable
    def claim(self, expected_revision, host, executor_id):
        self._from_db(
            self._context,
            self,
            db.claim(
                self._context, self.id, expected_revision, host, executor_id
            ),
        )

    @base.remotable
    def update(self, expected_revision, changes, topology=None, owner=None):
        self._from_db(
            self._context,
            self,
            db.update(
                self._context,
                self.id,
                expected_revision,
                changes,
                topology=topology,
                owner=owner,
            ),
        )

    @base.remotable
    def seal_native_intent(self, expected_revision, phase, payload, owner):
        self._from_db(
            self._context, self,
            db.seal_native_intent(self._context, self.id, expected_revision,
                                  phase, payload, owner))

    @base.remotable
    def dispatch(self, expected_revision, phase, owner):
        self._from_db(
            self._context,
            self,
            db.dispatch(
                self._context, self.id, expected_revision, phase, owner
            ),
        )

    @base.remotable
    def confirm(self, expected_revision, phase, owner, observations=None):
        self._from_db(
            self._context,
            self,
            db.confirm(
                self._context,
                self.id,
                expected_revision,
                phase,
                owner,
                observations=observations,
            ),
        )

    @base.remotable
    def unknown(self, expected_revision, phase, owner, observations=None):
        self._from_db(
            self._context,
            self,
            db.unknown(
                self._context,
                self.id,
                expected_revision,
                phase,
                owner,
                observations=observations,
            ),
        )

    @base.remotable
    def finish(self, expected_revision, status, owner=None, reason_code=None):
        self._from_db(
            self._context,
            self,
            db.finish(
                self._context,
                self.id,
                expected_revision,
                status,
                owner=owner,
                reason_code=reason_code,
            ),
        )

    @base.remotable
    def write_bdm(self, expected_revision, phase, owner):
        self._require_local_writer_version()
        self._from_db(self._context, self, db.write_bdm(
            self._context, self.id, expected_revision, phase, owner))

    @base.remotable
    def write_detach(self, expected_revision, phase, owner):
        self._require_local_writer_version()
        self._from_db(self._context, self, db.write_detach(
            self._context, self.id, expected_revision, phase, owner))

    def _require_initial_source_version(self):
        if versionutils.convert_version_to_tuple(self.VERSION) < (1, 2):
            raise exception.ObjectActionError(
                action='initial_source',
                reason='Initial source requires object version 1.2')

    def _require_local_writer_version(self):
        # Deserialized old objects retain their wire VERSION even when the
        # registry resolves them to this class. Reject before touching DB.
        if versionutils.convert_version_to_tuple(self.VERSION) < (1, 1):
            raise exception.ObjectActionError(
                action='local_write',
                reason='Guarded local writes require object version 1.1')
