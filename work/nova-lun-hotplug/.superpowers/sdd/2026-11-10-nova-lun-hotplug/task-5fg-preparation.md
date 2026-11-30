# Task5f/5g preparation — concrete migration seams and authority

PREPARATION ONLY, 2026-11-12. Accepted base is
`e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`; storage5a2s has the sole active
source writer. Inspection used current local source and the required Task5,
5c and5b startup documents. Function names are durable navigation references;
line numbers below are hints from the moving workspace, not a frozen new API.
No source/test/dependency/index/HEAD changes, suites, commits, native/cloud/power
actions or child agents. Deliverables are only this ignored file and
`task-5f-brief.md`, `task-5g-brief.md` in this directory.

Approved [plan](../../../docs/superpowers/plans/2026-11-10-nova-lun-hotplug.md)
and [spec](../../../../../docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md)
remain authoritative. This is a bounded consumer integration map, not another
core coordinator/admission audit. Existing supported unmanaged and managed
success must remain possible. New-attach flag-off never bypasses migration,
identity or cleanup obligations on an already managed guest.

## Common selection order: controller decision is settled

The final section of task-5c-brief.md governs. Its companion still describes
older open alternatives; those are superseded. For ONE admitted managed VM,
reuse current scheduler filters/weighing/candidate queries and Selection
construction through a bounded internal candidate-only route. It returns exact
allocation_request/version, provider mappings and bounded same-cell alternates;
it performs no claim, source transfer or shared HostState/group consumption.
Do not invoke the legacy instance_uuids=None path. Require an explicit scheduler
wire capability; an old scheduler may not silently return an already-claimed
result or strip the distinction. Unmanaged selection semantics are unchanged.

Conductor resolves source cell authoritatively, restricts the request to that
cell, checks root trait plus exact host/node/provider/service/native compatibility
through5c, THEN transfers original allocations and claims destination through
existing Placement generation checks. Explicit/forced targets qualify directly
before these writes. A candidate is advisory, not a durable authorization.
Fresh qualification is required for EVERY alternate, direct receive and retry.
Do not treat no allocation_request as an automatic managed capability pass.

| Actual selection seam | Integration consequence |
| --- | --- |
| `conductor/tasks/migrate.py:MigrationTask._preallocate_migration` (~136) | Currently creates/reuses Migration then immediately calls `replace_allocation_with_migration`. Separate record/intent preparation from allocation transfer for managed moves. Migration DB creation is not permission for source effects. |
| `_execute` (~232), `_set_requested_destination_cell` (~166) | Networking replaces request-level parameters; retain/reapply trusted root requirement. Force source-cell restriction even when generic cross-cell move is allowed. Current `_execute` preallocates before `_schedule` and only then chooses CrossCellMigrationTask. Reject known foreign-cell host before preallocation and foreign candidate before any write. |
| `_schedule` (~341), `_reschedule` (~355) | Initial selector currently claims before returning; alternates explicitly `claim_resources` before returning. Stage and qualify before either claim. Retain mappings for PCI/network/resource claims. No-RP branch cannot bypass5c or invent an untracked claim. |
| `conductor/tasks/cross_cell_migrate.py:CrossCellMigrationTask._execute` (~815), snapshot resize task entrypoints | Add independent managed refusal before target DB setup, allocations, ports/storage/source work. Protect direct task/RPC entry, not just the original API selector. |
| `conductor/tasks/live_migrate.py:LiveMigrationTask._execute` (~81) | Calls `replace_allocation_with_migration` before both scheduled and forced checks. Delay transfer until qualified selection. Forced branch currently claims before `_check_requested_destination`. |
| `_check_requested_destination` (~303), `_call_livem_checks_on_host` (~369) | Current cell check follows compute live checks and `_bind_ports_on_destination`. Move managed source/destination cell check and5c qualification before these effects. Normal live checks may have claims/temporary resources; they are not5c's read-only native readiness. |
| `_find_destination` (~529) | Replace initial claiming selection only for managed admitted moves. Qualify before fill/provider PCI updates and `_call_livem_checks_on_host`. Existing failed-native-check allocation removal is compensation, not proof of zero effects. |
| `migrate.py:replace_allocation_with_migration`, `revert_allocation_for_migration`; `scheduler/utils.py:claim_resources`, `claim_resources_on_destination` | Preserve existing request mappings and consumer generations. Seal exact source/instance/migration consumer identities and expected allocation preimages/outcomes around moves/claims. Existing sharing-provider FIXME is not solved by this task; do not make broader Placement guarantees. |

