# Task5a2p — predecessor interface notes

Preparation only, 2026-11-12. Branch `feature/lun-hotplug`; observed HEAD
`0b6573d78499284f816de3592b16745663b0673a` is an INTERNAL network checkpoint.
Accepted storage base: `5f39d993aa560f8894eca7ee9eed28760ec0694a`, with scoped
approval in task-5a2s-rereview.md. Network source/report is changing under its
sole writer and has NOT passed independent review. Every network interface
below is provisional; freeze against its accepted final HEAD on explicit root
release. This file does not release implementation or accept network work.

Read task-5a2p-brief/preparation, parent brief PVS/event/receipt sections,
Task6 no-inflight evidence contract, existing adapter audit and predecessor
reports. Reused their inventory; no dependency rescan, suite, source/test/index/
HEAD change, native/cloud/power action or child agent. This ignored file is the
only write. No relevant memory-derived source fact is used here.

## Actual common interfaces to consume

* `device_mutation_repository`: `begin`, `get`, `list_open`, `handoff`, `claim`,
  `seal`, `dispatch`, `confirm`, `mark_unknown`, `apply_local`,
  `revoke_no_inflight`, `finish`. Ordinary mutations pass exact token UUID,
  expected revision, `device_mutation.owner(record)` and immutable grant where
  applicable. Compute goes through OVO/conductor, never direct SQL.
* Current `InstanceDeviceMutation` is **1.5/MIN1.5**. Storage support levels
  remain1/2/3; network independently negotiates `require_network_contract(1)`
  through repository `require_network`. There is no PVS/event support method.
  Add an explicit PVS capability and deliberate OVO version change after
  predecessor freeze; do not overload network/storage support or reinterpret
  existing flow1 records. Public service71/RPC6.7 selection remains final5a2.
* `_AttachInvocation(context, record, owner, grant)` supplies retained local
  `native_call/check_native`, sticky `mark_incomplete`, `worker`, `run_helper`,
  and creator-native-thread-only `_rpc/poll/confirm`. It is still attach-named
  with storage-specific save methods; the provisional `_NetworkInvocation`
  subclasses it and supplies a fixed phase and purpose-specific writers.
  PVS must use a finite purpose-specific subclass/extraction, not its BDM save
  as generic authority. Register workers before dispatch; marshal receipt RPC
  to the creating native thread; never hold its state lock across RPC/lazy OVO.
* Shared `mutation_native.OwnedHelper/OwnedHost` now account native calls;
  storage retains alias imports. This wraps calls, not completion semantics.
  It does not solve Manila asynchronous completion or privsep worker timeout.
* DB `instance_barrier` performs real Instance generation CAS. `_locked` then
  takes topology and open-token rows, checks owner/revision/state and active
  LUN. `_open` includes every unclosed row, not only `status='open'`.
  `_no_inflight` rejects DISPATCHED/UNKNOWN; no partial receipt permits replay.
* Correction to old preparation: generic `begin/_state` now permit active,
  paused, stopped, resized, soft-delete and shelved, with named storage
  exceptions. **ERROR is still absent.** Boot must explicitly retain
  ACTIVE/STOPPED; share allow STOPPED; share deny STOPPED/ERROR in both admission
  and receiver validation. Do not add ERROR to the generic state tuple.

## First RED slice after release: admission and atomic boot receipt

Keep it local and small; do not start native adapters to prove admission.

1. Execute actual `API.set_instance_boot_order` via real OVO/conductor/DB with
   committed independent sessions. First LUN wins: API replacement/reset and
   direct `InstanceBootDeviceList.replace/destroy` plus DB set/delete_all must
   change zero boot rows. Reverse order: hold boot admission immediately before
   its typed replacement and prove first LUN loses; finish then prove it can
   proceed. Current writers lack this barrier, producing meaningful RED.
2. Add actual shares controller first-write cases in the same producer slice:
   STOPPED create cannot create a mapping after losing LUN admission; delete
   cannot save DETACHING after losing. Reverse order holds share admission
   before those writes and excludes first LUN. Preserve ERROR delete. Assert
   real row counts/status and no Manila/cast effect, not mocked begin calls.
   The first GREEN may cover boot alone; share cases remain explicit pending
   producer work, never omitted from package scope.
3. Boot fixed request: version + ordered exact `(device_type, device_id)` list,
   including empty. Preserve existing type/duplicate/device/kernel/host checks.
   After admission capture authoritative BDM/VIF/image binding and old ordered
   row digest; recheck exact bindings under instance→topology→token locks.
   Remote support/read calls remain outside the DB transaction.
4. Add a typed local `boot_order_replace` phase through contract/repository/
   OVO/DB (name proposed). Extend the existing local-phase mechanism or a
   purpose-specific writer; never generic table/field upsert. Atomically write
   new boot rows and receipt containing exact saved UUIDs/indexes, expected old
   digest and authoritative `pending_power_cycle`. Seed row UUIDs once in
   sealed input or retain them in the first committed output. A committed
   response lost must return that exact receipt, not regenerate UUIDs.
   Current `apply_local` otherwise falls through to required `volume_id`;
   a named boot branch must precede that storage-only path.
