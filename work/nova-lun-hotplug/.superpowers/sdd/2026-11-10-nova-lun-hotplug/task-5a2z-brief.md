# Task5a2 final closure — real dispatch, LUN connector reuse and disposition

## Current source release (2026-11-13)

Root accepts the complete PVS range4302e7a..4a47365 after full review and
targeted re-review closed I1/I2/I3. Exact implementation base is
`4a4736572f8a77619e748218c58cd3a89d29f2aa`. Storage is accepted through5f39d99,
network through4302e7a. This supersedes preparation-only wording in the older
readiness/native/admin notes. `lun_wire_executor` is now the sole source/test
writer for the complete final5a2z scope. Implement, validate, self-review and
commit locally; no children, dependency installs/changes, cloud/native/power
actions, push/merge or force-tracked SDD evidence. Reports/logs remain ignored.

Read `task-5a2z-pvs-handoff.md` for the accepted predecessor versions and exact
receiver/factory/discovery contracts, then your existing readiness notes and
the native/admin companions. Root explicitly releases this source work now;
the snapshot in that handoff is accepted. Preserve unmanaged exact-resource
concurrency, managed exclusivity, ownerless WAITING and no-effect cancellation.
The initial prepared core LUN RED slice is still first; complete the entire
native/wire/admin scope, not just that checkpoint. Final report is
`task-5a2z-report.md`: exact commands/output, commits, interfaces/version hashes,
route matrix, warning classification and remaining qualification boundaries.
Independent full task review is required before acceptance. All later5b–h/6/7
tasks remain mandatory and no source support claim means deployed readiness.

Read task-5a2-brief.md first; it remains the authoritative complete route and
acceptance checklist. Read each accepted package report and current interfaces,
not these preparation-time method line numbers, before source release.

## Concrete output

1. Freeze the actual complete token-aware compute wire contract. Current
   accepted public baseline is service70/RPC6.6; planned next slots71/6.7 must
   be rechecked after packages. Route the real API producers through the typed
   execute_device_mutation RPC, keeping reserve synchronous, ordinary final
   volume attach/detach asynchronous, NIC attach synchronous and NIC detach
   asynchronous. Fixed steps resolve authoritative stored input; no arbitrary
   handler/method/kwargs accepted from callers. Keep source-host, exact handoff
   generation and old-service refusal through serialized conductor and compute
   SQL-disabled execution. No dropped token/version fallback.
2. Complete real receiver selection and activation qualification for all routes
   in the parent wiring map. Direct legacy receiver/helper entry cannot bypass
   an activated contract or a managed instance's ownership. Unactivated
   unmanaged hosts keep old behavior. Disabling NEW LUN attach does not disable
   retained ordinary tokens, managed detach/restoration or safe disposition.
   Feature qualification includes installed adapter signatures/versions and
   supported selected backends; service version alone is not proof.
3. Reuse reviewed FC/iSCSI storage_adapters in the actual LUN
   NativeAdapter.execute_connection path. Current code calls a cached legacy
   volume driver; that does not close nested retries/cleanup/workers. Preserve
   the existing LUN flow and repository, exact immutable connection intent,
   before_send guard, identity/WWID and overlap checks. No fake ordinary BDM
   token. Construct a retained native invocation scope only at the winning
   run_phase dispatch; never from a persisted DISPATCHED/UNKNOWN row.
4. Expose the already implemented no-inflight administrative dispositions
   through an authenticated, cell/instance/token-bound existing admin surface.
   Coordinate Task6's packaged CLI/API so this does not become a second client
   or promise remote-UNKNOWN recovery. Show is saved-state only; cancel/revoke
   closes only the supported never-effectful/no-inflight cases. Confirmed
   allocated resources remain retained until explicit granted cleanup.
   Reconcile can finalize only a completely confirmed receipt chain with its
   verified invariant. expected_revision and stable action key are mandatory
   for mutations; safe output contains no CI, XML, native plans or secrets.
5. Audit the explicit parent wiring checklist against actual final consumers.
   Record concrete lifecycle-owned boundaries delegated to5b–h; don't pretend
   their bodies already exist. All5 source integration and runtime qualification
   remain required before feature activation. This closure does not mark5 done.

## Native scope handoff

