# Task5e4 — completed-topology delete, soft-delete, restore and reclaim

PREPARED, NOT SOURCE-RELEASED. Root pins accepted5e1/2/3 BASE/interfaces at
release. This closes the existing approved deletion matrix and recorded actual
regressions. One source writer; this file does not release code or live actions.

Read task-5e-preparation.md deletion/order/bypass rows, final5e handoffs supplied
at release, task-5-source-files-handoff.md and task-5e4-open-regressions.md.
Do not repeat broad predecessor source audits or use their historical version
numbers as current contracts. All same-cell lifecycle scope remains mandatory.

## Required actual routes and admission

Implement ordinary requested managed delete/force-delete, direct termination,
hostless/offloaded deletion, source-down deletion with exact verified exclusion,
soft-delete, restore and periodic reclaim. API `_local_delete` is not an
unaccounted fallback. Admit before shelved-image deletion, resize confirmation,
task replacement, event clearing, network/Placement release, source power or
storage changes. Atomically use the existing instance barrier and exact finite
delete/restore kinds and task states. Never displace an active/unknown LUN or
ordinary mutation, pending child, old native request or executor from a task
state, service heartbeat, cached power or coordinator lease alone.

Preserve exact source instance/project/host/node/cell/run, topology/boot and
per-BDM/attachment/CI/connector/WWID, files, network/share/ARQ/allocation references
before any destructive rewrite. One actual API/conductor/receiver owner and
one-use native scope must reach helpers and their error/finally callbacks. No
compute SQL, arbitrary Instance.save/values map, scope reconstruction from
DISPATCHED/UNKNOWN, second workflow engine or blind compensation.

## I/O cessation, resource cleanup and retirement

Account the original domain I/O lifetime before any disconnect or Cinder cleanup.
Use accepted positively settled stop/destroy and continuing exclusion of a new
run, with exact native invocation and joined workers. Paused/suspended/cached
SHUTDOWN, XML absence, DELETED state or a later unrelated OFF observation is not
proof. Never inherit `_destroy` retries against replacement domain generations.
Expose the stop result at the `_destroy` -> `_cleanup` seam; an opaque combined
destroy return is too late to authorize its own disconnect loop.

Then clean only exact protected original resources with their finite receipts.
Managed LUN delete_on_termination=false is checked before effects and volume
contents/volume object survive. Preserve ordinary sibling DOT semantics, with
their effects also accounted. Three existing suppression paths must be closed
for managed ownership: libvirt `_cleanup` disconnect failures; manager
`_shutdown_instance` Cinder cleanup failures; `_delete_instance` cleanup with
raise_exc=False followed by unconditional DELETED/instance removal. Any unknown
or unfinished cleanup retains references, journal/topology/guard and must not
fall through to final success. Retry reads receipts; it never resends effects.

Final purpose-specific DB retirement atomically validates all required settled
receipts and exact owner/revision, then retires instance/BDMs/topology and writes
terminal success. Keep LUN/mutation/cleanup history after instance removal.
Post-delete same-key status/finalization may read retained terminal evidence
without resurrecting a live instance or granting new effects. `_complete_deletion`
allocation cleanup precedes final success and consumes its real receipt.
Generic destroy/cascade/archive/purge/finally must not erase protected history.

Moved-source cleanup uses original source bindings, never current target BDM/CI.
Consume5e3 protected source-private deletion versus shared retention/transfer
results, including loader/NVRAM ownership; path/locality guesses are insufficient.
No permanent blanket refusal of positive directory cleanup, and no unexplained
retention counted as completion. Delayed source cleanup cannot mutate newer
target ownership/task/resources.

## Alternate routes and exact remaining dependencies

Soft-delete settles its explicit power semantics, retains BDM/topology and
protected resources, and publishes only its fixed terminal state. Restore uses
accepted prepared guest/WWID/firmware and terminal publication under fresh exact
restore authority. Reclaim acquires actual delete admission; queued_for_delete
is not a bypass. Startup and periodic consumers use their accepted purpose-
specific boundaries, preserving UNKNOWN and current ownership.

Hostless/offloaded positive delete consumes actual5e3 original-source retirement
and cleanup evidence. Source-down positive delete consumes5h/Task6 exact
generation-bound verified source exclusion plus separate pending-effect
settlement. Those later producers are mandatory dependencies if not yet present;
name the exact missing producer/consumer in the handoff and keep its integration
open. A seeded proof, bare fence boolean, Ironic cached power, service-down or
etcd lease loss does not close it. This task does not perform fencing or grant
new power rights. RESIZED delete consumes5f's actual accounted confirm/source
cleanup; no unrelated confirm RPC may bypass ownership.

## Recorded regressions are part of completion

Fix the actual unmanaged nested UUID-lock hang recorded in
task-5e4-open-regressions.md: `do_terminate` already owns the instance lock and
`_complete_deletion` -> protected startup boundary reacquires it. Restore correct
lock ownership without globally disabling the managed guard. Rerun the ORIGINAL
ComputeTestCase.test_stop selector through its termination cleanup; its earlier
Ctrl-C exit130 is not a pass. Also close the original
LibvirtConnTestCase.test_destroy_timed_out NoDB/authority regression and rerun
that exact selector so it reaches its intended timeout behavior. A stop-only
substitute or guard-mocked test cannot discharge either recorded requirement.

## Tests and deliverables

TDD actual API/RPC/manager/libvirt paths and real DB/OVO/conductor, compute SQL
disabled, fake external peers. Required complete attachment plus ordinary DOT
volume deletion proves stop -> disconnect -> exact Cinder cleanup -> atomic
retirement, LUN volume.delete count zero and queryable post-delete history.
Cover normal/force/direct/local/downhost/offloaded/soft-delete/restore/reclaim
producers, flag-off behavior and ordinary unmanaged successful/error paths.
Both admission orders, stale owner/run/revision/cell/RPC, replacement QEMU,
timeout/unjoined worker, lost cleanup replies, all three suppression branches,
network/share/allocation failure and final CAS loss must preserve unfinished
state with no replay. Source and target attachment/CI are deliberately different;
late callbacks cannot erase target state. Assert no external peer inside SQL
transaction and no conductor call inside an unsettled native closure.

Use exact first-run recorder, focused RED/GREEN and one affected cover plus
original regression selectors, changed-path E/F/W/compile/contract/full original
unit diff checks. No full Nova suite, installs, children, real socket/native/
cloud/power/security/service operations, push/merge/deploy or activation.
Local commit only after release. Write task-5e4-work.md and full report with
actual effect/cleanup/bypass matrix, final-retirement contract/history proof,
exact commands/raw outputs, versions/manifest/commit and explicit5f/5h/6 producer
dependencies. Independent original BASE..HEAD review required. After acceptance,
root reconciles the ENTIRE original5e matrix; missing dependent positives remain
open until their real producers integrate. Native/backend/HA qualification is7.
