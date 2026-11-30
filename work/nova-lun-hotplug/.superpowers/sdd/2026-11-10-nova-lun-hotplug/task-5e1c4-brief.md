# Task5e1c4 — first-attach boot capture and known restore capability

SOURCE RELEASED after accepted c3, 2026-11-15. Exact unit BASE:
178546211a6fac24e4c4fbe8e27b17b3c8c06c50. Worktree is already an independent
clone on feature/lun-hotplug; no new checkout/worktree is required. c3 authors
and reviewers are idle; this unit has the sole source writer.
Read task-5e1c2-final-handoff.md and task-5e1c3-final-handoff.md. Current contracts:
InstanceDeviceMutation1.17/MIN1.17 (a25d3db083039924d515526bd173af51), guestplan2,
service79, topology1.4, computeRPC6.12, scheduler4.6, PVS API2.108 unchanged.
This closes a concrete existing whole-c CODE gate, not additional user scope.

## Evidence and required actual chain

Read accepted c2/c3 handoffs, task-5e1c-decisions.md and the concrete source-gate
section of task-7-firmware-qualification.md. Named source facts at0344133:
- db/main/lun_hotplug.admit initializes empty schema1 with machine absent.
- Coordinator.attach calls adapter.readiness, reads BDMs, then adapter.preflight.
- lun_topology.plan captures frontend/local slots but only COPIES an already
  existing machine.boot. It does not capture a new complete boot descriptor.
- db/main/lun_hotplug.update serializes controllers/allocations/machine/
  preserved_devices, but DOES NOT WRITE schema_version even if a supplied
  topology dictionary says2. Setting it only on a Python proposed plan is not
  a durable initialization.
- c2 PreparedGuest/lun_firmware require a schema2 accepted boot descriptor.

Implement and test actual initial LUN attach -> persisted complete source/boot
identity -> missing-domain startup/resume. No fixture schema2/boot SQL shortcut
can establish this chain. Attach must keep the original VM running without
shutdown/reboot/pause/controller hot-unplug. No pending future PVS policy may be
applied or declared consumed by capturing current observed boot.

## Bounded initial source producer and writer

Capture the actual current boot/firmware origin and device/BDM associations from
separately observed live and persistent XML with protected current instance,
complete local/volume/CDROM/NIC identity under the actual attach owner. Require
agreement and stable owner/inputs before sealing; image/BDM/host/node/revision or
source disagreement refuses before attachment/storage/controller effects.
Reuse finite existing lun_boot and c2 source-slot semantics; do not infer boot
from future desired BDM order or synthesize historical source XML.

A narrowly named initial source/boot writer may initialize ONLY the originally
empty topology under its actual first-attach operation, with exact allowed
fields and protected observations/inputs. Establish the precise immutable
input/observation binding and verify it in DB; generic topology update must not
gain arbitrary schema/boot mutation authority. Record actual schema2 in DB/OVO,
not merely the local planned dictionary. Preserve boot_policy_anchor NULL for
initial unknown/unconsumed policy history. Existing initialized anchors and
established topologies must be preserved.

Distinguish initial empty placeholder initialization from promotion of an
established schema1 topology. c1's legacy promotion requires its own real
qualified native completion; this task must not turn adoption or a read-only
observation into fabricated lifecycle success. For established schema1 lacking
required history, use the existing authorized capture/adoption/lifecycle rule
only when its real evidence exists, otherwise refuse explicitly before effects.
No silent all-legacy success or automatic power transition to obtain evidence.

Named initial-refusal integration risk: at0344133 startup._topology in
nova/db/main/startup.py rejects an existing topology with no machine, whereas
first admission already creates that empty row. Thus known incompatibility
before any attach effect must not strand an originally ordinary VM behind a
new empty/unqualified managed placeholder. Exercise actual failed first attach
followed by its ordinary lifecycle admission/startup path. Preserve operation
history/idempotency and exact ownership; any bounded initial-placeholder
retirement must prove it is still the original empty initialization and no
effect has been dispatched. Never delete an established topology, controller,
allocation, accepted boot/anchor, or evidence of an uncertain effect. Resolve
the concrete initial-candidate/observer/terminal writer sequence in the work
checkpoint; no generic row-deletion or recovery bypass.

