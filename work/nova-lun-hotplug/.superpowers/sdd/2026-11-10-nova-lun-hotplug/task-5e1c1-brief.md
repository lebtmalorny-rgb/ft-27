# Task5e1c1 — protected boot inputs, policy consumption and pure transition

SOURCE RELEASED after accepted5e1b. Exact BASE
fb68b4649daec738b0373dcb435e03a02e07bfc7 on feature/lun-hotplug.
This is the first sequential part of5e1c, not a change in user-visible scope.
Later c2 owns the actual one-assembly PreparedGuest builder, c3 the real same-host
firmware observer/packaging; d/e consume these in actual start/hard/soft reboot.
There is no start/reboot/native completion in this unit.

## Read first and required result

Read this brief, task-5e1b-final-handoff.md, task-5e1c-decisions.md,
task-5e1c-boundary-preparation.md sections3/4, and
task-5e1c-release-options.md sections1/2. The latter supersedes the former's
receipt-chain alternative. Use accepted final5e1b handoff above; do not
redo predecessor source audits or broad tests. Keep the independent clone.

Implement fixed authoritative boot-input capture, a validated current-topology
consumed-policy anchor preserved by all existing actual writers, and the pure
finite current-to-desired boot transition used by the next real builder. This
must distinguish an old applied clear from a new identical clear. Preparation
cannot claim power completion, publish accepted boot, or mutate guest resources.

## Root decisions and minimal interfaces

Add one nullable Text/strict-versioned-JSON boot_policy_anchor on the current
topology, with a new expand migration and strict OVO compatibility. NULL means
legacy-uninitialized; it is different from initialized policy:null. Keep the
existing five-key machine.boot grammar unchanged. Exact initialized grammar:

    {version:1,
     policy:null|{token_id,generation,request_hash},
     publication:{token_id,owner_generation,topology_revision,boot_sha256}}

The publication revision/digest identify its historical terminal publication,
not every subsequent current topology revision. Later fixed terminal local-power
publication is the sole authority to initialize/move an anchor. No generic map
writer, extra counter, arbitrary history scan or receipt chain. In this unit,
implement exact validation/capture and preserve/reject seams; actual publication
is a named d/e dependency, never a fake terminal write to satisfy a test.

Capture/validate only the two exact referenced retained records under the
existing Instance-before-topology barrier and immutable owner/revision. Missing,
wrong-instance, corrupt, nonterminal or mismatched records conflict. Capture the
complete boot inventory separately from current storage connection bindings:
all nondeleted BDM boot identities including local image/blank/CDROM/no_device,
source/image/snapshot/name/bus/device/boot_index; NIC UUID/MAC/network; actual
image/root/kernel/default inputs; current desired PVS policy rows/receipt and
anchor. No network/filesystem/native I/O in the DB transaction. Version the
protected snapshot and wire/object floors coherently, retaining strict old-peer
refusal rather than silently reinterpreting accepted v1 before-images.

Include anchor in semantic_topology and explicit projections. Actual generic
topology updates must reject forged/omitted initialized anchors. Partial CAS,
allocation/descriptor/device-mutation writers, accepted detach boot removal and
adoption preserve the authoritative anchor. Approved removal does not unconsume
old policy. Exercise actual detach followed by subsequent capture/transition:
the same already-consumed policy must preserve current accepted boot, without
re-pending it or requiring a now-legitimately-removed selected BDM to exist.
Historical receipt integrity remains exact; current selected-device validation
is mandatory for a genuinely pending/new intent. A new request selecting a
missing device refuses. Never fabricate a current binding for the removed BDM.
Concrete chain-discovered seam is included: release_allocation must remove an
exact boot association for a managed allocation even when it has no separate
preserved_devices descriptor, as legitimate schema1 promotion retains existing
descriptors unchanged. Use the existing protected {bdm_uuid,volume_id} binding,
preserve unrelated entries/controllers/addresses/anchor, and do not pad fixtures
or infer a new identity. Cover the pure release and real promoted-shape chain.
Adoption may carry initialized anchor only with existing continuity
proof; never clear it silently. Pin exact referenced rows against any actual
archive/purge path; inspect only concrete relevant housekeeping seams. This is
not a request to add a journal housekeeping framework.

