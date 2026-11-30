# Task5b — managed startup and bypass integration brief

> For agentic workers: execute this bounded unit only after the controller
> releases reviewed5a1/5a2 source ownership; follow the existing execution and
> independent review arrangement. This preparation does not release source.

## Current source release (2026-11-13)

Final5a2z is independently accepted through
`3907da947711f514b7fd375f9e8aba90bad868f7`, after full review and the permanent
FC loss-regression targeted re-review. This is the exact5b implementation base.
The fresh prepared `lun_startup_executor` is now sole source/test writer for
the entire bounded5b scope. Implement, validate, self-review and commit locally;
no child agents, dependency installs/changes, native/cloud/power actions,
push/merge or force-tracked SDD artifacts. Reports/logs remain ignored.

Read `task-5b-wire-handoff.md`, your existing `task-5b-interface-notes.md` and
the root dispositions below. Read accepted PVS mount/reference handoff in
`task-5a2z-pvs-handoff.md`. Reuse the completed preparation/startup notes; no
repeat broad source audit. First RED is the prepared actual early metadata
writer plus manager startup/resume under retained ownership, using the correct
DISPATCHED process-exit fixture and separate UNKNOWN cancellation evidence.
Complete the full startup/bypass/source-cleanup consumer matrix, not an
initial guard-only checkpoint. Full report `task-5b-report.md` must give exact
commands/results, interfaces/versions, route matrix, source-ref producer
handoffs, warnings and deferred integration limits. Independent full review is
required before acceptance. These current paragraphs supersede older
preparation-only restrictions in companion files.

**Goal:** Preserve unresolved ownership through startup and alternate callers,
while allowing normal same-owner startup for completed managed topology.
**Architecture:** Reuse5a admission, owner/grant receipts and descriptor finish;
add narrowly named startup/bypass consumers. Source cleanup consumes protected
source references; migration/HA units produce those references before handoff.
**Spec:** task-5-brief.md, task-5-preparation.md (5b), task-5b-startup-notes.md,
task-5a1-brief.md, task-5a2-brief.md. See task-5b-preparation.md for evidence.
**Stack:** Existing Nova cell DB/OVO/conductor, compute manager, libvirt topology.

## Global constraints and ownership

- Task5b now owns source within this brief; focused tests and local commits are
  authorized. No dependencies, native/remote actions or children.
- Rebase decisions on reviewed5a1/5a2 APIs and accepted package reports. Earlier
  preparation proposals do not override concrete accepted3907da9 interfaces.
- No compute SQL fallback; use normal OVO/conductor indirection. Fresh primary
  cell state is authority; object snapshots, replica reads and local UUID locks
  alone cannot authorize an effect. Reuse the host-shared external UUID lock
  used by `nova/compute/lun_hotplug.py`, with the same namespace/order.
- No transaction spans native I/O. Admission joins the instance CAS barrier;
  effect permission is a one-use grant under exact token/owner/generation/revision.
  A mere guard check followed by an ordinary instance.save/native call is unsafe.
- Keep feature-disabled read/restore/detach/protection support. No blanket
  managed-VM lifecycle rejection, no new autostart policy and no recovery power.
- 5a2 owns actual ordinary disk/CD-ROM/NIC routes and their minimal atomic
  descriptor completion hook.5b consumes/tests it; do not build a second finish.
- 5e owns full local lifecycle/delete execution;5f/5g/5h own migration/HA producer
  hooks and positive transfer scenarios.5c owns regenerated storage identity.
  These dependencies remain mandatory before activation, not silently waived.
- Confirmed HA target is Masakari -> Ironic with etcd coordination. Consume
  generation-bound coordinator/exclusion evidence in later5h/Task6 interfaces;
  keep durable cell DB receipts authoritative for VM operations. Lost etcd lease
  does not settle an already dispatched native/storage request.5b implements no
  new coordinator, fencing boolean or recovery power call.

