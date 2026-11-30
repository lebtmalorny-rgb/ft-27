# Task5a2s — ordinary storage consumers and bounded native adapters

IMPLEMENTATION RELEASE, 2026-11-12. Accepted base:
`e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`.
Common5a2i and its two review corrections are accepted after independent
re-review. The companion preparation records historical provisional inspection;
current reviewed code and task-5a2i-report/rereview govern its final interfaces.
Root separately releases one source implementer for this package. Source/test
edits, focused verification and scoped commits are authorized only in this
independent clone. No dependency changes, children, native storage, remote/cloud
or power actions. Read5a2 brief, adapter audit, approved five-package preparation,
reviewed5a2i brief/report/reviews, and companion preparation before implementation.

## Deliverable and boundaries

This is package2 of the existing five5a2 packages: actual ordinary disk/CD-ROM
attach/detach, hosted/stopped/offloaded and legacy attachment branches, swap,
attachment attribute PUT, and volume snapshot create/delete. Reuse successful
helpers with invocation-owned adapters; preserve policy, public bodies/statuses,
reserve-call/final-cast timing, naming/defaults, multiattach, encryption and
CD-ROM readonly behavior. Do not impose LUN WWID/type policy on ordinary disks.
No public LUN API redesign, generic workflow engine, library copying, global
monkeypatch or dependency edits. No further package split is established by this
preparation; report a concrete unavoidable size/risk before proposing one.

Build internal producers/receivers around actual API/controller/manager/helper
bodies, with a narrowly typed transport seam used by deterministic integration
peers. The public token-routing selector remains closed until final5a2 receiver/
RPC/service coverage; do not send tokens through old6.6, advertise71/6.7, install
an optional-token fallback, or activate first LUN in this package. Exercise the
real internal API→DB→handoff→receiver→helper path with delayed RPC peers. Actual
wire serialization/version fencing is still a closure dependency, explicitly
reported as unproven. Untracked direct storage calls on managed/activated guests
must fail before effect; pre-contract unmanaged behavior remains unchanged.

## Required integration contract

1. Qualify the selected dependency/seam contract and OVO support before effects.
   Reuse common attach flow2 / OVO1.1; preserve flow1 readability/receipts. New
   fixed storage kinds/branches need explicit schemas and support checks; never
   infer support for detach/offloaded/swap from require_v2 alone or reinterpret
   existing attach2 records. Freeze any necessary object-version extension.
2. Begin once before first BDM/Cinder effect; seal immutable inputs and preserve
   exact resource IDs through API↔compute ownership transfers. Only the winning
   claimed receiver dispatches. Lost claim/dispatch/handoff replies observe the
   saved record; they cannot construct a live scope or create another token.
3. Common currently provides primitives, not native orchestration. The consumer
   acquires the same external UUID lock as LUN execution (`nova-`, external=True),
   reloads authority/topology/BDM, captures strict baseline, seals it, dispatches
   once to obtain scope, runs the real helper, verifies, confirms and finishes.
   Capture→seal→native→verify stays under that shared lock; no DB transaction
   spans lock waiting or HTTP/RPC/native I/O. If pre-capture occurs outside the
   lock, re-capture/compare inside before dispatch; never trust a stale baseline.
4. One retained grant spans helper subcalls, all explicit/finally local saves,
   worker settlement and final verification. Extend the purpose-specific local
   receipt chain only for demonstrated writes; never weaken ordinary revision
   checks or route arbitrary ORM fields through apply_local.
5. Add exact removal/replacement/backing-change validators beside common disk
   addition, with correct live+config or config-only scope. Bind source/transport
   and BDM/attachment, preserve machine/controllers/allocations/unrelated devices.
   Offloaded uses an explicit no-domain result, never fabricated XML/scopes.
6. Confirm only complete native/remote/local outcomes; atomically finish exact
   topology delta + protected completion + closure. Matching XML/404/cache does
   not settle an unknown request. Stop later mutations and automatic cleanup on
   unknown; never resume helper internals from saved receipts.

## Mandatory route outcomes

* Hosted attach: actual common reserve/name/defaults→API create_once receipt→
  exact attachment bind→compute attach scope→bdm_connected→source/readonly
  verification→finish. Remove token-path API timeout/finally BDM destruction,
  unguarded post-reserve delete_on_termination save, manager/block-device/driver
  error cleanup and unguarded device_metadata save. Result remains device name
  to the public caller; durable result additionally binds exact identities.
* Detach: admit before begin_detaching_once; exact current BDM/attachment branch;
  single native removal per required scope, strict absence before disconnect/
  encryptor close, then exact Cinder detach/delete and guarded metadata/BDM
  removal. No disappearance catch or relaxed get_disk proves settled detach.
