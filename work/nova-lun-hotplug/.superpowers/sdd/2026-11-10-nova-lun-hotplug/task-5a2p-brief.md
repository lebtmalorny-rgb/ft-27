# Task5a2p — PVS boot order, shares and trusted device events

## Current source release (2026-11-13)

Read this first: it is the complete package4 requirements, with the existing
preparation/interface/Manila contract notes supplying named source seams.
Network package3 is independently accepted through
`4302e7a7ed7472605ede0d3691e01fa6c0ae3fc1`, following full-package review and two
targeted corrections. Storage remains accepted through
`5f39d993aa560f8894eca7ee9eed28760ec0694a`; common through
`e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`. Exact implementation base is4302e7a.
Root releases `lun_pvs_executor` as the sole source/test writer now. Implement,
validate, self-review and make scoped local commits; no push/merge, deployment,
dependency installation/change, native hardware or cloud/power action. No child
agents. Reports/logs stay ignored; do not force-track any SDD evidence.
Full report: `task-5a2p-report.md` beside this brief. Package completion requires
independent full review; internal checkpoints are not acceptance.

This supersedes all preparation-only/provisional-checkpoint wording in older
notes. Current InstanceDeviceMutation VERSION/MIN_VERSION1.5, fingerprint
`1.5-b4fd7a6c6be0f99874abfc11d7fa70b4`; independent storage support1/2/3 and
network support1. Add explicit PVS support/versioning rather than overloading
either contract. Public selector/RPC/service activation remains final5a2z.
The reviewed NIC writers/adapters and shared native scope are the predecessors;
reuse their purpose-specific authority and exact receipts, never a fake BDM or
reconstructed DISPATCHED/UNKNOWN scope. Network final report records exact
current helper contracts and selected dependency/source qualification.

Read task-5a2p-preparation.md, task-5a2p-interface-notes.md and
 task-5a2p-manila-contract-notes.md; retain the root Manila ruling below. Reuse
parent task-5a2 brief/preparation/adapter audit and Task6 no-inflight constraints.
No repeated broad dependency/source audit. First RED slice is the prepared real
boot-order API/OVO/DB barrier plus share controller first-write admission.
Complete the entire scope below, including actual share/mount and trusted event
consumers; do not stop after a boot-only checkpoint or ask whether to continue.
There is no unresolved HA mechanism question: Masakari→Ironic with etcd is fixed.

## Scope and fixed behavior

Deliver these existing routes, retaining their public policy, microversion,
body and asynchronous semantics:

1. PVS2.106 boot-order replacement/reset; direct OVO replace/destroy and DB
   set/delete_all backstops; valid managed completed-topology edits;
   `pending_power_cycle` remains true for ACTIVE, false for STOPPED.
2. Share controller admission before mapping creation or DETACHING save;
   allow/deny exact Manila-rule completion, guarded mapping results; actual
   lifecycle mount/umount helper scope and failure cleanup boundaries.
3. Trusted `network-vif-deleted` and `volume-extended` durable enqueue before
   acknowledgment; once-only admission; exact native/local completion; WAITING
   periodic admission and receipt observation, never replay of UNKNOWN effects.

No new event coordinator, generic workflow DSL, tenant-supplied execution plan,
new public service71/RPC6.7 advertisement, or blanket refusal of managed ordinary
features. Final5a2 closure owns advertised receiver coverage. User-confirmed
etcd and Masakari→Ironic remain HA context, not event delivery/completion proof.
Do not perform power, deployment, remote cloud, dependency or native actions.

## Required boundaries

**Boot order:** validate types/duplicates/availability and kernel/host support as
before; revalidate exact attached device identities after admission. Use the
real instance write barrier, instance→topology→token lock order, and an atomic
local typed replacement + receipt. Direct old OVO/DB writes cannot bypass active
LUN/device ownership. Empty order is a valid reset. No libvirt update/power call
belongs here, and a saved future boot order must not fabricate a current-domain
descriptor change. Lifecycle application of boot order stays with later Task5.

**Shares:** reads may precede admission; first mapping write may not. Preserve
STOPPED create and STOPPED/ERROR delete. Existing `begin`/`_state` reject ERROR;
extend only the named share-delete branch, not all mutation kinds. Mapping
create/status/delete are purpose-specific atomic writers with exact UUID,
instance/share identity, expected old values and receipt. Do not reuse generic
upsert as authority. `allow_share` and `deny_share` do not mount or hotplug a
filesystem: normal API success is INACTIVE mapping or removed mapping. Mounts
occur in existing start/reboot/resume paths under their lifecycle owner.

