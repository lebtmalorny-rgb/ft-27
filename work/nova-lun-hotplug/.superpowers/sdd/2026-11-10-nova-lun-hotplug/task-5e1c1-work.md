# Task5e1c1 work checkpoint

BASE fb68b4649daec738b0373dcb435e03a02e07bfc7; existing isolated clone.
Read required brief, final5e1b handoff, root decisions, preparation3/4 and release1/2.
Scope: boot anchor/capture/versioning, strict pure transition. No native/terminal
publication, no builders/provider implementation, no feature acceptance.

Sequence: failing DB/OVO anchor and full-capture tests; minimal producer/writer
changes; failing pure transition cases and implementation; affected cover once;
changed-path E/F/W/compile/diff; detailed report and local commit.

Current: inspected concrete DB capture, PVS sealing, topology/adoption writers,
OVO floors and archive/purge seams. Retained journal tables lack deleted columns,
shadow tables and instance FKs; verify actual archiver selection before final.

## Implementation milestone (2026-11-13)

Implemented migration d8f6a4c1239e; Topology1.2 strict nullable anchor;
InstanceDeviceMutation1.14, service77/compute6.12; local-power snapshot2 with
full BDM/NIC/default identity+system metadata; exact referenced terminal and
policy record resolver; PVS request2/context1 sealed under actual writer checks;
generic topology rejection, semantic projections and actual adoption continuity.
Pure BootTransition and bounded schema1 comparison have no publisher/native call.

Focused evidence currently in /tmp/task5e1c1-*.log, retained for report copy:
red1: 3 tests, 1failure/2errors (two initial fixture issues separately corrected);
red1c: capture v2 assertion failure; green1b:3pass.
red2b:2fail (missing reference accepted, fresh request still v1); green2:7pass.
red3: fixture PolicyFixture collision; red3b:10 actual missing-function failures
with implementation temporarily removed; green3b:10pass. Full raw outputs kept.
red4:2fail (OVO malformed accepted, old service floor); green4:11pass.
red5:2fail (adoption omitted anchor/changed boot accepted); green5:3pass.
red6:4fail (missing promotion comparison); green6:4pass.
retention:2pass (actual archive/purge and exact policy/publication captures).
writers: detach positive passed, NIC fixture omitted seed; writers2:1pass after
fixing only misplaced fixture seed. Actual detach removes boot association while
preserving anchor; actual NIC attach/detach descriptor writers preserve anchor.
ovo: expected fingerprints changed; expected versions/hashes updated;
red7:1fail (latest policy sealed-intent corruption accepted); green7:2pass
(policy corruption refused and actual object hash check).

No covering selection yet. Next: remaining consumer controls and exact strictness,
then one affected cover, changed-path E/F/W/compile/diff. No source acceptance.

## Pre-cover milestone

Root clarification incorporated: consumed policy is historical and has explicit
current_binding=None; pending/new policy still resolves every selected identity.
Actual PVS -> fixture future terminal publication -> actual detach -> capture ->
pure transition passes, including removed-device new-token rejection.
Initial real chain needs_reconciliation exposed release_allocation missing boot
removal when managed allocation has no preserved descriptor; pure red confirmed.
Root approved exact BDM/volume association correction. green9-10=17pass.

Bounded anchor_records captures exact terminal row identities/revisions plus
publication payload/policy content hashes, without copying any older local-power
before-image chain. PVS v2 seal now checks the observed context in its actual
instance-first transaction; preview performs no topology-first lock. red11=2fail,
green11=2pass. Actual raw JSON and nested OVO corruption red8=1fail/1error,
green8=2pass. Actual DB capture->pure clear plus malformed publication JSON and
schema1 UEFI pure positive: integration1=3pass. No native UEFI provider proof.

Changed-path E/F/W initial failures were formatting only; repaired before cover.
One affected selection will include current stop/capture, PVS boot producers,
actual anchor-preserving writers, pure topology/release, OVO/migration/service,
and selected existing startup/target controls. No old264/fullNova rerun.


## Final verification milestone

One affected cover231/33.412s:228pass +3 PVS fixture errors. Original cover.log
retained. Source inspection: old PVS fixture lacked compute Service required by
existing first-LUN publication barrier; not independently BASE-proven. Added
only that fixture row, reran selected7PVS:7pass/0.630s. No wholecover rerun.
Final31-path configured E/F/W0, in-memory Python3.11 compile0, diffcheck0.
Report task-5e1c1-report.md includes exact source manifest, contracts/floors,
terminal future grammar, named consumers, raw evidence/index and remaining gates.
Source ready for local commit and independent fullBASE..HEAD review; not accepted.

Local source commit: `32301989bb10fecb2c4fd1bded2bc4c8d186c570`; awaiting independent review.
