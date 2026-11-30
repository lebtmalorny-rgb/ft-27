# Task5 preparation — lifecycle ownership and topology

Status: PREPARATION ONLY, design choices pending controller review. Read the
Task5 brief first, integration notes, accepted design, Task2/3c3 contracts and
Task3d/4 preparation reports. Inspected Nova HEAD `f40aa498a9a772801fd76b8524e7c3ab67a8c9a4`;
Task3d owns changing source and Task4 follows it. Only this preparation file is
written. No source/test edits, suites, dependencies, child agents, commits or
remote actions. Every source line below refers to this inspected snapshot;
implementation requires a fresh reviewed Task3d/4 base and explicit release.

## Hard invariant and actual source evidence

| Source | Consequence |
| --- | --- |
| `nova/compute/api.py:5126-5164`, `:5112-5122` | Ordinary volume attach spans BDM reservation RPC, Cinder attachment creation/save, then compute attach RPC; no instance task-state admission. |
| `nova/compute/manager.py:8053-8112` | Reservation and attach acquire separate local UUID locks. The interval across Cinder/API/RPC is unprotected. |
| `nova/compute/api.py:5483-5539`; `manager.py:8819-8831,8960-8968` | NIC API decorators check an in-memory instance; manager locks are per interface, not the shared instance UUID. |
| `nova/db/main/lun_hotplug.py:355-417` | First LUN admission locks instance/topology, CASes task_state=None, and creates topology if absent. It has no evidence of ordinary hotplug already admitted. |
| `nova/db/main/api.py:2344-2389`; `nova/objects/instance.py:786-800,862-880` | Instance updates use update_on_match; save(expected_task_state=None) means omit the condition, not expect NULL. |
| `nova/compute/api.py:2489-2516,2804-2810,5943-5964` | Delete has a snapshot deletion before its unrestricted instance save; force-delete and evacuation allow arbitrary task state. A DB guard alone cannot undo earlier effects. |
| `nova/db/main/api.py:1311-1366`; `nova/objects/instance.py:668-684` | Direct instance_destroy lacks a LUN check and cascades BDM deletion; populated-host destroy has no host constraint. |
| `nova/compute/manager.py:1065-1245` | Startup checks stale supplied host, then can complete/retry delete, clear task state, reboot, unpause, start or stop. |
| `nova/compute/manager.py:775-847` | Evacuated-source startup cleanup independently loads current BDI and calls driver.destroy. Current BDM connection/attachment may already belong to destination. |

A LUN-only guard check immediately before an ordinary effect fails: ordinary
passes the check, LUN commits admission, ordinary mutates the guest. A local
UUID lock does not cover multiple API/compute processes or the gap between
volume RPCs. Creating reservations only after topology exists also fails for
the very first LUN. This must be resolved before the rest of Task5.

## Compared minimal contracts

1. **One new task state for every ordinary mutation, including unmanaged VMs.**
   Acquire it before API effects and clear it only after compute completion.
   Easy mutual exclusion, but changes ordinary concurrency and lifecycle
   behavior fleet-wide; task-state string alone has no invocation identity,
   delayed-RPC rejection or safe interrupted-operation disposal. Adding an
   owner/receipt is still necessary. This is not the recommended default.
2. **Sparse per-invocation admission/receipt rows, integrated with existing
   task-state transactions.** Recommended for controller consideration. An
   ordinary hotplug on a contract-capable host creates a narrow durable record
   even without managed topology. Unmanaged ordinary requests may retain their
   existing concurrency; first LUN admission excludes every open record.
   Once topology is managed, conflicting device/lifecycle reservations are
   exclusive and existing lifecycle task-state acquisition joins the same
   transaction. This avoids repurposing the LUN operation journal's mandatory
   volume_id/attach-detach flow as a general workflow engine.

Suggested scope is one cell table/OVO, provisionally InstanceDeviceMutation,
with UUID token, instance/project, operation kind and exact resource identity,
host, executor identity/generation, revision, lifecycle/migration reference
when applicable, expected topology revision, dispatch/completion receipt and
explicit uncertainty. Keep any original source connection snapshots protected;
never put CI/credentials in public status. Exact names/schema remain design
choices. There is no lease TTL, force-clear boolean, or generic workflow DSL.