## Exact source and test targets

| File | Bounded responsibility |
| --- | --- |
| `nova/compute/manager.py` | `init_host`, `_init_instance`, `_resume_guests_state`, `_destroy_evacuated_instances`; startup error/reset helpers and periodic/event paths listed below. Guard before their first effect, including indirect helpers. |
| `nova/virt/libvirt/driver.py` | `_register_all_undefined_instance_details`, `_register_undefined_instance_details`; consume startup authority before default hardware metadata inference/save. Receiving resume/delete/cleanup boundaries use the owning action, not a manufactured bypass. |
| `nova/compute/device_mutation_contract.py`, `device_mutation_repository.py`; `nova/db/main/device_mutation.py`; `nova/objects/device_mutation.py` | Add only fixed startup/local-cleanup kinds or purpose-specific methods required by real5b consumers; exact task/metadata/source-reference validators, receipts and serialization. Reuse reviewed5a implementation. |
| `nova/virt/libvirt/lun_topology.py` | Reuse strict snapshot/restore/descriptor validation; only a demonstrated missing shared pure primitive merits change. Never weaken unchanged-device matching. |
| `nova/tests/unit/compute/test_lun_startup.py` (new) | Real DB + manager startup/bypass, receipts, stale ownership and both admission orders; planned test names below. |
| `nova/tests/unit/compute/test_compute_mgr.py`, `test_compute.py` | Existing startup, events, reclaim, sync, pending cleanup and unmanaged regressions. |
| `nova/tests/unit/virt/libvirt/test_driver.py`, `test_lun_topology.py` | Early metadata guard, same-owner canonical topology regeneration and descriptor sequence. |
| `nova/tests/unit/db/main/test_device_mutation.py`, `nova/tests/unit/objects/test_device_mutation.py`, `nova/tests/unit/compute/test_device_mutation_conductor.py` | Only new named authority/local-writer/source-cleanup interfaces and round trips. |

Any API backstop gap found in `nova/compute/api.py` (force-delete/reset-state or
direct lifecycle entry) returns to its named5a/5e owner with an actual caller/test;
do not silently expand5b into implementing every lifecycle workflow.

## Startup decision and early metadata boundary

Classify from one coherent admission decision, not independent unprotected
`get_topology` plus `list_open` reads:

1. Named absence of managed topology and no protected managed work: preserve
   baseline observation-only startup. On contract-capable hosts, effectful
   unmanaged startup joins existing task/admission serialization or a sparse
   startup receipt BEFORE its first metadata/layout/native effect, even before
   the first LUN exists. That reservation excludes first LUN admission until
   the startup action is accounted for; if LUN admission wins, startup cannot
   proceed on its earlier absence check. Preserve5a's unmanaged compatibility
   and concurrency, without fleet-wide serialization or new power prohibitions.
2. Completed topology, current authoritative host equals this host, no active
   LUN/open managed mutation: admit the specific normal startup action and
   continue existing policy under its receipt. Preserve canonical machine,
   controllers, all addresses and current BDM/attachment identity. A running
   guest is not gratuitously restarted; configured host-boot resume still works.
3. Active/unknown LUN, open/needs_reconciliation/revoked managed mutation,
   unresolved handoff/grant or conflicting trusted waiting event: preserve
   owner, task, topology and evidence. Do not retry delete/reboot, reset live
   migration, revert resize, clear task state, mount/plug or autostart. Observe
   saved receipts; Task6 owns uncertain-operation disposition, never auto power.
4. Moved owner or stale generation: no source startup or target-state rewrite.
   Source-only cleanup uses the separate protected authority below.
5. DB/OVO failure, malformed topology or ambiguous absence: explicit safe
   refusal for this instance; never fall back to unmanaged/native legacy paths.