Initial read-only target rejection must have zero source AND destination
allocation writes. Count actual PUT/DELETE/claim invocations, not final equality
after rollback. Qualification drift detected after an authorized prior claim is
a different boundary: retain exact prior effects and stop before the next one.
A claim conflict with definite outcome may enter supported fresh selection;
an ambiguous transfer/claim response cannot be repeated or "restored" blindly.
Likewise, a physical identity failure occurs after target storage preparation
and may be after Placement transfer/claim: promise zero source shutdown/live
transfer and target domain use, not zero prior storage/Placement effects.

## Common admitted move data and receipts

The following are REQUIRED typed inputs/results, not claims that these phase
names exist today. Use5a's same atomic instance task/admission exclusion and
reviewed5a2 repository/OVO dispatch/handoff/grant/settlement machinery. Extend
fixed migration kinds and purpose-specific local receipts after the final wire
contract is frozen; do not repurpose a volume-attach grant as migration authority
or route arbitrary ORM fields through `apply_local`.

| Protected item | Exact required content and permitted use |
| --- | --- |
| Move identity/input | Token/action key; instance/project UUID; Migration UUID and move kind; admission/task and owner/handoff generations; topology revision/hash; source and chosen destination host/node/cell/root-provider association; image/flavor proposal and old power/flavor state. Fresh primary-cell lookup is authoritative; RPC Instance, migration status or scheduler Selection alone is not. |
| Immutable source snapshot | Per BDM UUID/volume UUID/device semantics/attachment ID, protected CI and its hash, source connector identity and complete authorized transport/target-LUN set, saved nonempty allocation WWID; complete canonical machine/frontend/topology including ordinary devices and empty controllers. Original source VIF/provider references needed for cleanup/restore remain source-specific. Capture before target creation/rebinding, never after owner movement. |
| Target mapping preparation | Exact chosen target and migration phase plus source preimage; one Cinder attachment-create/update request identity and settled returned target attachment ID. Fresh Cinder read binds attachment to this instance+volume+target connector/device semantics. Seal target protocol and COMPLETE authorized target/LUN set and protected CI hash before connect. Source and target may differ legitimately; caller CI cannot authorize broadening. |
| Target native result | One invocation grant owns connect, nested workers and inspect; result binds target attachment/BDM, actual CI/device path, saved normalized WWID, inspected whole-device identity and complete transport authorization, topology revision and target generation. Result is immutable evidence; saved DISPATCHED/UNKNOWN is not a constructor for a new scope. |
| Target-ready output | Exact move/destination/owner/topology, per-LUN settled Cinder and native receipts, validated frontend/proposed image/flavor and source snapshot reference. Returned over versioned RPC as a protected reference; sender reloads authoritative result and rechecks readiness before source shutdown/migrate. A boolean, supplied XML or matching pathname is insufficient. |
| Local binding/handoff | Purpose-specific CAS validates old BDM identity/CI and saved topology/move phase; writes only the approved target/source attachment+CI and associated exact instance/migration fields. Distinguish temporary target binding from runtime host ownership. Concurrent stale save cannot overwrite newer binding. Every ordinary disk carried with the VM also keeps existing supported semantics and scopes. |
| Native lifecycle phase | Exact source/target role, domain identity, action, phase and generation under shared admission and retained invocation. Migration/power/define effects use the reviewed native contract, not the storage grant pretending to authorize domain actions. Source cleanup is a limited source-snapshot capability even after runtime owner moves to target; it grants no general old-owner write access. |
| Completion | Evidence for domain movement/creation or definite rollback; exact protected BDM/CI and topology state; task/owner transition; settled storage/remote/native requests and workers; separately retained cleanup obligations. A migration status string, process exit, job absence, XML absence, lease timeout, Cinder404 or path match cannot replace request settlement. |