Read `task-5a2z-native-handoff.md` for the accepted storage factory inputs,
minimal winning-dispatch lifetime/control contract, disconnect conjunction and
actual core FC/iSCSI RED matrix. Its names must be reconciled with accepted NIC
shared control. Retained native-only boundaries do not require a new per-command
RPC queue; genuinely RPCful work stays on the owner native thread.

The storage package currently uses native_call, check_native, mark_incomplete
(sticky uncertainty) and worker accounting on an invocation-owned object.
Extract only the shared native control needed by these real consumers if
necessary; retain ordinary-specific local receipts in their existing class.
Short original-native mutex sections may not yield or issue RPC. Marshal
RPCful fresh authority checks to the owner native thread. Join/account every
worker before normal confirmation; a prior uncertain call cannot be erased by
later success, matching XML or helper return. The LUN journal's existing
DISPATCHED state remains held throughout the helper, with no second workflow.

Current source inspected: nova/compute/lun_hotplug.py:_Execution.run_phase
seals then dispatches before send and confirms after observation.
NativeAdapter.execute_connection validates immutable connection intent and
calls before_send before its selected driver. Nova-side scope must span those
actual FC/iSCSI bodies and propagate nested uncertainty to retained phase
ownership. Never relax LUN encryption/multiattach exclusion or normal ordinary
readonly/encrypted/native behavior to share an adapter.

## Acceptance evidence

- Real API→serialized RPC/OVO→winning receiver→real native adapter/helper→
  final DB finish for storage, NIC and local/event consumers; delayed reserve
  and final delivery, duplicates, failed handoff, old-service rejection and
  stale owner preserve exact counts and resources. No production selector is
  left closed or replaced only by a test fixture.
- Actual core LUN attach AND detach exercise installed selected os-brick
  FC/iSCSI bodies with syscall peers. Include successful single/multipath,
  first command reply loss, late worker and nested cleanup suppression; assert
  zero repeats/compensation, settled workers and retained durable guard.
  Recheck actual disconnect absence proof before attachment deletion.
- Direct legacy entry while a managed/activated token owns the instance cannot
  mutate; observation-only and admitted unactivated legacy behavior still pass.
  Frozen service/OVO/RPC hashes and compatibility tests reject lossy downgrade.
- Admin queued no-effect cancel, old API sender before versus after grant,
  lost final reply reconcile exactly once, resources-retained revoked state,
  stale revision/wrong cell/project/role/key and honest UNKNOWN refusal.
- Review all supplied package evidence; run one combined affected selection
  after final changes, not repeated broad suites on unchanged packages. Use
  bounded runner/provenance and independent scoped full-closure review.

Rollout documentation must require all writers upgraded and pre-upgrade queued
work drained/settled. No version check can retroactively create missing receipt
authority. Local tests are not Linux/QEMU/SAN/deployed HA proof.

## Ordinary administrator surface clarification

Read `task-5a2z-admin-notes.md` for the existing management/cell seams and the
current revoke contract's stable expected-owner replay requirement.

Use the narrow `nova-manage device_mutation` command group approved in the5a
foundation handoff. This means the normal privileged Nova management context
and configured cell access, explicit cell/instance/token binding and a bounded
safe output projection. Reuse the existing scoped `list_open` for safe discovery
by instance before token-specific actions; ordinary API responses contain no
public token. Implement saved-state show, safe no-inflight
cancel/revoke and the described all-confirmed reconciliation disposition; no
generic SQL or arbitrary writer, forced UNKNOWN release or tenant token API.
Validate supplied expected revision and stable action key for mutations.
Ordinary no-inflight disposition does not need a second HTTP/client family.

Task6's existing packaged Keystone client handoff concerns the planned LUN
reconcile/resume/recover HTTP actions and their linked operation responses.
Keep these operator surfaces explicit in final documentation; neither one
substitutes for the other's mandatory positive cases. This clarification
reuses the existing recorded decision, without adding a new user choice.

PVS WAITING discovery handoff: consume the accepted PVS repository/OVO method
and owner shape for all inspectable unclosed events. An execution `_open` filter
excluding WAITING must not silently hide queued/stale records from nova-manage
discovery by explicit cell/instance/project. Event APIs do not return their
internal token IDs. Preserve bounded safe projections and exact authorization;
include no-effect unadmitted cancellation using the real record/receipt contract,
never reconstitute effect authority or add a public HTTP token family.
