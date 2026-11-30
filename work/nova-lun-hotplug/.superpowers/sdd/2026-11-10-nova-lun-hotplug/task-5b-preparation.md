# Task5b preparation — startup and alternate native callers

Status: PREPARATION ONLY. Accepted HEAD verified as
`8a95a09af24097c5139bfbf14fdf9798cec7e272`;5a1 owns uncommitted source.
Only task-5b-brief.md and this report were written. No source/test changes,
suites, dependencies, children, commits or native/remote actions. No test or
runtime acceptance is claimed. Source line references below are this working
tree's manager/libvirt baseline, not a claim that5a1 interfaces are final.

Read task-5-brief.md, task-5-preparation.md and task-5b-startup-notes.md first.
Reused their init_host/_init_instance/_resume_guests_state/evacuated-source
audit without rereading whole bodies. Read5a briefs/current report only for
ownership and receipt interfaces; did not repeat the dependency adapter audit.
The current task-5a1-report.md still says PREPARATION at64a5151; reviewed5a1/5a2
handoff must replace that evidence before implementation. A lightweight prior
memory check reinforced startup receipt/reclaim invariants; no old test counts
or old placement-rule implementation were used as this branch's proof.

## Concrete findings beyond the existing startup notes

| Source (all `nova/` paths) | Finding and5b obligation |
| --- | --- |
| `compute/manager.py:1703-1760` `_error_out_instances_whose_build_was_interrupted` | Separate init_host tail can set ERROR and clear task for BUILDING instances selected by Placement allocations. Include skipped managed UUIDs as handled and enforce durable authority; allocation presence is not startup recovery permission. |
| `compute/manager.py:1953-1968` `_check_instance_build_time` | Timeout sets ERROR through helper even without task-state clearing. Guard the protected vm_state write; timeout is not a terminal receipt. |
| `compute/manager.py:11258-11281` `_reclaim_queued_deletes` | Replica-selected SOFT_DELETED/task=None rows go straight to `_delete_instance`; acquire ordinary delete ownership before effect. |
| `compute/manager.py:11449-11525` `_cleanup_running_deleted_instances` | `shutdown` calls driver.power_off; `reap` clears events then shuts down/cleans volumes. Preserve noop/log; effectful branches need retained action/source authority before all side effects. |
| `compute/manager.py:11941-11967` `_run_pending_deletes` | Deletes instance files, then increments clean_attempts/sets cleaned. Guard first file effect and commit named completion; `deleted=True` does not bypass ownership. |
| `compute/manager.py:11971-12022` `_cleanup_incomplete_migrations` | Deletes files and lingering resources on non-current host using mutated current Instance, then marks migration failed. Protected original source/resource generation is needed, independently of current host mismatch. |
| `compute/manager.py:11121-11254`, `:11083-11118` power sync | Refresh/task=None check minimizes but does not eliminate races. Cache power_state is observational; stop/force_stop/delete are lifecycle admissions. `shutdown_terminate` reaches delete. |
| `compute/manager.py:1373-1454` `handle_lifecycle_event` | Migration POSTCOPY/MIGRATION_COMPLETED branch invokes Neutron migrate_instance_start after the separate power-sync branch. It can activate target port bindings; owning migration token is required even when power sync returned. |
| `compute/manager.py:10752-10766` `_poll_rescued_instances` | Timer calls compute API unrescue. Require lifecycle admission at real API/receiver; timer alone does not permit unresolved recovery. |
| `compute/manager.py:10854-10888` `_poll_shelved_instances` | Saves SHELVING_OFFLOADING then directly calls manager offload. Shared barrier and receipt must precede task save/any offload work. |
| `compute/manager.py:10770-10850` `_poll_unconfirmed_resizes` | Auto-confirm goes through API, but migration-error saves happen earlier on state/missing-instance branches. Preserve unresolved ownership and migration evidence before those writes too. |
| `compute/manager.py:10733-10748`; `virt/libvirt/driver.py:4732-4733` | Generic poll dispatch exists; libvirt poll is `pass`. Classify as alternate boundary, not a current libvirt power bug. |
| `compute/manager.py:11761-11835` `power_update` | Separate local task CAS then driver call inside ordinary UUID lock and reset decorator. Guard the task/native boundary; do not invent libvirt support (inherits base unsupported method). |
| `virt/libvirt/driver.py:980-1015` | Named question: does guarding `_init_instance` protect direct metadata-writer callers? No: host-loop calls `_register_undefined_instance_details` directly; exception handling currently logs/continues. Guard writer entry, not only outer loop. |
| `virt/libvirt/lun_topology.py:390-457` | Restore demands canonical machine and preserved device identity/model/shape before restoring addresses. Completion must update exact changed descriptors; weakening this check conceals stale topology. |

