:orphan:

PVS device mutation integration contract
=======================================

This internal contract covers future boot order, Manila access rules,
lifecycle-owned share mounts, and trusted deleted-interface/extended-volume
events. It does not enable the public LUN hotplug capability. Rollout must first
complete the receiver coverage and service/RPC selection gates. The private
``_pvs_mutation_transport`` selector is unset in normal service construction.
``InstanceDeviceMutation`` requires object version 1.6 and separately negotiates
``require_pvs_contract(context, 1)``; storage and network negotiation remain
independent.

Admission and observation
-------------------------

Boot policy replacement/reset and share mapping preparation acquire the instance
write barrier before their first local write. Each purpose-specific write and
its typed receipt commit together. Boot policy affects the next power cycle;
it does not change current domain XML or the completed LUN topology revision.
Share allow returns an INACTIVE mapping, and successful deny removes its exact
mapping. Neither operation mounts or hotplugs a filesystem.

Trusted ``network-vif-deleted`` and ``volume-extended`` notifications persist a
WAITING row before API success or direct worker acknowledgment. Equivalent
still-open notifications coalesce. Terminal records do not absorb a later
notification. A queued row has no owner or effect authority. It blocks a new
first-LUN admission, but does not invalidate or prevent completion of an
already-active LUN. Event admission ignores other WAITING rows and excludes
conflicting admitted/unclosed mutations. Host/cell/compute binding and exact
resource identity are rechecked; host ABA invalidates the original queue entry.

Before LUN topology exists, share access claims its share ID, extension claims
its volume ID, and deleted-interface work claims its port ID. These claims
exclude matching ordinary mutations in either admission order, including
UNKNOWN work. A volume swap claims both old and new volume IDs. A sealed
fixed-IP operation claims every candidate port; an unresolved network request
cannot establish disjointness. Independent devices can complete concurrently.
Boot-order replacement remains instance-wide because it validates the complete
attached-device set and atomically replaces the policy. Lifecycle stop and
persisted LUN topology also remain exclusive.

Unmanaged extension/deleted-interface consumers use the existing ``target_v1``
domain-and-target proofs and targeted NIC metadata merge. They take the instance
native lock only with persisted LUN topology; admission prevents first-LUN
creation while an ordinary row remains open. Managed proofs and native locking
remain exclusive.

Only the winning ``admit_pvs_event`` call can create a new live invocation.
``pvs_events.process_pending(compute, context)`` admits WAITING records and may
finish an already CONFIRMED receipt. It never resumes a DISPATCHED or UNKNOWN
helper. Polling, an absent device, or a zero local worker count cannot establish
remote settlement.

Administrative discovery uses the existing project/instance authorization:

* ``InstanceDeviceMutation.list_open(context, instance_uuid=..., project_id=...)``
  includes all unclosed rows, including WAITING and UNKNOWN, regardless of the
  execution filter used internally.
* ``InstanceDeviceMutation.list_pvs_event_history(context, instance_uuid,
  project_id, limit=100, after_id=None)`` returns a list including closed stale
  records. The limit must be an integer from 1 through 1000. Rows are ordered by
  UUID; continue using the last returned ID until an empty page. The marker must
  belong to that exact VM/project/event set. This is a bounded observation, not
  a transactionally stable snapshot; restart discovery to include concurrent
  inserts before an existing cursor.

The later nova-manage integration must display only safe summary fields: token
ID, instance/project, kind, status, reason, revision, owner generation/role/host,
phase state, and closure time. Do not print raw connection information, request
payloads, credentials, grants or access material. Event HTTP APIs do not return
mutation token IDs.

Unadmitted WAITING cancellation uses existing
``revoke_no_inflight(context, token_id, expected_revision=...,
expected_owner=..., action_key=...)``. Its expected owner is
``{role: None, id: None, generation: 0, host: None}``. Cancellation and admission
serialize on the same instance barrier, and the action receipt provides
lost-reply replay. An admitted pre-effect refusal uses its actual owner and
revision. DISPATCHED/UNKNOWN work retains the existing no-inflight prohibition;
there is no separate force or cancellation engine.

Manila access qualification
---------------------------

The invocation-owned SDK adapter pins the exact returned access-rule ID and
waits for that ID to become active. Mutations disable connection/status retries,
reauthentication replay and redirects at the actual request seam; polling
bypasses the SDK cache. Existing 2.82 visibility/deletion lock parameters and
``Lock by nova`` reason are retained. A lost create ID, replacement rule,
pending/error result or unknown deny leaves the mapping and journal held.
Known same-principal active/inactive users retain their rule. Pending/UNKNOWN
references cannot be counted as absent. Positive allow/reuse permits settled
mappings on other hosts: it does not remove their grants. Pending mappings and
historical DISPATCHED/UNKNOWN share effects still exclude possibly shared-rule
work, even if the originating VM later moves hosts. Last-rule deny remains
conservative about other-host mappings; this implementation does not infer
different-principal ownership from current cell placement. Any future narrowing
must retain the explicit deployment qualification and immutable effect evidence.

Positive final NFS deny requires an administrator declaration::

    [manila]
    share_access_nfs_scope = exclusive-host