Store connection secrets only where existing protected CI belongs; public
receipts, reasons, notifications and reports contain bounded IDs/digests, not
raw connectors/secrets. A lost attachment-create reply can mean an unknown
created target ID; retain the request identity, prohibit a second create and
require authoritative provider correlation. Never guess an attachment from an
unordered list or use source attachment simply because the target ID is absent.

Use the shared external `nova-` instance UUID lock for local capture→dispatch→
helper→verify ordering. No DB transaction spans locks, HTTP/RPC/native calls.
Do not hold a source process lock while synchronous target work needs the same
host lock (notably same-host resize); phased handoff and admission supply cross-
process exclusion. Retained scopes belong to one invocation and its registered
workers. Confirm/revert waiting and process restart retain DATA/guard authority,
not a live executable scope. An unsettled worker prevents later mutation and
owner transfer that would grant conflicting execution.

At RESIZED, preserve a protected confirmable move and immutable cleanup data;
matching explicit confirm/revert or existing automatic confirmation enters its
named decision under shared admission. It must not be blocked as an unrelated
new LUN action. Do not invent lease-expiry cancellation. Coordinate5e delete-
induced confirmation and5b startup without relaxing CAS or clearing unknown.

## Cold/resize: actual route and required inserted target preparation

| Current source path | Concrete insertion or protected behavior |
| --- | --- |
| `compute/api.py:resize` (~4218), `revert_resize` (~3961), `confirm_resize` (~4072) | Admit before state/RequestSpec/migration mutation and send exact move authority. Confirm currently mutates status to confirming and casts source; revert changes AZ/RequestSpec and later dispatches destination. Guard these as part of the matching move decision, not just manager helpers. |
| `compute/manager.py:prep_resize/_prep_resize` (~6232/~6118) | Destination stashes flavor/old_vm_state, updates PCI mapping, enters RT.resize_claim and immediately casts source `resize_instance`. Insert admitted target-storage preparation and ready-result checkpoint BEFORE this source cast;5c readiness precedes destination side effects. RT claim/instance saves need scoped receipts. |
| `resize_instance/_resize_instance` (~6585/~6600) | Source sets migration/task state, loads BDMs, calls `driver.migrate_disk_and_power_off`, terminates volume connections, starts network migration, writes host/node/compute_id/old_flavor and casts finish. Consume source snapshot plus current target-ready proof BEFORE driver call. No target identity discovery after stopping source. Wrapper currently reverts allocation on any exception: managed unknown must retain state instead. |
| `virt/libvirt/driver.py:migrate_disk_and_power_off` (~12501) | Remote dir setup precedes `power_off`, VIF unplug and `_disconnect_volume` source loop, then disk moves. Ensure target ready before entering this helper at all. Existing explicit cold-migration power semantics remain; unknown cannot trigger helper reexecution, disconnect retries or extra power actions. |
| `manager._terminate_volume_connections` (~6696) | New Cinder path creates reservation, deletes current attachment and replaces BDM ID. This is incompatible with a separately prepared managed target unless adapted: use recorded target ID, retire only original source attachment when authorized, and CAS rebind once. Legacy unmanaged terminate behavior stays unchanged. |
| `_finish_resize` (~6763), `_finish_resize_helper`; `_update_volume_attachments` / `_complete_volume_attachments` | Currently update target connector, refresh/save BDM CI and call finish_migration, then attachment_complete, migration finished and RESIZED. Consume already prepared target mapping; do not create/update/connect it again blindly. Refreshes that change identity require new scoped validation, not an unrestricted driver-BDM save. Finish must retain outstanding cleanup/unknown. |
| `driver.finish_migration` (~12678) | Image/disk/config work then `_get_guest_xml` and `_create_guest_with_network`; power_on preserves old STOPPED state. Shared5c builder must consume an already connected verified target without a second connect, validate actual current mapping/WWID before define/start, and preserve full layout. A prior ready response is not permanent permission if mapping has drifted. |
| `manager.confirm_resize/_confirm_resize` (~5253/~5351) | Source loads current instance (now target-owned), tears down source networks and calls driver.confirm_migration; finally deletes migration allocations and stashed flavor even after errors. For managed flow use limited original-source cleanup refs; do not let finally erase pending/unknown cleanup or newer move state. Domain movement may already be complete; retain target owner with cleanup debt. |
| `driver.confirm_migration` (~12884) → `_cleanup_resize` (~2025) | Source resize artifacts/domain cleanup. Preserve existing same-host logic and prove the named source artifact/domain is the retired one before removal. Do not pass target-bound storage data into destroy/cleanup. |
| `manager.revert_resize` (~5898) | Destination tears down networking, destroys target with current BDI, terminates connections and drops destination claim, then casts source finish_revert. Use protected TARGET snapshot, settled domain-I/O cessation and explicit rollback authority. Unknown destruction/storage request cannot lead to source launch. |
| `_finish_revert_resize` (~5959), `driver.finish_revert_migration` (~12827) | Restores flavor/host/node/allocations/network; updates source attachments and refreshes CI; restores source disks/snapshot and regenerates source XML. Use immutable original source frontend plus current authorized source attachment. Reconnect and verify saved WWID before source define/start. Source attachment already deleted during forward move needs new exact create/update result, never reuse its dead ID. |
| `_update_bdm_for_swap_to_finish_resize` (~5578) | Resize can legitimately add/remove/change swap BDM. Protect the exact precomputed supported topology delta and preserve all unrelated frontend identities. A changed CPU/memory or otherwise supported flavor must not be rejected just to avoid addressing this writer; reject genuinely incompatible machine/device proposals during5c preflight. |
| `_poll_unconfirmed_resizes` (~10798) and startup `_init_instance` | Periodic use_slave snapshots are hints, not authority for confirm/status writes. Revalidate matching primary move and fresh owner. Startup must not clear unfinished resize/task/guard or auto-revert unknown; consume5b's startup contract. |