The existing instance row is the serialization point. Ordinary begin, LUN
admit, guarded lifecycle transitions and release must use consistent instance
first lock ordering, fresh reads, conditional writes and rollback on CAS loss.
For SQLite, SELECT FOR UPDATE alone is not evidence: make an actual conditional
instance-row write in the admission transaction before checking/inserting the
sparse records, or use an explicit admission-generation column. The chosen
mechanism must be proven with separate DB sessions; a no-op identity UPDATE
must not be assumed portable without proving matched-row/serialization behavior.
No transaction spans Cinder, Neutron, RPC or libvirt I/O.

Both admission orders then have a concrete proof:

- Ordinary wins: its record commits before any reservation/Cinder/Neutron
  effect; first LUN admission sees that record and rejects without a journal
  claim. The record spans both volume RPCs and their intervening API work.
- LUN wins: its task/active-operation commit precedes ordinary admission;
  ordinary begin rejects before BDM/Cinder/Neutron effects. Direct/late manager
  calls must validate a current token and cannot bypass API admission.

Lifecycle paths which already CAS task state continue to use those states;
managed lifecycle admission also records owner/generation/revision atomically.
Arbitrary-state paths must acquire that contract before their first effect,
including delete's shelved-snapshot cleanup. DB `_instance_update` and
`instance_destroy` become the backstop against stale/alternate callers:
active LUN ownership forbids conflicting task/vm/host/node/hardware/deletion
changes; a valid managed lifecycle owner may perform only its expected
transition, consuming its revision. Keep observational updates such as cached
power_state, progress and timestamps possible. Audit real fields rather than
blocking every save. The LUN repository's own guarded finish remains the
authorized task-state release in its existing transaction.

Use purpose-specific remotable guarded transitions carrying exact token,
host, executor/generation, expected revision and expected task state; do not
introduce `ignore_lun_guard=True` into Instance.save/destroy. This requires
DB/OVO contract tests and possibly Instance OVO changes if its existing save
path is extended. Compute must retain disabled SQL access:
`nova/cmd/compute.py:57-59`; reuse the reviewed Task3d repository/OVO bridge.

## Ordinary failure disposal is part of the design

The small admission record must describe actual dispatch boundaries, not just
"busy". Volume reservation RPC, attachment creation and final compute action
are separately distinguishable. Token-aware receiving compute claims once;
duplicate deliveries observe the existing receipt instead of rerunning work.
API and manager ownership handoff is CAS, not two simultaneous owners.

| State/evidence | Allowed disposition |
| --- | --- |
| Reserved, no external dispatch | Owner-specific CAS cancellation; any late RPC with that token rejects before effects. |
| RPC queued, receiver unclaimed, no prior unsettled effect | CAS cancellation versus receiver claim chooses one winner. Late receiver cannot claim a terminal token. Earlier confirmed BDM/Cinder resources still require their explicit cleanup before final release. |
| Receiver claimed; API response timeout | API cannot clear the record. The original receiver may finish and write a durable terminal receipt after all native calls and topology bookkeeping complete. |
| Receipt committed, response lost | Retry/status reads the receipt; no re-execution. Owner-specific finalization is idempotent and cannot release a later invocation. |
| Native effect dispatched, no final result or incomplete cleanup | Persist uncertainty, retain exclusion against LUN/managed lifecycle; neither timeout nor API exception/finally clears it. |

Interrupted ordinary work therefore needs a narrow administrator show/reconcile
path delivered with this unit, using existing OVO/conductor and native readers.
It can finish from a durable final receipt; cancel a provably never-dispatched
stage after atomically revoking it; or validate actual resource/topology outcome
after separately establishing executor exclusion AND settlement of each
outstanding native request. Include API-side Cinder calls, not only compute.
No arbitrary SQL clearing, automatic replay, receipt inferred from XML alone,
or process-disappearance shortcut. Exact resource binding and final positive
completion/failure evidence determine whether normal completion or documented
cleanup is possible; unproven settlement remains an explicit blocked result.