`driver.init_host` runs before manager instance initialization. Guard at the
metadata writer itself, including its direct callers; guarding only manager
`_init_instance` is too late. For a completed managed instance, keep accepted
canonical hardware data; derive any necessary missing value only from validated
saved/native evidence under ownership. Never replace it with today's defaults.
Unknown/moved-owner instances do not enter inference/save. Unrelated host CPU,
mdev and ordinary metadata behavior is outside this change.

## Alternate entry coverage

- `_error_out_instances_whose_build_was_interrupted`, `_check_instance_build_time`,
  `_reset_live_migration`, `_complete_partial_deletion`, `_complete_deletion`:
  retained managed work is not failed/cleared because of timeout or missing row.
- `_reclaim_queued_deletes`: use authorized ordinary delete admission; calling
  `_delete_instance` directly is not authority. Receipt replay cannot delete twice.
- `_cleanup_running_deleted_instances`: preserve noop/log observations; shutdown/
  reap requires the applicable retained deletion/source authority before power,
  event clearing, volume or domain cleanup. Deleted DB state is not I/O cessation.
- `_run_pending_deletes`, `_cleanup_incomplete_migrations`: protect files, lingering
  resources and migration/cleaned metadata before writes; never complete a
  migration merely because one cleanup call returned or its exception was logged.
- `_sync_instance_power_state` / `_stop_unexpected_shutdown_instance`: permit
  observation-only power cache updates; stop/force_stop/delete obtain lifecycle
  admission. `handle_lifecycle_event` destination-port activation additionally
  requires the owning migration token; passing power-sync checks is insufficient.
- `_poll_rescued_instances`, `_poll_shelved_instances`, `_poll_unconfirmed_resizes`:
  guarded lifecycle producers/receivers; no timer-induced task reset, unrescue,
  offload, confirm or migration status overwrite under unresolved ownership.
- `_poll_rebooting_instances` is a generic driver boundary; libvirt currently
  implements it as `pass`, so do not invent a libvirt reboot side effect.
- `power_update` is a separate external-event task/native boundary. It needs
  current authority and no unsafe decorator cleanup. Its libvirt implementation
  is inherited unsupported behavior; preserve that behavior instead of adding
  a new power capability.5a2 retains VIF-deleted/volume-extended event ownership.

## Source-only cleanup interface, not migration orchestration

The consumer must load an immutable protected snapshot bound to instance/project,
migration/action identity, source host/node/executor generation, topology revision,
original BDM UUID/volume/attachment IDs and connection/connector identity, plus
exact local domain/resource references used by cleanup. Keep credentials/CI out
of status/log output. Validate target handoff and source cleanup authority using
the exact retained action, not current target BDI or a freshly invented snapshot.
Snapshot contents and cleanup receipt must survive BDM/instance deletion where
the consumer runs afterward. No generic `ignore_guard` or deleted-row override.

5b defines/consumes the read/claim/confirm contract and tests with protected
fixtures.5f cold resize,5g live migration and5h evacuation persist it BEFORE
ownership/BDM rewrite and complete end-to-end producers.5e supplies retained
post-delete cleanup references. Missing historical snapshot means a precise
blocked cleanup reason, zero target disconnect/delete/state change, and no
success marker. Even a valid snapshot does not prove old-source I/O exclusion
or settlement of a dispatched remote storage call; require the separate agreed
evidence. Recovery never calls fence(), power-off or an ad-hoc libvirt destroy.

## Tests-first execution after release

- [ ] Add `test_unknown_startup_preserves_task_and_receipts`: parameterize LUN
  UNKNOWN/DISPATCHED and ordinary unresolved grants/handoffs; assert zero retry,
  metadata inference/save, mount, VIF plug, domain power, storage cleanup and
  reset. Include fresh owner different from supplied stale Instance.host.
- [ ] Add `test_completed_same_owner_startup_continues`: running and configured
  stopped-on-host-boot cases execute applicable normal branch with real admitted
  ownership; canonical XML/addresses survive, new-attach flag false also works.