## Bounded ownership contract

Use reviewed5a `begin/get/list_open`, handoff/claim, seal/dispatch/confirm,
apply_local/finish through repository/OVO. Current working-tree names are useful
orientation only. A coherent transactional classify-and-admit operation is needed
for managed startup; sequential unprotected reads are not permission. Add fixed
startup actions with narrow expected task/metadata transitions when5a's kind
allowlist lacks them. Do not use a synthetic ordinary device attach token or
general callback executor to smuggle lifecycle authority.

Reuse external per-instance host lock from `compute/lun_hotplug.py:159` plus
DB admission barrier. Local lock cannot exclude API workers/other computes;
DB task state alone cannot exclude already granted native I/O. Preserve exact
owner host, role/id/generation, row revision, task expectation and topology
revision at each authorization boundary. Check-only guards and DB rejection
after a native call are insufficient.

The same first-admission race exists before managed topology is created:
unmanaged startup checks absence, first LUN commits, then legacy plug/resume
mutates the domain. Observation-only unmanaged startup stays baseline, but
effectful startup on contract-capable hosts must join existing task/admission
serialization or a sparse startup receipt before its first effect. Keep that
reservation through accounted completion so first LUN admission cannot overtake
in-flight startup. Preserve existing unmanaged concurrency/compatibility; this
does not impose fleet-wide serialization. Required real DB tests start with NO
topology and exercise both orders using separate sessions and paused effects:
startup wins and excludes first LUN; first LUN wins and excludes stale startup.
Also prove observation-only startup and permitted unmanaged concurrency work.

Completed managed topology on this same current owner is a positive normal
startup case: existing configured host-boot resume/VIF handling must continue
with accepted canonical topology and action receipt. Feature-disabled new
attach does not disable it. Active LUN/uncertain ordinary work is a different
case: retain task/owner/topology unchanged and report the operation needing
disposition. An open receipt is not eligible for baseline retry even when the
native XML currently looks desired. Lost confirmation is settled from its saved
receipt; no DISPATCHED/UNKNOWN native replay. Observational saves stay possible.

Early managed metadata must retain accepted hardware settings. A guarded
same-owner completion may fill a value only from validated saved/native data;
today's defaults are not authority to change a managed machine. This is
independent of the DB backstop5a1 was already asked to supply. Avoid changes to
unrelated host CPU validation/mdev startup policy.

## Source cleanup and deleted-row gap to settle explicitly

`_destroy_evacuated_instances` currently passes current BDI to driver.destroy
(see startup notes). A moved owner may have replaced its attachment/CI with
destination values. Never use that BDI for source disconnect/delete, nor take
a new snapshot after handoff. The required protected snapshot binds source
host/node/generation, migration/action, original resource references and expected
topology revision; purpose-specific cleanup claim/confirm binds the same data.
Native cleanup must verify applicable source I/O cessation and use its own
one-use grant. Failed/unknown cleanup does not mark migration complete, drop
guard/history, remove target allocations or rewrite target state.

5b owns the consuming boundary and source-only fixture tests.5f/g/h own capturing
the snapshot before transfer and producing valid cleanup authority, with actual
confirm/revert/rollback/evacuation tests. This is an interface requirement, not
permission to implement migration orchestration now.5e owns post-delete retained
resource/deletion receipts. `_run_pending_deletes` and running-deleted cleanup
need them after generic instance destruction;5a begin normally targets a live
instance. Specify a retained-deletion cleanup authority rather than weakening
that live-instance predicate or using a universal admin bypass.

Missing snapshot/exclusion/settlement returns a narrow blocked reason. It does
not justify disabling all completed-topology startup, migration or evacuation.
Heartbeat, historical migration status or cached Ironic power fields cannot
authorize UNKNOWN takeover. No recovery-driven fence/power operation is added.
Existing libvirt autostart outside Nova and already-running source I/O remain
native qualification/exclusion responsibilities, not solved by a Python guard.