Proposed cold sequence:

1. Admit; capture source snapshot; stage qualified candidate with zero external
   writes. Seal intended destination and approved topology/flavor delta.
2. Transfer/claim allocations using standard generation checks and journaled
   outcomes; destination revalidates5c contract. Create/update target attachment
   separately, read/seal target mapping, connect once, inspect saved WWID, record
   exact ready result. Source domain/BDM remains unchanged.
3. Source verifies still-current authority and target-ready state; execute its
   explicitly authorized cold shutdown/copy phase once. Prove source domain I/O
   stopped before source disconnection/deletion. Record precise source cleanup
   results and CAS target binding/handoff. Do not infer shutdown from host-down.
4. Finish target using prepared mapping and same topology; record domain outcome
   and confirmable move. A physical recheck immediately before definition catches
   drift after preparation. No duplicate connector helper needed for a valid
   retained connection; if reconnect is necessary it is a separately authorized
   settled phase and runs shared identity validation again.
5. Confirm cleans only source; revert first excludes target I/O then restores
   and qualifies source before its explicit restart. Preserve original STOPPED
   semantics. Independent new work stays excluded until the relevant result and
   uncertainty/cleanup obligations have a reviewed disposition.

Same-host resize is not multi-host live migration. Keep supported same-host
resize, with exact source/target roles and connector/session reference handling:
a source-role disconnect must not tear down a shared local path already serving
prepared target or a still-live source domain. If the qualified connector cannot
separate these roles, choose a narrowly supported same-host retention strategy
before dispatch; a blanket managed lifecycle rejection is not the deliverable.
This is a concrete implementation/qualification dependency, not permission to
invent native refcount guarantees.