- [ ] Add `test_startup_admission_races_lun_in_both_orders`: independent real DB
  sessions + deterministic barriers; losing caller has zero native effects and
  no task/token leak. Include initially unmanaged/no-topology startup versus
  FIRST LUN admission: startup wins and remains reserved across paused native
  work, or LUN wins and prevents legacy plug/resume despite an earlier absence
  read. Verify unmanaged concurrency and observation-only behavior remain valid.
  Assert no transaction at native peer entry.
- [ ] Add `test_early_metadata_writer_obeys_managed_ownership`: invoke actual
  driver host init ordering and direct writer; completed same-owner accepted
  data retained, unresolved/moved owner never defaults/saves; unmanaged works.
- [ ] Add parameterized `test_periodic_and_event_bypass_requires_owner`: cover
  each effectful route above and alternate direct helper caller. Successful
  completed-topology admission and observation-only/unmanaged controls are
  required, not only expected exceptions. Deleted-row tests retain journal rows.
- [ ] Add `test_source_cleanup_uses_original_references`: different source/target
  BDM/attachment/CI, valid source generation cleans only source once; stale or
  missing snapshot blocks; failures/UNKNOWN leave cleanup unfinished. Target
  task/topology/attachment and target allocations stay untouched. Positive
  producer-to-consumer migration/HA tests remain5f/g/h acceptance dependencies.
- [ ] Add `test_ordinary_descriptor_finish_then_startup`: real5a2 disk/CD-ROM/NIC
  attach/detach and swap-identity outcomes finish atomically, then strict restore
  succeeds without moving unaffected devices. Unknown partial outcome, stale
  topology revision and drift never release guard or rewrite saved layout.
- [ ] Run focused RED then GREEN via existing `validation/run-unit.py`; retain
  commands, exit/count/skip logs. Select named existing startup/periodic/libvirt
  regressions plus changed DB/OVO contract tests; no full suite by default.
- [ ] Independent review checks every bypass and positive normal-start case;
  report which5c/e/f/g/h integration gates still remain before feature activation.

Review focus: exception paths/decorators clearing a newer task; readonly cache
saves accidentally blocked; early writer defaults drifting saved machine;
post-delete references lost with instance row; old-source cleanup borrowing
destination attachments. Each has an explicit test obligation above.

## PVS share mount child handoff

Consume the accepted Task5a2p report's exact manager/driver/shared mount-manager
child intent, result and mapping-status interfaces. PVS supplies the real helper
under explicit lifecycle authority; this task must construct/pass its actual
durable owner for its startup/restoration or user-lifecycle routes. No fake
ordinary token and no silent fallback to unowned mounts. Shared pending/UNKNOWN
last-user umount must exclude new/reused references even if the path still looks
mounted; preserve the retained remote lifetime and singleton generation/state.

Mount restart handoff: the fixed child contract must expose exact resource key,
intent and pending outcome for the owning lifecycle journal before dispatch.
An in-process uncertain singleton entry alone does not survive restart. Task5b
must reconstruct/refuse affected mount reuse from retained lifecycle evidence;
an empty new singleton or ismount is not settlement. PVS tests its local exclusion
and supplies this concrete interface; actual lifecycle journal construction stays
with5b/5e, without a new PVS workflow or global reference coordinator.

## Root disposition of bounded readiness (2026-11-13)

Read `task-5b-interface-notes.md` once after final5a2z is accepted. Its first
real DB/libvirt/manager RED and named source checks are ready; no broad repeat
audit is needed. Its three handoffs are implementation dependencies, not a new
question for the user:

1. Root will supply accepted5a2z versions, native control, receiver guard and
   completion fixtures before source release. Consume the existing descriptor
   finish; do not introduce a second completion mechanism.
   The older readiness suggestion to raise KeyboardInterrupt as process death
   is superseded: final5a2z handles in-process cancellation with best-effort
   UNKNOWN. Consume its accepted real child-process exit/file-backed journal
   test for retained DISPATCHED evidence; cancellation and abrupt process death
   are separate cases. Do not restore a misleading cancellation assertion.