## Known restore readiness before new LUN effects

The actual source producer must qualify required known restore capabilities for
the captured VM before new controller/storage attachment effects. For UEFI use
the real accepted c3 observer/protected-input chain and current file/config/
principal evidence; make any needed first-attach purpose an exact finite peer
of the existing startup observer, not arbitrary client topology/path authority.
BIOS no-files positive remains real. Missing mandatory provider/unsupported
known profile refuses before hotplug effects. No trial boot, file repair or
security disabling. Distinguish these known incompatibilities from unforeseeable
later external file/config/permission drift.

Adoption must have the same known-compatibility boundary for taking an existing
LUN under lifecycle management, preserving full original XML/device addresses
and mutable NVRAM. An already accepted topology must retain its current source
bindings, anchor and safe detach/recovery when new-attach flags are off.

## Tests/report and scope

TDD actual API/coordinator/adapter/DB/OVO/conductor publishers and c2 startup
consumer, fake external libvirt/Cinder/kernel/storage only. Required chain uses
actual publication, not direct fixture update of machine/schema/boot. Cover new
BIOS firstattach and qualified same-host UEFI, ordinary local root/volume/CDROM/
multipleephemerals, source-order capture, actual detach coexistence, same owner
and no effect before refusal. Test live/config/BDM divergence, stale owner/
revision/host, missing provider and unsupported profile, attempted reinitialize
of existing topology/anchor, pending future policy unchanged, and feature flags.
Explicitly name any bounded intermediate fixture in evidence; do not conflate
separate tests into an unrun full transaction.

Use existing cached TDD recorder from first run, focused tests then one affected
cover, changed-path E/F/W/compile and full original unit diffcheck. No full Nova,
dependency installs, children, real sockets/native/host/cloud/power/security
operations, push/merge/deploy or feature activation. Local commit only at release.
Write task-5e1c4-work.md and full task-5e1c4-report.md with exact initial producer/
writer/immutable bindings, actual API/storage/boot sequence, versions, evidence,
manifest/commit and remaining d/e/native/lifecycle gates. Independent full-unit
review before wholec acceptance. Raise a concrete authority/schema conflict to
root rather than broadening a generic grant/metadata workflow.

## Source-release workflow and immutable original range

Before substantial production edits, checkpoint the precise initial protected
source/candidate -> known capability -> schema2 publication -> native attach ->
terminal/failed-placeholder sequence in task-5e1c4-work.md and send root a short
concrete proposal. Resolve any circular candidate/observer authority or schema
conflict with root; continue independent test preparation meanwhile. Use actual
first-attach journal ownership and adoption mutation ownership as applicable,
not a startup-shaped token. No user permission question for already authorized
local work. The original unit BASE stays1785462 even if this unit has several
commits; root reviews the entire range. Source changes/tests/commits are local
and authorized within the original scope. No children; fresh independent review
is root-owned. Full report includes exact commands from FIRST test and every
failure/correction, not reconstructed success. Return only status/commits/short
verified test summary/concerns/report path after work, not a self-acceptance.

## Root disposition of initial concrete sequence

Root read complete task-5e1c4-work.md and approved protected immutable candidate
receipt plus finite initial_lun_attach/lun_adoption observer purposes. Candidate
contains separately observed live/config source and complete protected inputs;
it is not accepted topology or native completion. Observer independently reads
protected candidate and matches current running/persistent domain observations.

Refinement: complete known read-only readiness/topology/controller-slot preflight
BEFORE initial accepted schema2 publication. The proposed publish-then-preflight
order could leave an originally ordinary VM managed after known no-slot refusal
with zero effects. Plan from protected candidate as needed, then publish through
the narrow writer before existing effects; no peer calls under SQL transaction.
Never retire published/established topology to conceal a later outcome.

Original-empty marker is internal admission-only data; preserve tenant normalized
request/idempotency hash. Generic whole-map observations/action_receipts updates
must not remove/overwrite reserved marker/candidate. Bind publication to exact
candidate/owner/currentrevision/host/node/cell/fullinputs and capability purpose/
nonce/incarnation. Keep independent live/config reads, original source slots,
NULL initial anchor and separate public adoption preview digest. Add real known
no-slot/unsupported first-preflight refusal -> ordinary lifecycle control beside
flag refusal, and reserved whole-map overwrite/removal negative controls.

