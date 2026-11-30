PVS LUN hotplug API
==================

PVS microversion 2.108 adds an asynchronous managed LUN mode to existing server
volume attachment requests. It is an extension of this fork. Operators must
enable the feature on compatible computes and explicitly allow Cinder volume
type UUIDs. It remains disabled by default; local unit tests do not establish
native, SAN or production HA readiness.

Attach and detach
-----------------

Send the usual authenticated compute request with
``OpenStack-API-Version: compute 2.108`` and a UUID ``Idempotency-Key``::

   POST /servers/{server_id}/os-volume_attachments
   {
     "volumeAttachment": {
       "volumeId": "<volume UUID>",
       "device_type": "lun",
       "disk_bus": "scsi",
       "delete_on_termination": false
     }
   }

Omitted ``disk_bus`` and ``delete_on_termination`` normalize to ``scsi`` and
false. A non-null device must match ``/dev/sd[a-z]+``; physical acceptance still
requires the compute driver to preserve the requested name. Non-null tags,
other buses and delete-on-termination true are rejected. Existing disk/CD-ROM
semantics remain unchanged, including the absence of a new bus option.

New admission requires the owning live server, its attachment policy, ACTIVE
state, an unlocked server for non-admin callers, owning compute readiness and
capacity, and an eligible volume owned by the server's project. Both attached
references and reserved/attaching Cinder attachments are checked before journal
creation. The executor repeats its fresh checks before effects.

POST returns 200 with the usual ``volumeAttachment`` body (``device`` can be
null until compute reservation). Detach uses
``DELETE /servers/{server_id}/os-volume_attachments/{volume_id}``, with no new
body, and returns 202 with an empty body. Both responses include::

   OpenStack-Volume-Hotplug-Operation-ID: <operation UUID>
   Location: <compute endpoint>/servers/<server UUID>/os-volume_hotplug_operations/<operation UUID>
   Idempotency-Key: <normalized UUID>

These codes mean durable acceptance, not physical completion. A transport
failure after admission leaves the operation and guard intact. The client must
keep one key for one action, including retries. An omitted key is generated and
returned, but a client-generated key also survives a lost first HTTP response.
Authorized exact retries return the original operation before mutable status,
configuration or task-state checks, including after detach removes the BDM.
Changed requests using the same scoped key return 409; changing to a legacy
disk request cannot reuse an existing LUN key. Replay does not redispatch the
executor. A pending operation whose original dispatch was lost requires
explicit administrative handling; it is not evidence of a physical failure.

Managed LUN DELETE follows the durable topology even with older microversions
and while new admission is disabled. Decreasing the attach limit does not
prevent detach. Root-volume detach, unadopted LUN detach, LUN replacement/swap
and updates setting delete-on-termination true are rejected before effects.

Saved operation status
----------------------

Poll the Location resource using microversion 2.108. GET reads saved journal
state only; it never refreshes native state, retries effects or performs
recovery. The response has this explicit shape::

   {"volumeHotplugOperation": {
     "id": "<operation UUID>",
     "volume_id": "<volume UUID>",
     "kind": "attach",
     "status": "pending",
     "phase": null,
     "reason_code": null,
     "revision": 0,
     "created_at": "<ISO timestamp>",
     "updated_at": null
   }}

Statuses are ``pending``, ``running``, ``succeeded``, ``failed`` and
``needs_reconciliation``. Only succeeded is successful completion. Failure,
reconciliation required, and client timeout are distinct non-success outcomes;
a timeout alone does not prove a native effect stopped. Safe reason codes are
``attach_rejected``, ``detach_rejected``, ``attach_uncertain`` and
``detach_uncertain``; unsupported internal codes are omitted as null. No
protected connection information, device XML, host paths or journal payloads
are returned.

Attachment GET/list at 2.108 add ``disk_bus`` and ``latest_operation`` (this
same safe object, or null). The existing 2.107 ``device_type`` field remains.
These attachment reads retain ordinary attachment visibility. If operation
history policy denies access, ``latest_operation`` is null and the journal is
not queried, including for soft-deleted/deleted servers and customized live
history policies.

Live-server reads require project reader/admin policy and exact server,
project and operation ownership. Soft-deleted/deleted servers and archived
instance mappings use the separate admin-only
``os_compute_api:os-volume-hotplug:show_deleted`` policy. Admin history performs
a read-only cell search; incomplete or ambiguous searches return 503, not 404.
An unavailable live operation journal also returns 503 with a fixed message.
Ordinary server visibility rules are unchanged.

Rollout contract and ordinary device management
----------------------------------------------

Keep both ``[compute] device_mutation_enabled`` and ``enable_lun_hotplug`` false
until the complete startup, lifecycle, migration, recovery and HA integration
and deployment qualification have been accepted. The source contract described
here does not establish Linux/QEMU, SAN, fencing or production readiness.