## Live migration: actual route, XML, success and rollback

| Current source path | Concrete integration |
| --- | --- |
| `compute/api.py:live_migrate` (~5816); `manager.live_migration` (~9742) | Bind admission/migration authority before queuing. `_waiting_live_migrations` and Future are local queue bookkeeping, not durable cancellation/ownership proof. Queued late receiver claims exact generation once. |
| `manager._do_live_migration` (~9669) | Reads source_bdms before destination prepare and passes them through post/rollback partials. Persist the immutable source snapshot before target effects; closures remain convenience data and are verified against saved source authority. |
| `_do_pre_live_migration_from_source` (~9558), `_cleanup_pre_live_migration` (~9526) | Source waits for target RPC/VIF events. Timeout/exception currently calls rollback cleanup. Distinguish definite pre-effect refusal from ambiguous target activity; RPC/VIF timeout is not target settlement, and cannot delete/retry its attachments or release task. |
| `manager.pre_live_migration` (~9361) | Creates target attachments with connector, saves target IDs into shared BDM, refreshes CI, calls driver, saves driver BDMs, completes Cinder attachments. Every create/rebind/refresh/save/complete belongs to exact move receipts. Store target snapshot independently before canonical rebind. Preserve ordinary volumes alongside managed LUNs. |
| Same method exception branches (~9463–9490) | Inner catch calls driver_detach for all target BDMs; outer catch deletes target attachments and restores old IDs. Replace only managed admitted-path blanket compensation with phase-aware outcomes. Unknown cannot enter either cleanup. A definite failed pre-live phase may still perform supported authorized target cleanup using its immutable target refs. |
| `driver.pre_live_migration` (~11817) | Does directory/image setup then direct `_connect_volume` loop, VIF plugging, serial-port allocation and migrate_data.bdms construction.5c read-only readiness before first effect; actual binding verification/WWID immediately after each retained connect, before later VIF/domain/migration continuation. It bypasses full guest regeneration. |
| `driver._live_migration_operation` (~11142) | Prepares destination XML and may detach direct passthrough VIFs, then `guest.migrate`. Validate current destination-ready receipt and complete prospective frontend BEFORE those source effects, not only immediately before the final call. Bind the eventual submission to exact migration/action. |
| `virt/libvirt/migration.py:get_updated_guest_xml`, `_update_volume_xml` (~355) | Starts from source guest XML; destination BDMs are keyed by serial and backend config comes from `_get_volume_config`. Preserves address elements but can silently skip missing entries or collapse duplicate serial keys. Match every managed disk once against source topology and exact target verified result; preserve canonical layout/boot/IOMMU/aliases/controller PCI and reject drift before migration. Do not try to inspect target /dev paths on source. |
| `driver._live_migration` (~11577), `_live_migration_monitor` (~11403) | Operation runs in separate green thread while monitor calls post on JOB_COMPLETED and recover on FAILED/CANCELLED. Register/retain operation and monitor worker lifetimes under the reviewed native invocation contract. A monitor exception attempts existing live abort; do not reinterpret that attempt as settled cancellation or generic power permission. |
| `manager._post_live_migration` (~10039) | Activates target ports, then source driver/storage cleanup in finally; removes source VIFs/resources, dispatches target post and marks completed/deletes source allocation. Each step needs exact source/target phase authority. Current source Cinder exceptions are logged/suppressed in `_post_live_migration_remove_source_vol_connections`; managed completion must retain cleanup debt. |
| `_post_live_migration_update_host` (~10000) | On exception assumes guest is already at target and writes host/task fields. Preserve actual confirmed target ownership but require evidence for this exact native completion; stale callbacks cannot reset current host/task or reopen a previous move. Cleanup failure cannot manufacture rollback. |
| `post_live_migration_at_destination` (~10218), driver counterpart (~12148) | Obtains current BDI, defines persistent domain; finally applies migration_context, host and task changes even on driver error. Revalidate protected TARGET snapshot/WWID and complete topology before new definition. Persistent-config failure after running target is not absence of live I/O; record that state and keep target owner rather than destructive rollback. |
| `_rollback_live_migration` (~10371) | Restores allocations first, rolls back source networking, obtains current BDMs, removes remote connections, restores source BDMs, target cleanup, then clears task and marks failed. Gate BEFORE these mutations on a settled rollback outcome and target I/O exclusion. Error/timeout alone cannot authorize this path. |
| `_remove_remote_volume_connections` (~10320), `_rollback_volume_bdms` (~10335) | Remote cleanup by volume ID and current BDM risks following a later target; pass protected target receipt/identity instead. Delete exact target attachment once; source restore must CAS expected current target binding. Swallowed Cinder exceptions cannot become successful restore/completion. |
| `rollback_live_migration_at_destination` (~10548) | Existing code intentionally removes volumes from BDI because source BDMs have already been restored. Preserve this separation. Explicit target storage cleanup uses saved target refs before/independently of source restore, never current source BDI. |
| `live_migration_abort`, `live_migration_force_complete`, delayed post/recover and startup | Retain existing explicitly requested lifecycle semantics with matching move identity. Automatic recovery cannot power off either guest or infer exclusion from lease expiry.5b startup preserves unknown/native ownership and original source cleanup references. |