The default is ``unqualified``. This declaration means the configured
``[DEFAULT] my_shared_fs_storage_ip`` is an exclusively host-owned Manila NFS
principal, with no other compute, cell or external user sharing its rule. It
must be qualified by the deployment operator; a cell-local reference list or
Manila resource lock does not prove it. The adapter binds the declaration to
``CONF.host``, instance host/node/compute ID, InstanceMapping and HostMapping
cell UUIDs, and the ComputeNode UUID. Tenant input cannot supply this qualifier.

Existing owning-compute/share serialization remains held through settlement,
and durable pending/UNKNOWN mappings are checked before the effect and final
receipt. Within this qualified scope the existing Manila 2.82
``unrestrict=True`` deny must return HTTP 202 and the exact rule must subsequently
return 404. The declaration does not settle an earlier remote worker or waive
these checks. The supplied tree contains no PVS Manila server fork, so server
and backend behavior must still be qualified for rollout. General cross-cell
CephX principal ``nova`` final-rule deletion is unqualified and held. Positive
CephFS allow/reuse, known-user retention and ordinary mount/unmount are retained;
there is no blanket shares prohibition or new credential policy.

Lifecycle share mounts
----------------------

The later lifecycle owners must call
``share_mount.prepare(driver, instance, mapping, action)`` before dispatch,
where action is ``mount`` or ``umount``. Persist the returned fixed child intent
and ``share_mount.resource_key(intent)`` with the parent grant before any I/O.
The resource key is exactly ``{host, mountpoint}``; the intent also binds the
mapping UUID, instance/share IDs, export, requested filesystem type and exact
old mapping projection. Do not put Ceph secrets in the journal.

Pass an explicit live child scope to
``ComputeManager._mount_share/_umount_share(..., mutation_scope=scope)``.
It provides immutable ``intent``, local ``check_native()``, registered
``worker()`` and ``mark_incomplete()``. The actual driver/filesystem/singleton
chain returns a fixed result containing outcome, exact observed mount,
resource and mapping/instance/share IDs. NFS negotiation accepts kernel types
nfs/nfs4 and pins the actual type; CephFS requires ceph. A last-user unmount
uses one privsep attempt and requires acknowledgment plus exact absence.
Uncertainty retains the reference and quarantines that resource, blocking both
scoped and legacy new users even if a late worker changes the mount table.
No directory cleanup follows uncertain work.

Before exposing a new mount-manager generation after process restart, startup
must restore retained evidence through
``mount.get_manager().restore_pending(intents, host)`` and restore the complete
current confirmed reference set through
``restore_owned([(intent, result), ...], host)``. Both require an inactive
manager. Pending evidence remains necessary even when the local mount looks
healthy or absent. Historical receipts alone are not the current reference set.
There is no timeout-based clearing operation. Failure to reconstruct the current
set must block use of affected mounts rather than treating an empty singleton
as proof of no users.

Task5b owns startup/background/restoration construction and guards; Task5e owns
user start/reboot/resume and local lifecycle execution. They must persist the
child result and invoke the internal
``nova.db.main.pvs_mutation.write_lifecycle_mount_status(context, instance,
intent, result)``
DB subwriter in the same parent receipt transaction, after the parent grant and
instance barrier have been checked and the full lifecycle state is proven.
Mount availability alone is not an ACTIVE mapping receipt. This subwriter has
no public RPC or standalone authority. This package supplies no new power flow.

Deleted NIC and volume extension
-------------------------------

Deleted-NIC execution uses the accepted native removal, VIF/cache/metadata,
PCI and Placement writers. The explicit already-deleted-port branch requires
retained exact provenance and does not fabricate Neutron unbind/delete ACKs.
An UNKNOWN native removal preserves local resource evidence.

Extension freezes the target size and exact BDM UUID/attachment/source identity,
observes current capacity at admission, and seals the unchanged frontend
baseline. The selected iSCSI/FC connector and LinuxSCSI bodies use owned
executors; the multipath resize seam calls the installed one-shot primitive,
not its timeout retry loop. The native control interface remains finite:
``storage_adapters.volume_driver(host, native_control, connection_info)``
requires no ordinary journal record. PVS uses the separate
``extension_volume_driver`` factory for NFS/RBD and the ordinary block protocols.
The actual state, worker accounting and owner-thread RPC remain in
``compute.device_mutation._AttachInvocation``; ``mutation_native`` shares only
the OwnedHelper/OwnedHost proxies.

Native LUKSv1 observes and validates payload offset. External LUKS2 pins the
existing crypt mapping before/after its one resize and validates decrypted
capacity before guest resize. Unsupported encryption is refused before host
extension. NFS/RBD perform no host rescan. Stopped guests perform no live
blockResize and must return the exact expected capacity. Skip/-1 and size
mismatch do not update BDM size. Only settled verified work commits the typed
BDM-size receipt; UNKNOWN work is never retried by the periodic observer.

The v1 adapter has not qualified managed ``device=lun`` extension semantics.
Such an event is held before native work with status ``needs_reconciliation``,
reason ``pvs_event_unsupported`` and no dispatched phase. Its real owner/revision
can use the existing no-effect revoke action after inspection. This is not a
claim that every libvirt/QEMU version cannot resize LUNs. Ordinary ``device=disk``
extension on completed managed topology is supported separately and preserves
that topology. Rollout and user documentation must retain this distinction.

Source tests qualify the pinned installed adapters and deterministic I/O seams;
they do not establish cloud, hardware, Manila-fork or live HA readiness.