The persistent ``device_mutation_enabled`` gate selects typed ordinary device
routing on API and compute services. Before enabling it, upgrade **all** API,
conductor and compute writers and drain or settle work queued before the
upgrade. A newer service version cannot supply receipt authority for an old
queued request. The current contract uses compute service version 71, RPC 6.7
and ``InstanceDeviceMutation`` 1.7, with no downgrade that drops a token.
Qualification also checks the installed selected adapter versions/signatures
and supported backends. First LUN admission requires the local API gate and
compute qualification of storage, network and PVS contracts.

Keep the device gate enabled while operations or managed topology remain.
``enable_lun_hotplug`` controls only **new** LUN attachment. Turning it off keeps
typed ordinary work, saved observations and supported detach/disposition
available. If the device gate is accidentally turned off, retained typed
receivers keep their protected contract and untracked entries refuse before
effects when topology or an unclosed token exists. This is not a downgrade or
an automatic cleanup procedure. All compute containers on one host must share
the configured ``oslo_concurrency.lock_path`` storage.

Ordinary volume/CD-ROM reserve is synchronous; final attach/detach is
asynchronous. NIC attach returns its VIF synchronously, while NIC detach,
fixed-IP mutations, swap, snapshots and share access use fixed asynchronous
steps. Messages carry an instance, internal token, handoff generation and fixed
step. Receivers load their protected arguments from the journal. Trusted PVS
events have durable WAITING records; a wake message grants no effect authority.
WAITING blocks admission of a new first LUN, but cannot invalidate an already
active LUN or stop its owner from finishing. Independent unmanaged operations
continue to use exact resource exclusion.

For ordinary operation discovery and safe disposition, use the existing
privileged management environment with access to the explicitly selected cell::

   nova-manage device_mutation list --cell-uuid CELL_UUID \
       --instance-uuid INSTANCE_UUID --project-id PROJECT_ID --limit 100
   nova-manage device_mutation show --cell-uuid CELL_UUID \
       --instance-uuid INSTANCE_UUID --project-id PROJECT_ID \
       --token-uuid TOKEN_UUID

The bounded limit is 1 through 1000. Continue a page with ``--after-id`` using
the returned ``next_after_id``; the cursor must belong to the same instance and
project. ``list --events`` includes closed trusted-event history. The normal
list includes unclosed WAITING and revoked records. Output contains only saved
identity, kind, status, revision, owner, phase states and safe reason codes;
it omits connection information, device XML, plans and native results.

Copy the revision and complete owner object from ``show`` and generate one UUID
action key for each administrative decision::

   nova-manage device_mutation cancel --cell-uuid CELL_UUID \
       --instance-uuid INSTANCE_UUID --project-id PROJECT_ID \
       --token-uuid TOKEN_UUID --expected-revision REVISION \
       --expected-owner '{"role":null,"id":null,"generation":0,"host":null}' \
       --action-key ACTION_UUID

The example owner is for an unadmitted event; use the actual saved owner for
other records. On a lost reply, repeat the **same** revision, owner and key.
Do not replace them with the post-action owner. A stale revision, changed owner,
wrong cell/project or changed input under the same key is refused.

``cancel`` closes only supported never-effectful work, including ownerless
WAITING events. Confirmed allocations produce a retained revoked record;
resources and exclusion remain until explicit owned cleanup is implemented and
granted. ``reconcile`` takes the same arguments and can finalize only a complete
confirmed receipt chain with its typed invariant, or acknowledge an already
finished exact chain after a lost reply. Neither command retries native work,
releases DISPATCHED/UNKNOWN effects, or treats matching observations as proof
that a delayed operation stopped. They never power, pause or reboot a guest.

Successful commands return exit code 0. Codes 2, 3, 4 and 5 respectively mean
conflict, missing cell, missing record and forbidden access; code 1 means the
lookup could not be completed. Error output is bounded and excludes raw
exception details. These commands manage ordinary internal device receipts.
The separate packaged Keystone client and planned LUN HTTP recovery actions
remain a distinct recovery integration requirement; no ordinary HTTP token API
is introduced here.

Explicit legacy LUN adoption (PVS2.108)
--------------------------------------

An administrator can accept already connected legacy ``device_type=lun``
volumes before their first managed operation. Adoption observes the running,
persistent guest and existing protected Cinder/BDM bindings. It does not
connect storage, change domain XML, rewrite aliases/addresses/BDM mode, or
change power state. Every eligible LUN on the instance is accepted together;
root LUNs may be recorded but remain forbidden to detach.

The separate administrator-only resources are::

   GET  /servers/{server_id}/os-volume_lun_adoptions/preview
   POST /servers/{server_id}/os-volume_lun_adoptions
   GET  /servers/{server_id}/os-volume_lun_adoptions/{adoption_id}