A successful same-VM live move intentionally has source+target storage overlap.
Validate attachments as two named roles of ONE admitted instance/migration; do
not require global unique attachment across these roles. Multi-VM attachments
are not authorized by this exception. Check each role's volume, instance, BDM,
connector, protocol and complete target/LUN set; saved canonical WWID is the
common physical identity. A changed target portal/LUN/path is acceptable only
when the protected target Cinder mapping authorizes it and the whole-device
inspector confirms the saved WWID. Subsets of currently present multipath paths
must retain full authorization for paths which may reappear.

Known settled native transfer followed by a failing cleanup/post step requires
target ownership plus retained pending work. Known settled failure/cancellation
before target I/O can use supported rollback and preserve live source. Ambiguous
migration submission/post-copy/job/monitor/worker state preserves exclusion and
requires the existing recovery/settlement contracts; neither source XML absence
nor target presence alone settles the submitted request. No automatic rerun of
live migration, attachment operations, shutdown, disconnect or allocation move.

## Minimum focused tests once source is released

Use existing `validation/run-unit.py` and actual API/repository/manager/driver
bodies with deterministic transport/native peers. Tests below were NOT run by
this preparation. Keep source/static and deployment qualification claims apart.

| Test location and concrete baseline | Added observable proof |
| --- | --- |
| `tests/unit/conductor/tasks/test_migrate.py:MigrationTaskTestCase`, `test_live_migrate.py:LiveMigrationTaskTestCase` | Candidate-only selection passes complete allocation requests/mappings with no HostState/group mutation; initial wrong cell/contract has zero placement writes. Supported direct/scheduled/alternate success, old scheduler refusal, no-RP alternate validation, definite claim conflict vs lost claim reply. Count source transfer separately. |
| `tests/unit/conductor/tasks/test_cross_cell_migrate.py`, request-filter/scheduler manager tests | Direct CrossCellMigrationTask managed refusal before target DB/claim/storage/port effects; trusted source-cell restriction survives network request replacement and serialization. Normal unmanaged selection unchanged. |
| `tests/unit/compute/test_compute_mgr.py`: `test_prep_resize_*`, `test_resize_instance_failure`, `test_finish_resize_failure`, `test_confirm_resize_driver_confirm_migration_fails`, `test_finish_revert_resize_network_calls_order` | Target WWID verification finishes before source cast/power; prepared connection reused once; second-LUN failure retains earlier connection. Cold success/confirm/revert with new target attachment/path, exact source cleanup and source revalidation. Unknown bypasses old finally/catch release. |
| `tests/unit/compute/test_compute.py`: `test_finish_resize_from_active/from_stopped`, `test_confirm_resize_*`, `test_finish_revert_resize_*`, `test_poll_unconfirmed_resizes` | Preserve active/stopped/same-host semantics and ordinary guests. Periodic/delete-induced confirmation uses current matching primary move. Flavor/swap admitted delta preserves all unrelated canonical devices and reverts exactly. |
| `test_compute_mgr.py`: `test_pre_live_migration_cinder_v3_api`, exception/deletion cases, `test_post_live_migration_cinder_v3_api`, `test_rollback_live_migration_cinder_v3_api` | Target/source IDs differ; role-local mapping verified; actual pre-live connect/CI-save/complete receipts; success cleans original source only; definite rollback restores source and cleans exact target once; unknown no driver_detach/delete/rebind. |
| `test_compute_mgr.py`: `test_post_live_migration_update_host`, destination unexpected-exception, remote-cleanup and source-volume helpers | Native success plus target-post/source-cleanup failure keeps correct target owner and cleanup debt; late previous migration success/rollback cannot clear newer task, overwrite BDM or delete newer allocations. Target cleanup never reads restored source BDM as authority. |
| `tests/unit/virt/libvirt/test_driver.py`: pre_live_migration, migrate_disk_and_power_off, finish_migration, finish_revert_migration, post_live_migration_at_destination and managed_guest families | Real connect loops invoke5c inspector; saved same WWID on changed path succeeds. Wrong/missing WWID, CI multipath_id disagreement, wrong protocol/target/LUN/attachment or non-whole device yields zero migration/domain use. Frontend errors before connect, flag-off, empty controllers and complete address/boot/IOMMU preservation. |
| `tests/unit/virt/libvirt/test_migration.py`: get_updated_guest_xml/_update_volume_xml families | Complete canonical output and exact destination identity receipt; duplicate/missing managed serial or backend drift fails before guest.migrate. Source does not inspect destination-local path. |
| `tests/unit/compute/test_rpcapi.py`, migration-data/Selection/InstanceDeviceMutation OVO tests, DB device-mutation concurrency tests | Exact scope survives wire; old receiver fails before send; no optional token fallback. Both LUN-vs-move admission orders, lost dispatch/handoff reply, duplicate callbacks, stale source generation and task CAS, distinct current/source/target snapshots, no DB transaction across I/O. |
| Libvirt migration monitor/native scope tests plus5b startup peers | Queued cancellation; retained worker after timeout; post-copy/abort uncertainty; completed worker with ambiguous provider response; startup and periodic callbacks retain guard/task/snapshots. Definite rollback works without any new power policy. |