Source work may proceed on this refined sequence. New OVO/old-peer contracts
must follow actual added surface; the unreleased PVS API version stays2.108.
First recorded RED independently reproduced schema1 after actual firstattach
and ordinary startup conflict after flag refusal; preserve those raw outcomes.

## Root-approved new-source compatibility contract

New attach readiness advertises exact initial_source_version=1; actual API
requires it before journal admission, with strict missing/wrong version refusal.
This is a finite code-contract capability, not per-VM readiness or a tenant field.
Actual protected candidate and known firmware eligibility remain mandatory.
Global service80 and adoption floor80, VolumeHotplugOperation1.2/MIN1.2 and
InstanceDeviceMutation1.18/MIN1.18 are approved for the added surfaces. Compute
RPC remains6.12 if its actual signature/envelope is unchanged. PVS API2.108 stays.
Test API pre-admission refusal and direct executor/adoption bypasses; old peers
must refuse rather than discard authority. Preserve safe existing-topology
detach/restore when new-attach flags are off. Version advertisement is not proof
of all-writer/old-queue exclusion or native qualification.

Shared minimum-version seam: InstanceDeviceMutation MIN1.18 applies beyond the
new methods. Verify existing startup/target/local-power readiness/capability
consumers derive or explicitly enforce the compatible minimum before effects;
old1.17/service79 must not be admitted to a later incompatible wire operation.
Use the named existing gates/old-peer selectors in the affected cover, report
unchanged derived checks when sufficient, and do not broaden into unfinished
lifecycle implementations merely for this check.

## Root-approved shared readiness correction

Author RED5 proved the existing guest_plan floor79, target floor74, local_power
floor77 and offloaded producer gate are not derived from the new OVO minimum.
Their narrow compatible service floors must become80. Do not expand unfinished
lifecycle bodies. Root checked require_local_stop: actual manager returns1 and
produce_stop accepts exact1 before admission. Change this finite readiness reply
to exact integer2, preferably a purpose-named constant separate from operation/
snapshot versions; producer must require2. RPC call signature6.12 may remain.
An actual old peer returning1 must refuse before admission even when its Service
record advertises80. Service floor and actual peer code contract are independent;
scalar2 is not native/all-writer/old-queue proof. Preserve safe flag-off paths.

The introduced source-generation drift guard must account exactly the existing
+1 from its own instance_barrier and advance only a protected internal cursor.
Candidate/input/digest contents stay immutable, generic updates cannot overwrite
or reset the cursor, failed action rolls back its advancement, and an intervening
external generation increment still refuses. Do not merely rebase to current.
Author16/16 correction evidence remains a focused selection, not the final cover.

## Root cell-binding disposition after actual integration

NEW initial-source acceptance and adoption require fresh authoritative Instance/
Host/Cell mappings plus actual serving manager/engine for BIOS AND file firmware.
Persist real non-null candidate cell_uuid and revalidate at finite publication
boundaries. Reuse accepted firmware.serving outside writer TX, then current-basis/
actual bind check inside; preserve exact mapping URL/cache semantics. No caller
cell marker, context retargeting or API mapping reads under held cell writer.
C3 file_topology conditional applies to its existing-topology restore scope, not
new management acceptance. Existing BIOS/no-file startup remains unchanged and
independent of observer/helper; only new producer needs these mappings. Legitimate
API mapping fixtures should supply them; add BIOS wrong-engine and same-UUID
mapping-drift refusals with no publication/effects.

Evidence: initial affected-cover683 had3failures+18errors and concurrent formatting
and a test-helper assertion change. Preserve it as an intermediate mixed run,
record exactly which edits occurred during it; never call it a final frozen green
cover. After concrete failed-fixture fixes and new BIOS-cell semantic changes,
finish edits then run a FROZEN focused affected selection: original21 failures,
cell controls, actual BIOS/UEFI/adoption chains, shared gates and final code/source
provenance/private-status-helper checks. No unrelated683 repeat or claiming old
cases were rerun; additional named changed-code coverage is allowed when needed.