5. GREEN acceptance: real API replacement and empty reset; ACTIVE true/STOPPED
   false; valid completed managed topology; stale owner/revision and changed
   attached binding refused; transaction rollback leaves neither rows nor
   receipt; committed reply loss is observed without rewriting. Direct old
   OVO/DB writers share a backstop and cannot impersonate typed authority.
   No libvirt/power call or fabricated current-domain/topology revision delta.

Initial existing suites to select by changed path: controller
`test_server_boot_order`, object `test_instance_boot_device`, DB boot cases,
real device-mutation integration, and shares controller admission cases.
Use existing bounded validation runner only after release; add no dependencies.

## Complete remaining package scope and concrete handoffs

**Shares and mount ownership.** Keep purpose-specific exact mapping-create,
status and delete receipts, no generic upsert resurrection. API success is
INACTIVE policy mapping/removal, not mounted filesystem. Reuse installed
SDK4.4.1 through invocation-owned admin request seam with mutation retry0,
reauth/redirect disabled; retain API2.82 locks/credentials/request-ID. Pin exact
returned access ID, active allow completion, and acknowledged exact deny plus
qualified final removal; bypass read cache. Tuple replacement, lost ID/reply,
pending202/error/timeout never authorize mapping deletion or cleanup.
Concrete unresolved qualification: exact Manila global-rule removal/backend
semantics and shared access-principal user scope, particularly cross-cell cephx
`nova`; no supplied PVS Manila server source proves them. This is not license
to refuse all ordinary shares. Qualify selected positive semantics explicitly.
Follow-up [Manila contract notes](task-5a2p-manila-contract-notes.md) establish
upstream global-row deletion ordering and disprove independent resource locks
as an atomic cross-cell reference mechanism; preserve their exact boundary.

Lifecycle mount/umount remains required: preserve shared mount manager locking,
generation and reference counts; exact export/fs type/target/instance/share;
single scoped umount attempt and no swallowed failure/directory cleanup after
uncertainty. A privsep timeout does not cancel the daemon worker. Concrete
handoff to Task5b: lifecycle-owned child scope and mapping status writers, plus
managed virtiofs frontend representation if required. No ordinary share token
may impersonate lifecycle authority, and no power-flow implementation here.

**Durable trusted events.** Add enqueue/admit over existing rows; neither exists
in current repository. WAITING has no effect authority, may persist during
active LUN, and precedes controller HTTP/direct-worker acknowledgment. Coalesce
only equivalent open resource/source events; no native event UUID exists in
inspected shape. Freeze admitted extension target; changed later size gets a
successor. Audit `_open`, `begin`, `_state`, `_locked`, `_invalidate`, `finish`
together: queued work cannot invalidate/block finishing the active LUN, claim
must exclude its own waiting row, and invalidated host A→B→A must not revive.
Current `guard_instance_write/_invalidate` is the retained invalidation seam,
not a generic admission-counter-as-host-epoch shortcut. Periodic admits WAITING
or observes receipts only; it cannot reconstruct/resend DISPATCHED/UNKNOWN.

**Deleted VIF consumer, provisional handoff.** Named current seams are
`network_adapters.detach_once/driver_for_interface`, `_NetworkInvocation`
`bind_detach/detach_config/record_removal/require_removal`, and repository
`delete_network_vif(...attachment, verification)`, `write_network_cache(
...change,target)`, `write_network_metadata(...before,after)` and
`write_network_pci(...stage,pci,before,after)`. Report chains are
`vif_deleted→cache_updated→pci_freed` for applicable PCI detach. These are
ordinary-detach contracts, NOT proof of an external-deleted-port branch.
After network acceptance bind exact cached VIF/native source/PCI/request/
Placement provenance and reuse primitives with a named no-Neutron-delete/
unbind branch. Missing port/cache or MAC alone cannot prove native absence;
unknown native removal retains cache/resources and bypasses old log-and-ignore.
No broad reread of the actively changing network implementation was performed.

**Volume extension.** Accepted storage adapters expose `iscsi_connector`,
`fc_connector`, `volume_encryptor`, `encryption_executor`, `volume_driver`, and
owned `driver_for_attach/detach/swap/snapshot`. No named `driver_for_extend`
or strict extension-size verifier was found in the bounded interface check.
`volume_driver` selects generic iSCSI/FC only. `_Executor` forces one command
attempt, but does not establish the prepared linuxscsi multipath resize outer
loop is single-attempt. Thus extension is required additional integration,
not already covered by storage acceptance or safe by aliasing attach factory.
Reuse scope/connector/encryptor primitives; qualify that reached loop, strict
source/size verification and a typed exact BDM-size writer. Preserve NFS/network
no-host-rescan, stopped no-live-resize and native/external encrypted size offset
success branches. `-1` skip is not completion. Managed `device='lun'` semantics
require explicit pre-effect qualification/disposition; no ordinary fallback.
Target/source/attachment identity cannot drift, and BDM size saves only after
settled native completion plus verified unchanged frontend.

No additional user mechanism decision is needed for the first slice. The only
start gate is root release after independent network acceptance. The named
Manila, lifecycle and external-deletion/extension contracts must be resolved
within their integration scope before claiming completion; they do not justify
dropping shares/events/mounts/extensions from this package. Final source report
will be task-5a2p-report.md. No cloud/hardware/HA or public rollout acceptance
follows from this preparation or future deterministic peers.