* Offloaded: atomic API-side BDM reservation/removal, null device name and host
  semantics, complete/delete or legacy Cinder calls under fixed grants; preserve
  no-tag/no-multiattach and delete-on-termination semantics. No compute/domain
  fiction, and no best-effort bulk cleanup helper as a completion proof.
* Swap + PUT: acquire one request token before attribute update when a PUT also
  swaps; preserve attributes-first order and existing validation/policy. Keep
  managed-LUN swap rejection. Seal both volume/attachment identities, migration
  branch/size, native copy/pivot and Cinder save_volume_id output; atomic exact
  BDM rebind and verified target/source replacement. No unconditional finally
  termination/migration callback/XML redefine after unknown.
* Snapshot: fixed create/delete intent binds snapshot/volume/BDM and backing
  operation; retain block-job waits and offline intermediate-merge rejection.
  Include strict Cinder status update and connection-info refresh/local receipt.
  Do not confuse job launch, non-creating status, or InstanceNotRunning catch
  with successful completion. Existing supported success must remain possible.

## Acceptance and handoff

Use actual DB/repository/conductor and real helper bodies with native/transport
peers; do not mock admission conflict. Both first-LUN/ordinary admission orders,
API-reserve/Cinder/final-RPC gaps, managed/stopped/offloaded/legacy success,
independent unmanaged completion, and preserved unrelated addresses are required.
Original claimed computation must finish after caller timeout with one durable
result; timeout/unknown must produce zero compensating delete/disconnect/retry.
Count transport/native sends for lost500/504, libvirt timeout, connector worker,
swap pivot/redefine, snapshot status/refresh errors and swallowed inner failures.
Use reviewed common immutable-grant/local-chain and OVO serialization tests;
add stale owner/host/BDM, exact replay and atomic finish rollback tests for new
writers. No success claim for actual RPC/deployment/dependencies not exercised.

Deliver changed-path RED/GREEN and selected existing regressions, final fixed
schemas/results and unsupported dependency evidence, plus an explicit remaining
RPC/service/rollout/direct-bypass closure list, including required actual
advertised-contract tests in final closure. Keep all5b-h and activation gates.

## Controller source-backed decisions before release

Common5a2i review found two issues; its combined fix remains pending. The scope
may restrict conductor/RPCful methods to the creator native thread, enforced
before effects, while snapshot/uncertainty/worker accounting support actual
native workers. Storage adapters must marshal checkpoint/authority/confirmation
work to that owner context, never call it directly from an os-brick native
worker. A native mutex may guard only short non-yielding state operations, not
conductor RPC. The eventual reviewed common report defines the exact interface.
Ordinary read-only disks also require explicit verification support; current
common disk_attach requires readonly exactly for CD-ROM, which is not sufficient
for preserving all ordinary disk semantics.

Snapshot terminal semantics are resolved from the supplied Cinder PVS archive,
not inferred from any status change. Nova driver.py:3624-3645 currently swallows
status-update failure, create:3828-3840 treats any status other than creating as
success, and delete:4091-4092 refreshes CI after sending its completion callback.
The callback in nova/volume/cinder.py:update_snapshot_status reports progress90%,
meaning the Nova portion is complete, not the whole Cinder task.

In cinder-pvs.zip, cinder/volume/drivers/remotefs.py:1776-1793 and1898-1914 wait
for creating/deleting plus progress90% before proceeding. The normal create
manager sets available/100% only after driver and metadata work at
cinder/volume/manager.py:1340-1346. The normal delete manager destroys the snapshot
row at1426 only after its driver returns; SnapshotIsBusy instead returns it to
available at1379-1390. Therefore normal complete create requires the exact
snapshot available/100%, and complete delete requires exact absence after the
known callback/native job chain, with failed/busy states surfaced. Send the90%
callback before waiting for Cinder completion to avoid waiting on a task that
itself waits for Nova. Keep exact snapshot/volume/native-job identity. These
states/404 do not by themselves settle a previously UNKNOWN/lost status update
or unrelated remote request; retain the guard in that case. This is source
evidence for the supplied backend, not deployed or universal-driver acceptance.

Encrypted ordinary-volume probe decision: use complete read-only reads bound
to the exact connector-selected block-device identity, including primary and
qualified LUKS2 secondary header positions from the pinned source evidence in
preparation. Any LUKS/SKUL signature forbids formatting (presence, not validity).
Only zero sampled header regions may take the existing encrypted-policy initial
format branch; this is not proof the entire device is blank and accepts no
tenant/new/blank/force boolean. Nonzero unknown data, short/I/O failures, drift
and unsupported format remain refused/uncertain with zero format. Keep ordinary
open/format inside retained grant with single attempts; no new repair, parser
or global library patch. Cover existing/new encrypted success, backup-only and
corrupt/unknown-version headers, same-exit-code I/O and identity drift. Actual
tool/device qualification remains separate from local fixtures.