**Design dependency:** the inspected baseline supplies no universal
native-request-settlement receipt for an interrupted ordinary Cinder/Neutron/
libvirt call. Merely naming an admin reconcile endpoint does not solve this.
Task5 must share the narrow verified evidence interface with Task6 (including
API-side executor exclusion), and ship the non-SQL disposition path before
enabling the feature. A lost create with no attachment ID and still-possible
late remote completion cannot be released from a unique current list result.
This is an honest unresolved integration choice, not permission to add an
unbounded recovery platform or permanently refuse ordinary hotplug.

Unmanaged reservations should block first managed admission, not silently add
new power/lifecycle prohibitions to every non-LUN VM. If legacy unmanaged
lifecycle changes host/state while such a reservation is open, it cannot be
retargeted or released by a stale owner: retain explicit uncertainty and resolve
it before first LUN adoption/admission. Managed mutations require full exclusion.
This compatibility boundary must be tested and documented.

## Startup and moved-owner cleanup

Startup must obtain fresh authoritative owner/topology/operation evidence before
retry-delete, state clearing, restore or autostart; active/unknown operations
preserve task/guard unchanged. A pure check followed by startup mutation still
races: acquire the appropriate existing task state plus managed owner token
before the mutation, and use host-shared process UUID exclusion. Never interpret
DB failure/missing migration as an unmanaged VM. Only named topology absence is
absence. Feature-disabled configuration does not skip these checks.

Treat `_destroy_evacuated_instances` separately. Owner moved means the source
may clean its own old domain under the authorized evacuation record, but must
not use current target BDMs to disconnect/delete target attachments or clear
target ownership. Persist source-only attachment/CI references and migration
generation before handoff; scope cleanup to that protected snapshot. No fresh
source snapshot after ownership moved. If historical source identity is missing,
stop storage cleanup and report the missing proof; never substitute target BDI.
Reuse source/destination separation already present in live migration
(`manager.py:9666-9675,10292-10313`), adding durable ownership validation.

## Destination, identity and compatibility contracts

- `supports_lun_hotplug` currently depends on KVM, not the enable flag
  (`driver.py:445`). Keep read/detach/restore support available after disabling
  new attach. Add a Nova-owned custom Placement trait for the complete contract;
  `capabilities_as_traits` currently maps standard traits only
  (`nova/virt/driver.py:1279-1298`). Explicitly add/remove the custom trait in the
  resource-tracker path (`resource_tracker.py:1217-1256`) and require it through
  `request_filter.py` plus direct-target checks. An externally set trait alone
  is insufficient; service/RPC support and receiver validation are mandatory.
- Existing source preflight requires the real RUNNING domain. Add a separate
  read-only destination preflight: native canonical machine/device support,
  saved complete topology and proposed image/flavor, no source-domain lookup
  and no early storage connect. Read compatible service/RPC first; no downgrade
  dropping owner or topology. Decide version numbers on the reviewed base;
  current branch has service70/RPC6.6 and Task3d proposes Operation OVO1.1.
- Forced live migration bypasses scheduler (`live_migrate.py:95-138`); its
  existing cross-cell check follows native checks/port binding
  (`:303-320,369-386`). Move managed target/cell rejection before those effects.
  Cold migration selects cross-cell after preallocation
  (`migrate.py:267-305`): restrict managed scheduling to source cell and reject
  explicit foreign-cell targets before preallocation; guard the cross-cell
  task entry too. Validate every selected alternate before source mutation.
- Regeneration presently connects then calls `_get_volume_config`
  (`driver.py:7811-7831`), whose body only builds backend config/cache/IOMMU
  (`:2215-2227`). Factor the pure binding/authorization/WWID validation used by
  `NativeAdapter.disk_config` (`lun_hotplug.py:620-660`) and
  `nova/privsep/lun_hotplug.py`; validate freshly connected host paths against
  authoritative current BDM/Cinder attachment, complete target/LUN mapping and
  saved allocation WWID before domain use. Preserve frontend preflight before
  connections. Never recurse through full guest generation or rediscover a new
  accepted WWID on a destination. Same-WWID path change is allowed.