The policies are ``os_compute_api:os-volume-lun-adoptions:preview``, ``:accept``
and ``:show``. Preview returns ``lunAdoptionPreview`` with version 1, eligibility
and fixed reason codes, safe volume/SCSI addresses and controller occupant
counts, ``inventory_digest`` and ``expected_revision``. An ineligible inventory
has no accept-capable digest. ``volume_type_ineligible`` identifies a volume
outside the configured admission allowlist; ``inventory_ineligible`` covers
unsupported or contradictory frontend/storage evidence. Unavailable peer reads
return 503 rather than an empty eligible inventory. Host paths, WWIDs, XML and
connection/connector data are never public response fields.

Acceptance requires one UUID ``Idempotency-Key`` header and exactly::

   {"lunAdoption": {
     "version": 1,
     "inventory_digest": "sha256:<64 lowercase hexadecimal digits>",
     "expected_revision": null
   }}

``null`` asserts absence of a topology, whereas integer 0 asserts an existing
revision-0 topology. Preview is not a reservation. Acceptance reserves the
instance through the shared durable device authority, recollects the inventory
and compares its digest before publishing the entire topology and terminal
receipt atomically. It returns 202 with ``OpenStack-LUN-Adoption-ID``, the
normalized key and a ``Location`` under the adoption resource. That response
means durable admission, not completed publication. Poll Location for
``lunAdoption``: ``id``, ``instance_uuid``, ``status``, ``reason_code`` and
``topology_revision``. Status only reads the saved receipt.

Keep the same digest, revision and key after transport uncertainty. Exact
reauthorized replay returns the same adoption identity, including after a later
detach changes the topology; replay never redispatches or refreshes inventory.
Changed input under a reused key returns 409. A lost initial compute dispatch
leaves an open reservation. The internal current-owner read-only disposal
barrier can revoke that reservation and prevent a late worker from publishing;
public recovery integration remains Task6 work. Disposal does not settle or
release any unrelated mutating helper.

Supported evidence requires an ACTIVE, running persistent x86_64 KVM guest,
canonical i440fx/q35 machine and fully addressed frontend; existing virtio-scsi
controllers; one current BDM and one attached Cinder attachment per LUN;
in-use, nonencrypted, non-multiattach FC/iSCSI volumes; whole SCSI or verified
multipath devices; and ``delete_on_termination=false``. Missing attachment IDs,
partitions, ambiguous target maps, contradictory bindings and frontend drift
are refused. No source/configuration is repaired to make it eligible.

Topology schema 2 adds explicit adopted selectors. Controller identity records
``type=scsi``, index, model, PCI coordinates and multifunction semantics;
allocation identity records target device, exact SCSI tuple, BDM/volume binding
and verified WWID. Optional real user aliases are retained. Generated runtime
aliases are observations of one invocation and never durable authority.
Schema-1 managed UUID aliases retain their strict matching semantics. Restore,
pre-live preparation and first detach consume the same adopted identities.
All other devices and occupied controller slots remain preserved.

Disabling ``enable_lun_hotplug`` does not disable preview, acceptance, managed
detach or restore. Adoption grants no new-attach permission and allocates no
slot. The shared device-mutation rollout gate and qualified backend contracts
remain necessary. New adopted volumes must satisfy the configured volume type
allowlist; subsequent managed detach/restore remain possible if it changes.

The unreleased wire requires compute service 74 / RPC 6.10,
``InstanceDeviceMutation`` 1.11 and ``InstanceLunTopology`` 1.1. Destination
qualification also requires service 74 / RPC 6.10; old objects/receivers refuse
rather than dropping adopted identity. Scheduler RPC remains 4.6. Mixed-version
partial activation is unsupported. External Cinder administrators and untracked
libvirt writers are outside Nova's transaction; fresh detach/restore binding
and identity checks remain mandatory. Unit evidence does not qualify hardware,
Linux/QEMU/SAN execution, firmware, backend isolation or operational HA.

Accepted legacy topology also records a versioned current boot descriptor:
OS boot order, supported loader and file-NVRAM configuration, firmware options,
and actual per-device boot order associated with the protected frontend and BDM.
Firmware paths remain internal. Preview and acceptance never read or modify
NVRAM contents. Unsupported boot forms refuse adoption; schema1 does not acquire
boot guarantees retroactively.

Same-host regeneration preserves the accepted current order and exact firmware
configuration. Desired PVS boot policy remains separate: applying a different
future order needs the lifecycle producer's protected transition. Destination
compatibility checks remain read-only. An accepted source-host firmware path is
not destination resource ownership: current target use refuses when no qualified
local binding exists. Migration producers must add a protected relocation and
ownership receipt before using destination firmware or NVRAM resources; this
source change does not qualify migration of those resources.