Reuse successful Manila calls through an invocation-owned admin SDK adapter;
mutation request options disable connect/status retries, reauthentication
replay and redirects at actual Proxy.request. Preserve 2.82 lock parameters,
credentials, endpoint and request-ID handling. Pin returned exact access ID;
allow waits for that ID's active state, deny waits for qualified removal of that
ID after acknowledged deny, not merely HTTP202. Read polling bypasses SDK cache.
Tuple lookup alone can match a replacement rule and is not completion. Lost
create ID, timeout/unknown deny, error or missing proof leaves the helper held;
no blind deny/delete/umount, no false completion from later success. Existing
shared-rule users and host mount references remain accounted for.

Owned mount adapters keep shared mount manager locking/reference counting.
Suppress hidden umount retries and swallowed errors only for scoped calls;
retain exact export/mountpoint/fs type/instance/share identity and worker
settlement. A privsep timeout does not cancel its worker. Native-worker scope
state is thread-safe; RPCful poll/save/confirm methods remain creator-native-
thread only. Marshal explicitly to that owner; no DB/RPC or lazy OVO reads
under native scope state lock. No shared-global monkeypatches.

**Events:** persist before controller HTTP success and before direct worker
acknowledgment, including while LUN owns the instance. Native event identity is
absent in the inspected public shape/Cinder producer; event.key is only
name+tag. Coalesce only equivalent still-open resource events. A terminal row
never absorbs a later notification. Freeze admitted event target so a new
volume size cannot rewrite an already dispatched helper; later changed state
gets a successor waiting generation. Host/cell/source binding cannot be
substituted on admission; handle host ABA via existing invalidation seam.

The recommended bounded implementation extends existing mutation rows with
WAITING event requests and enqueue/admit methods, not an execution engine.
Enqueue is allowed under an active LUN barrier and grants zero effect authority;
admit performs the same exclusion/claim checks as ordinary admission. Audit
`_open`, begin, `_state`, invalidation and finish semantics explicitly; waiting
rows must not invalidate the already active LUN, authorize a receiver, or cause
native retries. Event admission re-observes exact resource binding/current
source host; conflicted/stale/unsupported events remain inspectable.

VIF deletion uses reviewed NIC native-remove, cache/VIF/device-metadata/PCI/
Placement primitives, with a distinct already-deleted-port branch. Do not
fabricate Neutron unbind/delete for a nonexistent port or treat port404 as native
absence. Exact cached VIF/provenance survives until verified removal; unknown
native work cannot fall through old log-and-ignore or finally cleanup.

Volume extension uses reviewed storage scope/connector/encryptor primitives.
Capture exact BDM UUID/attachment/volume/source and target size; no BDM size save
before successful extension. One grant covers supported host rescan/mapper/
encryptor and native blockResize completion, then typed BDM size receipt and
verified unchanged frontend identity. Preserve native encrypted-size offset,
NFS/network no-host-rescan and stopped no-live-resize branches. Managed LUN
`device='lun'` size semantics need explicit qualification before native work;
no ordinary legacy fallback. Do not silently call a backend skip return success.

## Minimal typed contracts and tests

Use the exact schemas/results/receipt checklist in task-5a2p-preparation.md;
freeze any names against reviewed storage/NIC APIs before implementation.
Do not default missing fields from mutable Instance objects or let flow1 records
acquire new semantics. Carry exact owner/generation/revision and immutable grant;
partial local receipts never create a resumable helper prefix.

Acceptance must execute real controllers/API/manager helpers with real DB/OVO/
conductor and deterministic native/HTTP peers. Both admission orders against
first LUN, direct OVO/DB bypass, commit/reply loss, stale owners and no transaction
across I/O are required. Positive existing boot/share/event success is mandatory,
including managed compatible layouts and unaffected unmanaged behavior. Count
actual transport/native attempts and DB changes, not calls to a mocked begin.

Test HTTP202 with pending rule, changed/replaced rule ID, polling timeout,
unknown mount/resize/native removal, caller timeout with late worker, host ABA,
concurrent duplicate events, changed size during DISPATCHED, later event after
terminal receipt, cache refresh race, and periodic non-replay. Unknown work
performs zero automatic cleanup and remains visible. Test unrelated concurrent
unscoped clients and mount users retain original behavior. Select affected
existing suites only; no broad dependency/backend requalification.

Genuine remaining contracts: reviewed NIC already-deleted-port result/provenance;
reviewed storage extension adapter seam and strict size verification; shared
mount ownership with lifecycle scope; share frontend representability; qualified
Manila server/backend final-rule semantics (no supplied PVS Manila fork). Resolve
these concretely before claiming supported completion, without disabling the
whole ordinary feature. Final report states exact supported source/dependency
set and separates tests from cloud/hardware readiness.

## Root ruling after bounded Manila contract inspection