## Completion and remaining qualification boundaries

No new scheduler decision is pending: bounded staged selection is chosen. Exact
OVO/RPC/service versions and fixed migration phases/local-write APIs must be
frozen against final reviewed5a2/5c; current ordinary storage1.2 and old compute
LUN6.6 are not declarations of this migration contract. A migration-ready result
must be added to the versioned contract; inventing an optional field silently
dropped by old peers is unacceptable. Drain/settle legacy queued work before
activation as already required by Task5.

The concrete remaining implementation choices are the minimal typed cold
preparation transport and persistent source/target receipt schema, native
migration/domain worker settlement integration, and qualified same-host storage
retention strategy. They must preserve the sequences above and reuse existing
primitives; none permits abandoning supported success. These are interface
closure dependencies for controller/implementer review, not user permission
questions or grounds for an additional generic workflow engine.

Runtime qualification must establish actual provider request correlation and
settlement, Cinder/SAN support for temporary same-VM source/target attachments,
connector cleanup isolation (including same-host), full libvirt/QEMU live and
post-copy outcomes and native WWID inspection. A mocked callback, locally
passing suite or published trait does not prove those contracts. HA fencing is
outside5f/5g: no etcd lease inference, new generic power action or source-down
assumption. Task6/5h remain responsible for their separate operational proofs.