User confirmed the target ecosystem: Masakari -> Ironic plus etcd coordination.
Read-only targeted verification of the supplied
`/Users/dmitry/Desktop/debug/consul-ha-investigation/masakari-pvs_1.0.1/masakari/powerops/coordination.py`
finds pinned Tooz etcd3gw lock validation, distributed/linearizable requirements
and owner-UUID compare transaction (lines28-31,42-79). This is source evidence,
not deployment proof. Later5h/Task6 may consume that existing coordination
boundary; it does not replace cell DB operation receipts or establish remote
native settlement after lease loss. No new coordinator implementation in5b.

## Descriptor completion shared with5a2

5a2's real ordinary disk/CD-ROM/NIC/swap helper results feed exact atomic
descriptor completion/finish. The expected shared input is protected confirmed
resource/outcome evidence plus expected topology revision, not caller XML or
`invariant_verified=True`. Verify full live/persistent frontend where applicable,
retain unaffected devices/controllers/addresses, and commit delta + token close
and own task release together. No native reread may fabricate settlement for an
unresolved helper. Stopped/offloaded semantics use their named5a2 branches.

5b acceptance adds a sequence: successful ordinary managed mutation -> close
once -> same-owner startup/strict topology regeneration succeeds. Also cover
failed/unknown partial mutation -> no stale descriptor release -> startup
preserves unresolved work.5b does not independently change ordinary admission,
adapter retries, late-event queue or resource cleanup already assigned to5a2.

## Exact verification targets (planned, not run)

- New `nova/tests/unit/compute/test_lun_startup.py` with actual repository/DB,
  manager entrypoints and native peers. Assert both admission orders using
  separate sessions/barriers and no DB transaction at I/O; no mocked conflict
  is evidence of exclusion. Main case names/expected outcomes are in the brief.
- Existing `test_compute_mgr.py:ComputeManagerUnitTestCase`: init-host eviction,
  partial deletion, stuck deleting, crashed migration, reboot/power retry,
  state cleaning, power sync, lifecycle events, pending/incomplete cleanup.
- Existing `test_compute.py:ComputeTestCase`: reclaim, running-deleted reap/
  shutdown, rescued/reboot polling; add shelve/resize timer cases where owned.
- `virt/libvirt/test_driver.py`: register_undefined_instance_details tests around
 29536-29609 and real init_host ordering; `test_lun_topology.py` restore sequence.
- New named DB/OVO methods extend `test_device_mutation.py` in DB/objects and
  `test_device_mutation_conductor.py`; preserve disabled compute SQL access.
- Planned runner: `.venv/bin/python validation/run-unit.py
  nova.tests.unit.compute.test_lun_startup`, followed by exact affected existing
  methods and changed contract modules. Record RED/GREEN logs, exits/counts/
  skips and runner limitations on implementation; no broad suite here.

## Controller handoff questions and risks

1. Confirm the5b/5e split:5b must deliver a positive same-owner normal host-boot
   startup path; full reboot/rebuild/delete flows remain5e. If shared startup
   action helpers require5c identity validation first, order that dependency
   explicitly, not a temporary blanket rejection presented as5b completion.
2. Fix exact startup kind/task/metadata writer contracts after5a2 review. Current
   foundation's small lifecycle kind is insufficient evidence for all startup
   branches. Do not infer authority from a list_open response or active_op=None.
3. Agree the protected source-snapshot/cleanup read-claim-confirm envelope with
   later5f/g/h and retained post-delete references with5e. Require before-handoff
   provenance;5b fixture positives alone do not complete producer integration.
4. Late migration lifecycle events can mutate Neutron outside normal manager
   migration calls.5g owns generation-bound event completion;5b must already
   prevent unresolved/stale event effects and preserve the later integration hook.
5. Startup DB failure and early writer errors need instance-scoped safe reporting,
   with no global init failure caused by expected managed refusal. Do not swallow
   a refusal then continue into unguarded `_init_instance` or cleanup.

Stop here. Two preparation files are ready for controller review; no source
release requested or implied, and no full5b/Task5/native readiness claim made.