Read `task-5a2p-manila-contract-notes.md`. Upstream20.0.0 independent resource
locks do not atomically exclude lock acquisition versus deny admission; current
Nova unrestrict=True also bypasses other deletable locks. Do not implement a
per-mapping-lock scheme as a claimed cross-cell lifetime guarantee. The earlier
preparation already excludes a new distributed global Nova reference system;
no such table/coordinator or unsupplied PVS Manila patch is authorized here.

Keep positive exact allow/reuse, known-shared-user retained-rule completion and
normal qualified NFS/CephFS mount/unmount. A positive final deny needs an exact
qualified principal/user scope and exclusion through backend settlement. Assess
the existing bounded single-host/principal case, including exclusively host-owned
NFS storage IP, owning compute/share serialization and durable pending/UNKNOWN
mapping accounting. Exclusive principal ownership is a deployment qualification
prerequisite, not a fact proved by a cell-local query or resource-lock listing.

General cross-cell cephx `nova` last-rule deny remains explicitly unqualified
and held unless a stronger backend/scope contract is established. Do not report
mapping removal plus an unowned leftover grant as successful cleanup, invent
a force flag, or silently choose different credentials or retained-ACL policy.
This boundary does not block the first producer/boot slice, remove required
positive share/mount cases, or waive the exact final-deny acceptance obligation
for the scope eventually claimed as supported. Keep unresolved qualification
visible to root and final review, without requesting the already answered HA
mechanism again.

## Production construction of the qualified NFS branch

The exclusive NFS principal is a deployment ownership prerequisite, not a fact
proved by cell-local mappings or Manila resource locks. Keep it administrator-
controlled and default unqualified, but provide a narrow production construction
path, not a qualifier reachable only through tests. Reuse a concrete existing
capability if suitable; otherwise a finite dedicated option/record for the
exclusive-host NFS principal scope is allowed. Derive/bind cell and compute
identity plus configured NFS storage IP from authoritative local/control state,
never tenant input; no generic qualification DSL. Document exact setting and
provenance as the Task5c/rollout handoff, and test the actual construction path
with deterministic backend peers.

The declaration does not prove any pending effect settled. Exact acknowledged
Manila completion and durable pending/UNKNOWN reference exclusion through the
existing host/share serialization remain mandatory. It is not a fencing bypass
or permission to clear an old grant. General cross-cell cephx nova final deny
remains unqualified absent the stronger scope contract already described.

## Lifecycle mount ownership and shared pending unmount

No completed lifecycle invocation currently exists beyond the ordinary
lifecycle_stop schema. Package5a2p supplies the actual manager→driver→shared
mount-manager helper integration under an explicitly passed lifecycle scope and
fixed child intent/result, with exact mapping status writers and actual helper
peer tests. Task5b owns startup/background/restoration gates; Task5e owns full
user start/reboot/resume and local lifecycle execution. Their real durable owner
construction/dispatch is mandatory later integration. Do not invent another
owner, fabricate an ordinary BDM/share token or implement a power workflow here.
Provide a concrete accepted interface/test handoff to both tasks. This clarifies
older preparation shorthand referring to all lifecycle work as5b.

Preserve the shared singleton mount state, generation and reference counts.
After a last-user unmount timeout, simply retaining its old reference does not
make reuse safe: the remote unmount can still finish after a new caller starts
using the apparently mounted path. Test refusal of new/reused references while
that same mount has unresolved removal; local worker zero and a fresh ismount
result are not settlement. Keep this in the existing shared mount manager and
fixed lifecycle child contract, not a new distributed/global coordinator.

Mount restart handoff: the fixed child contract must expose exact resource key,
intent and pending outcome for the owning lifecycle journal before dispatch.
An in-process uncertain singleton entry alone does not survive restart. Task5b
must reconstruct/refuse affected mount reuse from retained lifecycle evidence;
an empty new singleton or ismount is not settlement. PVS tests its local exclusion
and supplies this concrete interface; actual lifecycle journal construction stays
with5b/5e, without a new PVS workflow or global reference coordinator.

## WAITING versus new and already-active LUN operations

A queued WAITING row blocks a NEW first-LUN admission, preserving the accepted
unclosed-record barrier. Enqueue grants no effect authority and must not revoke
or prevent completion of an ALREADY-active LUN. Event admission excludes its
own and other zero-authority waiting rows while respecting admitted conflicts,
so multiple queued records do not deadlock each other. Keep these predicates
explicit rather than weakening ordinary admitted/UNKNOWN exclusions.
Tests must include actual active-LUN completion after enqueue and queued-event
admission/finish followed by first-LUN success, not only persistence. This also
verifies that enqueue serialization-counter changes do not invalidate an active
owner. No new queue scheduler or user policy decision is introduced.
