# Task5e sequential implementation/review units

Root execution decomposition only, prepared while Task5d correction is active.
No5e source release yet. All requirements in task-5e-brief.md/preparation and
accepted original Task5 design remain mandatory. This divides implementation
and review, not user-visible scope. One source writer per released unit; fresh
author per unit, same author handles its review fixes. No broad preparation
repeat. Root pins actual accepted5d HEAD/contracts before the first release.

## 5e1 — local stop/start and soft/hard reboot

Implement concrete managed API→RPC→manager→libvirt power requests using existing
durable admission/one-use execution/worker accounting and purpose-specific
local transitions. Include fixed shared lifecycle machinery only as required by
these actual callers; no arbitrary state/phase/values engine. Reconcile the old
lifecycle_stop placeholder with actual POWERING_OFF semantics. Preserve task,
owner/host/revision and actual native-generation exclusion through nested helpers.

Positive soft reboot, settled soft→hard fallback, hard reboot, stop/already-off
and stopped start; implicit timeout/uncertainty never authorizes fallback/power.
Actual metadata/mount/BDM/config writes and wrappers must consume the same owner.
Stable complete frontend/WWID/schema1+schema2, flagoff restoration, protected
current boot and explicitly requested future PVS policy transition are required.
Publish changed boot descriptor only under exact policy/topology/device bindings
and lifecycle completion. Same-host BIOS/UEFI positives and file/config readiness
must be qualified where used; do not silently convert origin equality into file
ownership proof. Cross-host resource producer remains5e3/f/g/h.

Tests reach actual producers/receivers/native peers and real DB/conductor, both
admission orders, stale/lost requests, unknown soft attempt/nohardfallback,
wrongWWID/no use, incompatible input/no first effect, retained other devices and
unmanaged behavior. Source-scoped acceptance of5e1 is not full5e acceptance.

## 5e2 — local rebuild and rescue/unrescue

Consume accepted5e1 machinery; implement actual image/metadata/task/attachment
producer transitions and existing normal helpers. Active/stopped rebuild with
protected replacement attachment and stable layout/WWID; stopped result remains
within one parent invocation. Rescue gets finite protected temporary disk/boot
overlay; unrescue uses protected original descriptor and fresh backend validation,
not untrusted saved XML. Admit/check before image/file/Cinder/power effects.
All success/uncertainty/cleanup/bypass cases in original5e preparation still apply.

## 5e3 — shelve, offload and retained/offloaded unshelve

Wire actual API/conductor task transitions, image snapshot, mount, exact source
capture/retirement, attachment producer and host clearing/assignment. Retained
and hostless same-cell positive paths; protected target qualification/connector/
attachment provenance and firmware/NVRAM resource preparation before actual use.
Do not let read-only preflight demand prior effectful preparation. Consume5c's
conductor/source-cell and target contracts, extend fixed receipts for actual
boot-resource readiness, no raw caller boolean/path authority. Source cleanup
uses original resources and positive safe deletion or protected retention/transfer.
Automatic offload nested after explicit shelve remains in the same invocation;
unknown spawn/cleanup never releases resources through old exception branches.

## 5e4 — completed-topology deletion and soft-delete/restore/reclaim

Account exact domain I/O cessation before native disconnect and Cinder cleanup,
normal/force/downhost/hostless/delete bypasses, soft-delete/restore/reclaim and
atomic final retirement retaining history. Close all three suppression traps
from original preparation. DOTfalse LUN survives; ordinary sibling DOT remains.
Use original source resources for post-delete cleanup, guarded files/bootresource
retention/transfer, no current destination BDM substitution. Positive verified
offloaded/excluded-source cases and service-down-only refusal; consume existing
or later5h/6 verified exclusion/settlement boundary without inventing fencing.
If5h/6 evidence producer is not implemented yet, name exact dependency and keep
it mandatory; do not claim full supported downhost path based on a fixture alone.

## Unit completion and final5e gate

Each unit has own recorded BASE, task brief, actual covering tests/report and
independent full-unit review. Keep cross-unit handoffs concrete in progress.md.
No skipped mandatory scenario may disappear between briefs. After5e4, reconcile
the entire original5e lifecycle/delete matrix against accepted units before
marking5e complete.5f/g/h/6/7 remain mandatory and separately reviewed. Full
branch review only at final7. No cloud/deployment/activation authorized.

Mandatory OPEN regression handoff: task-5e4-open-regressions.md records actual unmanaged delete nested-UUID-lock hang found in full legacy test_stop cleanup. Must close with source fix and original selector before5e4/final feature completion; stop-only alternatives do not count as that test passing.