Pure finite BootTransition contains current, desired, mode, exact policy ref,
topology binding and full device bindings. No callbacks, native grants or generic
phase engine. Inputs come from protected capture and one prepared frontend plus
its generated ordinary default. The later builder provides that frontend/default
without rebuilding the whole guest. Contract and focused pure consumer tests can
be implemented now; no placeholder production start path.

- No pending intent: preserve accepted current OS/per-device boot exactly.
- Unapplied nonempty intent: resolve every selected disk/NIC exactly once,
  set device order1..N, clear OS boot and all obsolete device orders.
- Unapplied empty intent: use captured ordinary generated defaults, which can
  include OS order; clear obsolete explicit device orders. Empty is not absent.
- Already consumed intent: retain current accepted boot even if generated
  defaults drifted since an earlier clear. A new identical intent is distinct.

No silent skip for missing/duplicate/type-changed identity. Preserve firmware,
origin and all unrelated addresses. Historical policy attachment replacement
uses accepted stable identity semantics; actual current CI/attachment authority
remains independently checked. BDM boot_index is not evidence of current boot.

Legacy NULL root disposition: with no authoritative historical desired intent,
preserve qualified observed current boot and keep anchor NULL; do not call it
known-none. If deciding whether a historical intent was consumed is necessary,
refuse pending application until a fresh protected existing PVS policy update.
Extend its server-sealed binding with the observed uninitialized anchor/topology
under the current barrier and new contract so old same-order/clear receipts cannot
masquerade as fresh. No new public API or caller reset flag. A fresh desired
intent can be consumed at a later successful actual power publication. Rows,
timestamps, matching XML or missing archive records never establish history.

Implement a private pure schema1 promotion comparison if required by the
transition interface: preserve every existing controller/allocation/address;
use captured source and approved candidate plus distinct qualified post-native
live/config observations. Return only schema2 with exact boot inserted. Do not
call adopt(), invent live evidence from inactive XML, write during prepare or
introduce adopted allocations. Actual observation provenance and terminal CAS
remain d/e's obligations. Schema1 is not synonymous with BIOS.

## Tests and boundaries

TDD with actual DB/OVO/conductor capture and actual topology/PVS/adoption/detach
writers, fake only external peers. Cover no policy, replacement, clear, consumed
clear with changed defaults, new identical clear, legacy fresh-intent resolution,
all identity drift/missing/duplicate cases, exact two-reference validation,
nonboot writer preservation, migration/model sync/OVO old-peer floors. Test
schema1/2, local root/ordinary volume/LUN/NIC/CDROM and OS-vs-device exclusivity.
Do not add a bypass to seed trusted publication; fixture insertion may model
future d/e terminal rows, clearly label that it does not test actual publication.

Pure preparation must leave current topology/boot/task/power/BDMs/instance inputs
unchanged and issue no native/storage/port/imagebackend calls. Existing stop and
startup/target captured-input consumers must remain compatible through explicit
versioning; c1 does not widen stop phases or authorize start. Ordinary unrelated
device concurrency and first-LUN exclusion remain the accepted spec.

Use cached validation/run-unit.py/Python3.11 only, focused red/green then one
affected covering selection, changed-path E/F/W/in-memory compile/diff. Preserve
exact commands/raw outputs including known warnings/failures; no installs,
native host/cloud/power actions, activation, children, push/merge/deploy.
One fresh source writer after release, local commit authorized then. Report
task-5e1c1-report.md, checkpoint task-5e1c1-work.md; include exact source manifest,
contracts/versions, evidence and named remaining consumers. Independent full
BASE..HEAD review required before acceptance; full5e1c and feature remain open.