- Ordinary managed disk/NIC mutations update only their confirmed preserved
  descriptors under the reservation/topology revision; unchanged descriptors
  and controller addresses must match. Partial/unknown result retains the
  guard. `lun_topology.py:306-308,429+` correctly rejects stale descriptors;
  relaxing restore matching is not a bookkeeping fix.

Legacy LUN adoption is explicit, read-only native inventory plus guarded DB
acceptance, not a mass rewrite or guest reconfiguration. Inventory complete
live/persistent controller/device addresses, unique protected Cinder attachment,
BDM binding and whole-device WWID; include every existing device on an adopted
controller. Suggested admin preview/accept contract uses an inventory digest and
expected topology revision, revalidated under the common admission token before
commit. The digest is stale-read protection, not permission to trust caller XML.
Task4's proposed rejection of unmanaged legacy detach is temporary until this
adoption path exists. Never fall back to legacy detach. Exact endpoint/CLI shape
should be agreed with Task4/6 without changing the approved adoption semantics.

## Existing fencing evidence, not a new power policy

Controller-provided Masakari sources were inspected read-only:
`/Users/dmitry/Desktop/debug/consul-ha-investigation/masakari-pvs_1.0.1/masakari/powerops/ironic.py:55-82,133-182`
uniquely maps compute hostname to an enrolled Ironic node, validates manageable/
noop/no-error/nonconflicting target and waits for repeated stable power-off
observations. `engine/drivers/taskflow/powerops.py:48-71` invokes that fencing
then waits for Nova down; `:142-155` explicitly distinguishes historical result
from current power state. The older supplied 1.0.0 task has the same historical
confirmation distinction. This is source evidence, not deployed proof.

Completed-topology evacuation preserves the existing operational fencing/source-
down prerequisite and topology on a compatible same-cell target. It does not
require redesigning Masakari or permanently rejecting HA. Nova's own
`API.evacuate` down check is not independently fencing evidence. For UNKNOWN
ownership recovery, a narrow read-only verifier could reuse exact-node GET and
the validated state predicate; it must bind source host/instance/generation and
current exclusion evidence, not trust a historical dict or user boolean.
PowerOps `fence()` can issue power-off and must NOT be called by hotplug/recovery.
Host fencing never establishes completion of a previously sent remote Cinder
request. Keep that settlement decision separate. How the existing coordinator's
verified receipt/current exclusion reaches Nova is a Task5/6 integration choice.
Fresh Ironic HTTP GET is not necessarily a fresh BMC/hardware observation:
node.power_state and updated_at may describe cached conductor state. The actual
`_result` contains node id/name and state fields, but no fence operation UUID,
source generation, hardware-observation timestamp, or correlated completion
receipt. `health_check` proves coordinator health only within this caller; its
result is not exported as a durable exclusion receipt. Repeated cached GETs or
a historical TaskFlow dict alone therefore cannot authorize UNKNOWN ownership
transfer. Future recovery must establish exact host-to-node identity, correlated
verified fence completion and continuing exclusion of the old executor using
the existing operational mechanism; any unavailable evidence remains explicit.
Do not add a fencing platform to fill that gap during this preparation.

## Proposed sequential implementation and review units

Every unit requires its own meaningful RED/GREEN, focused regression and
independent review before releasing source to the next unit. All remain Task5
scope; completing guards alone is not completing Task5.

1. **5a — Admission and DB/OVO ownership.** Resolve reservation design and
   disposal contract; implement ordinary pre-first-LUN admission, atomic LUN
   exclusion, guarded lifecycle transitions, direct instance-update/destroy
   backstops, token RPC/OVO serialization/version requirements and narrow
   administrator status/disposition. Prove both admission orders using real DB
   state, separate sessions and paused external effects; lost/delayed RPC,
   duplicate claim/release, stale host/generation and no DB transaction at I/O.