2. Task5b owns the fixed purpose-specific startup classify/admit/local-writer
   contracts and durable startup child receipt. Choose their exact names/schema
   against accepted journal code during implementation and report them for5e.
   This is already authorized by the task, not a missing product decision.
   Enumerate CURRENT confirmed mount users and retained pending/UNKNOWN intents
   from durable lifecycle evidence, under the appropriate host/cell scope.
   Historical confirmed mounts whose later unmount completed are not current.
   Reconstruction must precede libvirt `_set_host_enabled → host_up`, including
   reconnect ordering; a hook only before manager `_init_instance` is too late.
   Existing pending singleton entries never become settlement proof on reuse.
3. Task5b owns the fixed protected source-cleanup envelope and typed consumer
   methods already described above. Freeze immutable original-source references
   before target/host ownership changes; later5e/f/g/h own actual producers and
   positive end-to-end transfers. Bind source/action/migration/generation,
   topology and BDM/attachment/connector/CI/local-resource identities. Retained
   cleanup authority cannot mutate target state or be reconstructed from current
   BDI. Missing evidence or conflicting local-resource use refuses cleanup;
   the same LUN WWID on an independently qualified different target host is
   expected for migration and is not by itself a local-use conflict. Report
   the precise interface and producer obligations, with no generic arbitrary
   native plan.

These ownership decisions do not release source before accepted5a2z and do not
complete the later lifecycle/migration/HA integration. No new coordinator or
power policy is authorized.

Task boundary clarification for the periodic/event matrix:5b must implement
actual positive startup metadata/restore/mount behavior and the fixed protected
source-cleanup consumer. For effects whose full lifecycle/migration body is
explicitly assigned5e/f/g/h,5b owns coherent classification/admission and the
protected producer/receiver boundary, including positive completed-topology
admission tests. That admission test is not proof of the deferred native body.
Record exact downstream owner/consumer obligations; do not claim completion of
those operations or replace their mandatory positive behavior with a permanent
blanket refusal. Full producer-to-effect positives are required in the assigned
later task before feature activation. No user decision is missing here.

## Additional root dispositions during implementation

For a managed existing domain, implement the bounded canonical restore/start
under a genuine startup grant. The legacy stopped-host-boot `_hard_reboot`
destroy/recreate/reconnect body is not thereby owned. Require fresh attachment
binding, nonempty saved WWID, and exact connection/CI receipts before start;
preserve full frontend and ordinary-device addresses and original power
eligibility. Do not autostart a user-STOPPED guest or unpause a PAUSED guest.
Missing-domain/generalized regeneration remains mandatory5c integration using
the real startup owner and typed CI writer supplied by5b, not an unowned fallback.

The source-cleanup consumer must exclude racing new local use, not merely check
existing users once. Reuse retained source snapshot rows at the existing LUN and
ordinary admission boundaries, with deterministic cross-instance lock order and
durable exclusion beyond transaction commit. Never hold a DB transaction over
native I/O. Unknown/undiscovered WWID cannot establish disjointness. Preserve
independently qualified different-target-host overlap and proven-disjoint work.
Cover both admission orders, UNKNOWN/stale owner behavior, and native effect
counts using real DB sessions. Report exact identity scope and remaining later
producer obligations. No new global coordinator is authorized.

Source-file locality is a named downstream evidence gap, detailed in
`task-5-source-files-handoff.md`. Path/st_dev/fstype and legacy probe False/None
cannot alone authorize deletion.5b must positively implement original inactive
domain/original-CI cleanup and refuse directory deletion without protected
evidence, preserving an unfinished status.5e/f/g/h must supply the actual
producer evidence and positive safe file-cleanup integration before full feature
acceptance. This boundary must be explicit in the report, not represented as
complete migration cleanup or a permanent refusal for every nonempty directory.
