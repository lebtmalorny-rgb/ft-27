# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Versioned access to the authoritative cell device receipt repository."""
from nova.db.main import device_mutation as db
from nova import exception
from nova.objects import base
from nova.objects import fields
from nova.objects.lun_hotplug import _JournalObject
from nova.objects.lun_hotplug import _JSONValue


@base.NovaObjectRegistry.register
class InstanceDeviceMutation(_JournalObject):
    # 1.2: storage consumers require CI-bound readonly verification. Older
    # conductors must not admit work using these semantics or new writers.
    # 1.3: fixed attribute PUT and swap contracts plus exact BDM rebind.
    # 1.4: fixed snapshot/CI receipts and explicit unmanaged target proofs.
    # 1.5: independently negotiated ordinary network consumers and writers.
    # 1.6: PVS local writers and trusted WAITING event admission/receipts.
    # 1.7: typed public dispatch, bounded discovery and safe admin closure.
    # 1.8: typed startup and immutable original-source cleanup authority.
    # 1.9: destination proposal and ordinary regeneration receipts.
    # 1.10: immutable receiving connector provenance and regeneration v2.
    # 1.11: exclusive read-only adoption and atomic schema2 publication.
    # 1.12: finite local-power admission; no native power grants yet.
    # 1.14: complete protected boot inputs and fresh PVS intent binding.
    # 1.15: sealed startup guest inputs and typed materialization phases.
    # 1.16: source-observed local slots and protected BDM-role binding.
    # 1.17: read-only protected same-host firmware observation inputs.
    # 1.18: sealed running adoption source and finite firmware capability.
    # 1.19: owned explicit start/HARD preparation and terminal boot publisher.
    # 1.20: provisional atomic topology-free ordinary start/HARD bundle,
    # including fixed ordinary consumer/swap/incoming-attach journal access
    # and the current mapped-cell delete pending classifier.
    # 1.21: fixed current-owner reader and host exclusion for legacy detach's
    # full connector collector. Older object contracts cannot drop this state.
    VERSION = '1.21'
    MIN_VERSION = '1.21'
    fields = {
        'id': fields.UUIDField(),
        'instance_uuid': fields.UUIDField(),
        'project_id': fields.StringField(),
        'kind': fields.StringField(),
        'flow_version': fields.IntegerField(),
        'request': fields.Field(_JSONValue()),
        'request_hash': fields.StringField(),
        'admitted_host': fields.StringField(nullable=True),
        'admission_generation': fields.IntegerField(),
        'revision': fields.IntegerField(),
        'owner_generation': fields.IntegerField(),
        'owner_role': fields.StringField(nullable=True),
        'owner_id': fields.StringField(nullable=True),
        'owner_host': fields.StringField(nullable=True),
        'status': fields.StringField(),
        'handoff': fields.Field(_JSONValue(), nullable=True),
        'phases': fields.Field(_JSONValue()),
        'phase_results': fields.Field(_JSONValue()),
        'action_receipts': fields.Field(_JSONValue()),
        'reason_code': fields.StringField(nullable=True),
        'closed_at': fields.DateTimeField(nullable=True),
    }

    @base.remotable_classmethod
    def local_power_admit(cls, context, token_id, instance_uuid, project_id,
                          host, initial_owner, action, arguments):
        from nova.db.main import local_power
        return local_power.admit(context, token_id, instance_uuid, project_id,
                                 host, initial_owner, action, arguments)

    @base.remotable_classmethod
    def local_power_check(cls, context, token_id, revision, owner):
        from nova.db.main import local_power
        return local_power.check(context, token_id, revision, owner)

    @base.remotable_classmethod
    def local_power_prepare_source(cls, context, token_id, revision, owner,
                                   before, xmls, source_context):
        from nova.db.main import local_power
        return local_power.prepare_source(context, token_id, revision, owner,
                                          before, xmls, source_context)

    @base.remotable_classmethod
    def local_power_network_cache(cls, context, token_id, revision, owner,
                                  network):
        from nova.db.main import local_power
        return local_power.network_cache(context, token_id, revision, owner,
                                         network)

    @base.remotable_classmethod
    def local_power_prepare_guest(cls, context, token_id, revision, owner,
        plan):
        from nova.db.main import local_power
        return local_power.prepare_guest(context, token_id, revision, owner,
                                         plan)

    @base.remotable_classmethod
    def local_power_prepare_start(cls, context, token_id, revision, owner,
        plan):
        from nova.db.main import local_power
        return local_power.prepare_start(context, token_id, revision, owner,
            plan)

    @base.remotable_classmethod
    def local_power_connection(cls, context, token_id, revision, owner,
                               bdm_uuid, provenance):
        from nova.db.main import local_power
        return local_power.connection(context, token_id, revision, owner,
                                      bdm_uuid, provenance)

    @base.remotable_classmethod
    def local_power_finish_start(cls, context, token_id, revision, owner):
        from nova.db.main import local_power
        return local_power.finish_start(context, token_id, revision, owner)

    @base.remotable_classmethod
    def local_power_firmware_inputs(cls, context, token_id, owner):
        from nova.db.main import local_power
        return local_power.firmware_inputs(context, token_id, owner)

    @base.remotable_classmethod
    def local_power_guest_inputs(cls, context, token_id, revision, owner):
        from nova.db.main import local_power
        return local_power.guest_inputs(context, token_id, revision, owner)

    @base.remotable_classmethod
    def local_power_inputs_stop(cls, context, token_id, revision, owner):
        from nova.db.main import local_power
        return local_power.inputs_stop(context, token_id, revision, owner)

    @base.remotable_classmethod
    def local_power_prepare_stop(cls, context, token_id, revision, owner,
                                 plan):
        from nova.db.main import local_power
        return local_power.prepare_stop(
            context, token_id, revision, owner, plan)

    @base.remotable_classmethod
    def local_power_dispatch(cls, context, token_id, revision, owner,
                             phase, intent):
        from nova.db.main import local_power
        return local_power.dispatch(
            context, token_id, revision, owner, phase, intent)

    @base.remotable_classmethod
    def local_power_confirm(cls, context, token_id, revision, owner,
                            grant, result):
        from nova.db.main import local_power
        return local_power.confirm(
            context, token_id, revision, owner, grant, result)

    @base.remotable_classmethod
    def local_power_unknown(cls, context, token_id, revision, owner, grant):
        from nova.db.main import local_power
        return local_power.unknown(context, token_id, revision, owner, grant)

    @base.remotable_classmethod
    def local_power_finish_stop(cls, context, token_id, revision, owner):
        from nova.db.main import local_power
        return local_power.finish_stop(context, token_id, revision, owner)

    @base.remotable_classmethod
    def list_pvs_event_history(cls, context, instance_uuid, project_id,
                               limit=100, after_id=None):
        from nova.db.main import pvs_events
        return pvs_events.history(context, instance_uuid, project_id,
                                  limit=limit, after_id=after_id)

    @base.remotable_classmethod
    def list_pvs_events(cls, context, host):
        from nova.db.main import pvs_events
        return pvs_events.list_pending(context, host)

    @base.remotable_classmethod
    def pvs_event_binding(cls, context, instance_uuid, project_id, kind, tag):
        from nova.db.main import pvs_events
        return pvs_events.binding(
            context, instance_uuid, project_id, kind, tag)

    @base.remotable_classmethod
    def enqueue_pvs_event(cls, context, token_id, instance_uuid, project_id,
                          kind, request):
        from nova.db.main import pvs_events
        return pvs_events.enqueue(context, token_id, instance_uuid, project_id,
                                  kind, request)

    @base.remotable_classmethod
    def admit_pvs_event(cls, context, token_id, expected_revision, receiver,
                        cell_uuid):
        from nova.db.main import pvs_events
        return pvs_events.admit(context, token_id, expected_revision, receiver,
                                cell_uuid)

    @base.remotable_classmethod
    def require_pvs_contract(cls, context, version):
        if type(version) is not int or version not in (1, 2):
            raise exception.DeviceMutationUnsupported()
        return version

    @base.remotable_classmethod
    def pvs_boot_inputs(cls, context, instance_uuid, project_id, order,
                        version=1):
        from nova.db.main import pvs_mutation
        return pvs_mutation.boot_inputs(context, instance_uuid, project_id,
                                        order, version)

    @base.remotable_classmethod
    def pvs_share_references(cls, context, share_id, token_id, mapping_uuid):
        from nova.db.main import pvs_mutation
        return pvs_mutation.share_references(context, share_id, token_id,
                                             mapping_uuid)

    @base.remotable_classmethod
    def require_contract(cls, context, flow_version):
        # An old conductor lacks this method: reject before a claim or send.
        if flow_version != 2:
            raise exception.DeviceMutationUnsupported()
        return 2

    @base.remotable_classmethod
    def require_storage_contract(cls, context, version):
        if type(version) is not int or version not in (1, 2, 3):
            raise exception.DeviceMutationUnsupported()
        return version

    @base.remotable_classmethod
    def require_scoped_attach_contract(cls, context, version):
        # Fixed marker/selection/current writers and private realization args.
        # Existing storage version 1 peers never imply this capability.
        if type(version) is not int or version != 1:
            raise exception.DeviceMutationUnsupported()
        return 1

    @base.remotable_classmethod
    def require_volume_secret_contract(cls, context, version):
        if type(version) is not int or version != 1:
            raise exception.DeviceMutationUnsupported()
        return 1

    @base.remotable_classmethod
    def require_ordinary_nvme_contract(cls, context, host, version):
        from nova.db.main import ordinary_nvme_readiness
        return ordinary_nvme_readiness.require(context, host, version)

    @base.remotable_classmethod
    def ordinary_nvme_pending(cls, context, host, instance_uuid, captured_cell):
        from nova.db.main import ordinary_nvme_readiness
        return ordinary_nvme_readiness.pending(context, host, instance_uuid, captured_cell)

    @base.remotable_classmethod
    def ordinary_nvme_delete_pending(cls, context, instance_uuid, project_id, captured_cell):
        from nova.db.main import ordinary_nvme_delete
        return ordinary_nvme_delete.pending(context, instance_uuid, project_id, captured_cell)

    @base.remotable_classmethod
    def require_network_contract(cls, context, version):
        if type(version) is not int or version != 1:
            raise exception.DeviceMutationUnsupported()
        return version

    @base.remotable
    def hold_pvs_event(self, *, expected_revision, owner, reason_code):
        from nova.db.main import pvs_events
        self._from_db(self._context, self, pvs_events.hold(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, reason_code=reason_code))

    @base.remotable
    def complete_pvs_extension(
            self,
            *,
            expected_revision,
            owner,
            grant,
            result):
        from nova.db.main import pvs_events
        self._from_db(self._context, self, pvs_events.complete_extension(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, grant=grant, result=result))

    @base.remotable
    def complete_pvs_share(self, *, expected_revision, owner, grant, result):
        from nova.db.main import pvs_mutation
        self._from_db(self._context, self, pvs_mutation.complete_share(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, grant=grant, result=result))

    @base.remotable
    def write_network_pci(self, *, expected_revision, owner, grant, stage,
                          pci, before, after):
        from nova.db.main import network_mutation
        self._from_db(self._context, self, network_mutation.write_network_pci(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, grant=grant, stage=stage, pci=pci,
            before=before, after=after))

    @base.remotable
    def write_network_cache(self, *, expected_revision, owner, grant,
                            change, target):
        from nova.db.main import network_mutation
        self._from_db(self._context, self,
            network_mutation.write_network_cache(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, grant=grant, change=change, target=target))

    @base.remotable
    def write_network_vif(self, *, expected_revision, owner, grant,
        attachment):
        from nova.db.main import network_mutation
        self._from_db(self._context, self, network_mutation.write_network_vif(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, grant=grant, attachment=attachment))

    @base.remotable
    def write_network_metadata(self, *, expected_revision, owner, grant,
                               before, after):
        from nova.db.main import network_mutation
        self._from_db(self._context, self,
            network_mutation.write_network_metadata(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, grant=grant, before=before, after=after))

    @base.remotable
    def delete_network_vif(self, *, expected_revision, owner, grant,
                           attachment, verification):
        from nova.db.main import network_mutation
        self._from_db(self._context, self, network_mutation.delete_network_vif(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, grant=grant, attachment=attachment,
            verification=verification))

    @base.remotable
    def write_volume_detach_state(self, *, expected_revision, owner, grant,
                                  metadata_after):
        self._from_db(self._context, self, db.write_volume_detach_state(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, grant=grant, metadata_after=metadata_after))

    @base.remotable_classmethod
    def begin(cls, context, token_id, *, instance_uuid, project_id, kind,
              request, admitted_host, initial_owner):
        row, replay = db.begin(
            context, token_id, instance_uuid=instance_uuid,
            project_id=project_id, kind=kind, request=request,
            admitted_host=admitted_host, initial_owner=initial_owner)
        return cls._from_db(context, cls(context), row), replay

    @base.remotable_classmethod
    def get_event(cls, context, token_id, host):
        return db.get_event(context, token_id, host)

    @base.remotable_classmethod
    def require_legacy_unprotected(cls, context, instance_uuid):
        return db.require_legacy_unprotected(context, instance_uuid)

    @base.remotable
    def reconcile_confirmed(self, *, expected_revision, expected_owner,
                            action_key):
        self._from_db(self._context, self, db.reconcile_confirmed(
            self._context, self.id, expected_revision=expected_revision,
            expected_owner=expected_owner, action_key=action_key))

    @base.remotable_classmethod
    def get(cls, context, token_id, *, instance_uuid, project_id):
        return cls._from_db(context, cls(context), db.get(
            context, token_id, instance_uuid=instance_uuid,
            project_id=project_id))

    @base.remotable_classmethod
    def list_open(cls, context, *, instance_uuid, project_id, limit=100,
                  after_id=None):
        return [cls._from_db(context, cls(context), row)
                for row in db.list_open(
            context, instance_uuid=instance_uuid, project_id=project_id,
            limit=limit, after_id=after_id)]

    @base.remotable
    def handoff_owner(self, *, expected_revision, owner, next_role, next_host,
                next_step):
        self._from_db(self._context, self, db.handoff(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, next_role=next_role, next_host=next_host,
            next_step=next_step))

    @base.remotable
    def claim(self, *, expected_revision, handoff_generation, step, receiver):
        self._from_db(self._context, self, db.claim(
            self._context, self.id, expected_revision=expected_revision,
            handoff_generation=handoff_generation, step=step,
            receiver=receiver))

    @base.remotable
    def seal(self, *, expected_revision, owner, phase, intent):
        self._from_db(self._context, self, db.seal(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, phase=phase, intent=intent))

    @base.remotable
    def dispatch(self, *, expected_revision, owner, phase, intent_hash):
        row, grant = db.dispatch(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, phase=phase, intent_hash=intent_hash)
        self._from_db(self._context, self, row)
        return grant

    @base.remotable
    def confirm(self, *, expected_revision, owner, grant, result):
        self._from_db(self._context, self, db.confirm(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, grant=grant, result=result))

    @base.remotable
    def mark_unknown(self, *, expected_revision, owner, grant, reason_code):
        self._from_db(self._context, self, db.mark_unknown(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, grant=grant, reason_code=reason_code))

    @base.remotable
    def apply_local(self, *, expected_revision, owner, phase, intent):
        self._from_db(self._context, self, db.apply_local(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, phase=phase, intent=intent))

    @base.remotable
    def write_snapshot_connection(self, *, expected_revision, owner, grant,
                                  connection_info, verification, terminal,
                                  job):
        self._from_db(self._context, self, db.write_snapshot_connection(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, grant=grant, connection_info=connection_info,
            verification=verification, terminal=terminal, job=job))

    @base.remotable
    def write_volume_swap_state(self, *, expected_revision, owner, grant,
                                connection_info, volume_size, save_volume_id,
                                attachment_id, verification):
        self._from_db(self._context, self, db.write_volume_swap_state(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, grant=grant, connection_info=connection_info,
            volume_size=volume_size, save_volume_id=save_volume_id,
            attachment_id=attachment_id, verification=verification))

    @base.remotable
    def write_volume_attach_state(self, *, expected_revision, owner, grant,
                                  bdm_uuid, volume_id, attachment_id,
                                  connection_info, volume_size, discovery_connection_info=None,
                                  realized_connection_info=None):
        self._from_db(self._context, self, db.write_volume_attach_state(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, grant=grant, bdm_uuid=bdm_uuid, volume_id=volume_id,
            attachment_id=attachment_id, connection_info=connection_info,
            volume_size=volume_size, discovery_connection_info=discovery_connection_info,
            realized_connection_info=realized_connection_info))

    @base.remotable
    def write_volume_device_metadata(self, *, expected_revision, owner, grant,
                                     before, after):
        self._from_db(self._context, self, db.write_volume_device_metadata(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, grant=grant, before=before, after=after))

    @base.remotable
    def revoke_no_inflight(self, *, expected_revision, expected_owner,
                           action_key):
        self._from_db(self._context, self, db.revoke_no_inflight(
            self._context, self.id, expected_revision=expected_revision,
            expected_owner=expected_owner, action_key=action_key))

    @base.remotable
    def finish(self, *, expected_revision, owner, outcome, completion):
        self._from_db(self._context, self, db.finish(
            self._context, self.id, expected_revision=expected_revision,
            owner=owner, outcome=outcome, completion=completion))

    @base.remotable_classmethod
    def startup_admit(
        cls,
        context,
        token_id,
        instance_uuid,
        project_id,
        host,
        executor,
        action,
        enabled,
    ):
        from nova.db.main import startup

        return startup.admit(
            context,
            token_id,
            instance_uuid,
            project_id,
            host,
            executor,
            action,
            enabled,
        )

    @base.remotable_classmethod
    def unshelve_admit(cls, context, token_id, instance_uuid, project_id,
                       conductor_host, executor, source_cell_uuid, enabled):
        from nova.db.main import startup

        return startup.unshelve_admit(
            context, token_id, instance_uuid, project_id, conductor_host,
            executor, source_cell_uuid, enabled)

    @base.remotable_classmethod
    def target_delegate(cls, context, token_id, revision,
                        owner, target, bindings, connector):
        from nova.db.main import lun_target

        return lun_target.delegate(
            context, token_id, revision, owner, target, bindings, connector)

    @base.remotable_classmethod
    def target_claim(cls, context, token_id, revision, target, executor,
                     connector):
        from nova.db.main import lun_target

        return lun_target.claim(
            context, token_id, revision, target, executor, connector)

    @base.remotable_classmethod
    def target_check(cls, context, token_id, revision, owner):
        from nova.db.main import lun_target

        return lun_target.check(context, token_id, revision, owner)

    @base.remotable_classmethod
    def target_dispatch(cls, context, token_id,
                        revision, owner, phase, intent):
        from nova.db.main import lun_target

        return lun_target.dispatch(
            context, token_id, revision, owner, phase, intent)

    @base.remotable_classmethod
    def target_confirm(cls, context, token_id, revision, owner, grant, result):
        from nova.db.main import lun_target

        return lun_target.confirm(
            context, token_id, revision, owner, grant, result)

    @base.remotable_classmethod
    def target_unknown(cls, context, token_id, revision, owner, grant):
        from nova.db.main import lun_target

        return lun_target.unknown(context, token_id, revision, owner, grant)

    @base.remotable_classmethod
    def target_request(cls, context, token_id, revision, owner, proposal):
        from nova.db.main import startup

        return startup.target_request(
            context, token_id, revision, owner, proposal)

    @base.remotable_classmethod
    def startup_firmware_inputs(cls, context, token_id, owner):
        from nova.db.main import firmware
        return firmware.inputs(context, token_id, owner)

    @base.remotable_classmethod
    def startup_guest_inputs(cls, context, token_id, revision, owner):
        from nova.db.main import startup
        return startup.guest_inputs(context, token_id, revision, owner)

    @base.remotable_classmethod
    def startup_prepare_md_consumers(cls, context, token_id, revision, owner):
        from nova.db.main import startup
        return startup.prepare_md_consumers(context, token_id, revision, owner)

    @base.remotable_classmethod
    def startup_prepare_shares(cls, context, token_id, revision, owner, templates):
        from nova.db.main import startup
        return startup.prepare_shares(context, token_id, revision, owner, templates)

    @base.remotable_classmethod
    def startup_prepare_guest(cls, context, token_id, revision, owner, plan):
        from nova.db.main import startup
        return startup.prepare_guest(context, token_id, revision, owner, plan)

    @base.remotable_classmethod
    def startup_connection(cls, context, token_id, revision, owner, bdm_uuid,
                           provenance):
        from nova.db.main import startup

        return startup.connection(context, token_id, revision, owner, bdm_uuid,
                                  provenance)

    @base.remotable_classmethod
    def target_connection(cls, context, token_id, revision, owner, bdm_uuid,
                          provenance):
        from nova.db.main import lun_target

        return lun_target.connection(context, token_id, revision, owner,
                                     bdm_uuid, provenance)

    @base.remotable_classmethod
    def startup_check(cls, context, token_id, revision, owner):
        from nova.db.main import startup

        return startup.check(context, token_id, revision, owner)

    @base.remotable_classmethod
    def startup_dispatch(
        cls, context, token_id, revision, owner, phase, intent
    ):
        from nova.db.main import startup

        return startup.dispatch(
            context, token_id, revision, owner, phase, intent
        )

    @base.remotable_classmethod
    def startup_confirm(
        cls, context, token_id, revision, owner, grant, result
    ):
        from nova.db.main import startup

        return startup.confirm(
            context, token_id, revision, owner, grant, result
        )

    @base.remotable_classmethod
    def startup_unknown(cls, context, token_id, revision, owner, grant):
        from nova.db.main import startup

        return startup.unknown(context, token_id, revision, owner, grant)

    @base.remotable_classmethod
    def startup_finish(cls, context, token_id, revision, owner, metadata):
        from nova.db.main import startup

        return startup.finish(context, token_id, revision, owner, metadata)

    @base.remotable_classmethod
    def startup_mount_references(cls, context, host):
        from nova.db.main import startup

        return startup.mount_references(context, host)

    @base.remotable_classmethod
    def startup_mount_reservations(cls, context, host, captured_cell):
        from nova.db.main import share_reservations

        return share_reservations.read(context, host, captured_cell)

    @base.remotable_classmethod
    def ordinary_nvme_publish(cls, context, token, host, cell, executor, request, expected_binding=None):
        from nova.db.main import ordinary_nvme_legacy
        return ordinary_nvme_legacy.publish(context, token, host, cell, executor, request, expected_binding)

    @base.remotable_classmethod
    def ordinary_nvme_confirm(cls, context, token, host, cell, consumer, revision, owner, grant, output):
        from nova.db.main import ordinary_nvme_legacy
        return ordinary_nvme_legacy.confirm(context, token, host, cell, consumer, revision, owner, grant, output)

    @base.remotable_classmethod
    def ordinary_nvme_unknown(cls, context, token, host, cell, consumer, revision, owner, grant):
        from nova.db.main import ordinary_nvme_legacy
        return ordinary_nvme_legacy.unknown(context, token, host, cell, consumer, revision, owner, grant)

    @base.remotable_classmethod
    def ordinary_scoped_attach_seal(cls, context, token, host, cell, revision, owner, intent, expected):
        from nova.db.main import ordinary_scoped_attach
        return ordinary_scoped_attach.seal(context, token, host, cell, revision, owner, intent, expected)

    @base.remotable_classmethod
    def ordinary_scoped_attach_current(cls, context, token, host, cell, revision, owner, grant, expected):
        from nova.db.main import ordinary_scoped_attach
        return ordinary_scoped_attach.current(context, token, host, cell, revision, owner, grant, expected)

    @base.remotable_classmethod
    def ordinary_scoped_attach_selected(cls, context, token, host, cell, revision, owner, grant, expected, connection_info):
        from nova.db.main import ordinary_scoped_attach
        return ordinary_scoped_attach.selected(context, token, host, cell, revision, owner, grant, expected, connection_info)

    @base.remotable_classmethod
    def ordinary_frontend_detach_seal(cls, context, token, host, cell, revision, owner, intent):
        from nova.db.main import ordinary_frontend_detach
        return ordinary_frontend_detach.seal(context, token, host, cell, revision, owner, intent)

    @base.remotable_classmethod
    def ordinary_detach_connector_current(cls, context, token, host, cell, revision, owner, grant, expected):
        from nova.db.main import ordinary_frontend_detach
        return ordinary_frontend_detach.collector_current(context, token, host, cell, revision, owner, grant, expected)

    @base.remotable_classmethod
    def ordinary_swap_frontend(cls, context, host, cell, project, binding):
        from nova.db.main import ordinary_nvme_swap
        return ordinary_nvme_swap.frontend(context, host, cell, project, binding)

    @base.remotable_classmethod
    def ordinary_nvme_attach_publish(cls, context, token, host, cell, executor, request, before):
        from nova.db.main import ordinary_nvme_attach
        return ordinary_nvme_attach.publish(context, token, host, cell, executor, request, before)

    @base.remotable_classmethod
    def ordinary_nvme_attach_current(cls, context, token, host, cell, consumer, revision, owner, grant, expected):
        from nova.db.main import ordinary_nvme_attach
        return ordinary_nvme_attach.current(context, token, host, cell, consumer, revision, owner, grant, expected)

    @base.remotable_classmethod
    def ordinary_nvme_attach_stage(cls, context, token, host, cell, consumer, revision, owner, grant, before, connection_info, volume_size):
        from nova.db.main import ordinary_nvme_attach
        return ordinary_nvme_attach.stage(context, token, host, cell, consumer, revision, owner, grant, before, connection_info, volume_size)

    @base.remotable_classmethod
    def ordinary_nvme_attach_transition(cls, context, token, host, cell, consumer, revision, owner, grant, before, output):
        from nova.db.main import ordinary_nvme_attach
        return ordinary_nvme_attach.transition(context, token, host, cell, consumer, revision, owner, grant, before, output)

    @base.remotable_classmethod
    def ordinary_nvme_swap_publish(cls, context, token, host, cell, executor, request, before):
        from nova.db.main import ordinary_nvme_swap
        return ordinary_nvme_swap.publish(context, token, host, cell, executor, request, before)

    @base.remotable_classmethod
    def ordinary_nvme_swap_transition(cls, context, token, host, cell, consumer, revision, owner, grant, before, output):
        from nova.db.main import ordinary_nvme_swap
        return ordinary_nvme_swap.transition(context, token, host, cell, consumer, revision, owner, grant, before, output)

    @base.remotable_classmethod
    def ordinary_nvme_swap_save(cls, context, token, host, cell, consumer, revision, owner, grant, before, output, connection_info):
        from nova.db.main import ordinary_nvme_swap
        return ordinary_nvme_swap.save(context, token, host, cell, consumer, revision, owner, grant, before, output, connection_info)

    @base.remotable_classmethod
    def ordinary_md_reservations(cls, context, host, captured_cell):
        from nova.db.main import ordinary_md_reservations

        return ordinary_md_reservations.read(context, host, captured_cell)

    @base.remotable_classmethod
    def startup_protected(cls, context, instance_uuid):
        from nova.db.main import startup

        return startup.protected(context, instance_uuid)

    @base.remotable_classmethod
    def source_capture(
        cls, context, snapshot_id, parent_id, revision, owner, grant
    ):
        from nova.db.main import lun_source_cleanup

        return lun_source_cleanup.capture(
            context, snapshot_id, parent_id, revision, owner, grant
        )

    @base.remotable_classmethod
    def source_get(cls, context, token):
        from nova.db.main import lun_source_cleanup

        return lun_source_cleanup.get(context, token)

    @base.remotable_classmethod
    def source_find(cls, context, instance_uuid, host, migration_uuid=None):
        from nova.db.main import lun_source_cleanup

        return lun_source_cleanup.find(
            context, instance_uuid, host, migration_uuid
        )

    @base.remotable_classmethod
    def source_claim(cls, context, token, revision, identity, executor):
        from nova.db.main import lun_source_cleanup

        return lun_source_cleanup.claim(
            context, token, revision, identity, executor
        )

    @base.remotable_classmethod
    def source_dispatch(cls, context, token, revision, owner, phase):
        from nova.db.main import lun_source_cleanup

        return lun_source_cleanup.dispatch(
            context, token, revision, owner, phase
        )

    @base.remotable_classmethod
    def source_confirm(cls, context, token, revision, owner, grant, result):
        from nova.db.main import lun_source_cleanup

        return lun_source_cleanup.confirm(
            context, token, revision, owner, grant, result
        )

    @base.remotable_classmethod
    def source_unknown(cls, context, token, revision, owner, grant):
        from nova.db.main import lun_source_cleanup

        return lun_source_cleanup.unknown(
            context, token, revision, owner, grant
        )

    @base.remotable_classmethod
    def source_finish(cls, context, token, revision, owner):
        from nova.db.main import lun_source_cleanup

        return lun_source_cleanup.finish(context, token, revision, owner)

    @base.remotable_classmethod
    def adoption_snapshot(cls, context, instance_uuid, project_id):
        from nova.db.main import lun_adoption
        return lun_adoption.snapshot(context, instance_uuid, project_id)

    @base.remotable_classmethod
    def adoption_claim(cls, context, token_id, revision, host, executor):
        from nova.db.main import lun_adoption
        return lun_adoption.claim(context, token_id, revision, host, executor)

    @base.remotable_classmethod
    def adoption_check(cls, context, token_id, revision, owner):
        from nova.db.main import lun_adoption
        return lun_adoption.check(context, token_id, revision, owner)

    @base.remotable_classmethod
    def adoption_prepare(cls, context, token_id, revision, owner, candidate,
                         xmls, source_context):
        from nova.db.main import lun_adoption
        return lun_adoption.prepare(context, token_id, revision, owner,
                                    candidate, xmls, source_context)

    @base.remotable_classmethod
    def adoption_firmware_inputs(cls, context, token_id, owner):
        from nova.db.main import lun_adoption
        return lun_adoption.firmware_inputs(context, token_id, owner)

    @base.remotable_classmethod
    def adoption_commit(cls, context, token_id, revision, owner, candidate,
                        xmls=None, evidence=None):
        from nova.db.main import lun_adoption
        return lun_adoption.commit(context, token_id, revision, owner,
            candidate, xmls=xmls, evidence=evidence)

    @base.remotable_classmethod
    def adoption_dispose(cls, context, token_id, revision, owner, action_key):
        from nova.db.main import lun_adoption
        return lun_adoption.dispose(context, token_id, revision, owner,
                                    action_key)