2. **5b — Startup and descriptor bookkeeping.** Wire every bypass/lifecycle
   manager entry and startup action to ownership; update ordinary disk/NIC
   descriptors after confirmed outcomes. Tests must preserve UNKNOWN task/guard
   under startup, force-delete, admin reset and direct destroy; observation-only
   writes and unmanaged behavior remain valid. Independently test old-source
   cleanup cannot touch destination attachment/state. Shared cleanup snapshot
   contract introduced here is completed by migration/HA units below.
3. **5c — Target contract and regenerated storage identity.** Driver capability,
   owned custom trait, request filters, strict service/RPC and receiver preflight,
   direct/alternate targets, cross-cell early refusal, canonical machine and
   full-device preflight. Add authoritative binding/target/WWID checks after
   each connection and before domain use. Positive changed-path/same-WWID and
   wrong-WWID tests must prove zero destination launch/source migration.
4. **5d — Legacy adoption.** Explicit preview/accept API/admin integration,
   complete controller adoption without moving devices, unique attachment/WWID,
   adoption-versus-mutation races and safe first new-path detach. Test malformed,
   duplicate, drifted and generated-alias live/inactive inventories.
5. **5e — Local lifecycle and delete.** Soft/hard reboot, stop/start, compatible
   rebuild, rescue/unrescue, shelve/unshelve; reject incompatible image/flavor
   before source effects. Test regenerated XML/addresses, storage identity and
   feature-disabled boot/detach. Completed-attachment VM delete verifies domain
   I/O cessation before storage cleanup, retains volumes and journal, and only
   deletes topology after cleanup; unknown cleanup cannot become successful
   deletion via baseline `raise_exc=False` (`manager.py:3325-3358`).
6. **5f — Same-cell cold migration/resize.** Preserve canonical topology,
   guarded source/destination attachment ownership, confirm/revert snapshots,
   rollback and alternate-target checks. Actual manager/conductor/driver tests
   cover both confirm and revert, pre-source failure and stale callbacks.
7. **5g — Same-cell live migration.** Destination read-only readiness followed
   by destination connect/WWID verification before migration; source-independent
   addresses, correct original source cleanup, rollback BDM/attachment restore,
   late completion/rollback ownership. Keep intended migration concurrent
   source/destination connectivity separate from forbidden multi-VM attachment.
8. **5h — Completed-topology HA and integrated acceptance.** Existing fenced
   source-down evacuation, durable owner move and startup refusal of old owner;
   unresolved hotplug blocks until Task6 recovery establishes agreed state.
   Include combined lifecycle/scheduler/OVO/service-version regressions and
   explicit release notes for remaining Linux/QEMU/SAN qualification. Do not
   treat mocks or local macOS results as hardware/HA acceptance.

Before activation, schema and all API/conductor/compute writers must implement
the token contract. Old producers or already queued legacy RPCs cannot be made
safe retroactively by checking compute version: drain/settle pre-upgrade work
and reject untracked device RPC on the activated contract. Old non-LUN compute
paths remain available where the feature cannot be admitted. Turning off new
attach must retain tokens, trait/restore/detach and recovery support. Add tests
for strict version rejection, not an optional argument silently omitted in RPC.

## Decisions to resolve before implementation

- Approve sparse ordinary admission/receipts versus globally serialized
  task-state behavior; decide whether an instance admission-generation column
  is needed after a small real-DB atomicity proof. Do not guess at sqlite locks.
- Fix the concrete Task5/6 evidence/disposition boundary for interrupted ordinary
  calls and UNKNOWN ownership transfer, including API-side Cinder execution.
  No generic expiry/force flag and no only-SQL recovery gap.
- Agree legacy preview/accept surface with the reviewed Task4 contract. Completed
  HA remains in scope using existing fencing prerequisites; do not couple it to
  inventing a new platform-wide power orchestration service.

Preparation stops here pending these controller decisions and source release.
