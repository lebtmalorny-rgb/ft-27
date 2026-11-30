# Task5c I3 — genuinely read-only selected connector observation

Source release to sole author lun_target_recovery from exact
25c30c067d357f47ed960b403d3efc7199de81d8. Full5c base remains db52890.
Root read complete task-5c-rereview.md: I1 closed and I2 provenance comparison/
immutable receipts plus v2/v1 adapter compatibility corrected. One new Important
I3 remains. Fix only its concrete read-only observation boundary and coverage;
no broad preparation, protocol expansion or reopening already closed designs.

## Required correction

New source/target preflight and predispatch calls to the ordinary unscoped
LibvirtDriver.get_volume_connector reach os-brick all-protocol discovery. The
installed NVMeOF getter can create hostnqn/hostid when nvme exists and files are
missing. Read the exact source chain in the full re-review; it is static proof,
not an observed native mutation or a failed runtime test.

Replace all three new observation sites (lun_target.receive_preflight and both
lun_startup current-local reads) with one bounded explicitly read-only selected
FC/iSCSI observation. Reuse existing selected identity/getter primitives only
where their concrete dependency path is truly read-only. Inspect that bounded
call graph; do not call the generic all-protocol discovery entry, invoke an
unrelated NVMe getter, ensure/create identity files, rescan/repair, or fabricate
NativeControl/native grants to satisfy a scoped collector. Missing local
identity remains a refusal, never a setup action. Keep ordinary qualified
FC/iSCSI/crypto/CDROM/legacy restoration and target-source identity separation.

Preserve the existing normalized secret-free evidence, actual receiving host/IP,
mandatory protocol initiator identity, fresh Cinder comparison, immutable
provenance, local drift checks and exact old-peer contract. This fix does not
need to change exposed evidence shape or version merely to replace an internal
collector; change versions only if an actual wire/object contract changes.
No actual target attachment workflow or generalized transport discovery.

## Meaningful verification

First demonstrate the actual collector-call boundary in a focused test with
privileged/native peers safely stubbed; no host file creation or real native
execution. After correction prove the all-protocol and unrelated NVMe getters
are never called, selected FC/iSCSI local evidence is correct, and it reaches
both actual source and target consumers (do not mock the whole new collector
away in the only positive). Keep missing/invalid selected identity refusal and
source/target local-drift controls. No new dependency installs/services.

Cover the new collector tests plus affected startup/target and selected libvirt
consumer tests using existing runner. Do not repeat entire821 or unrelated
scheduler matrix. Choose exact selectors matching the changed boundary and run
once after edits; classify all failed attempts, warnings and skipped checks.
Check changed-file syntax/E-F-W against25c30c0 and fix/full diff. Append complete
I3 report with exact commands/output/selector paths and dependency call graph to
task-5c-report.md. Keep task-5c-work.md current before long checks. Local commit
authorized; no children/push/merge/deployment/cloud/power/native actions.

Return compact commit/results/concerns. Root verifies report/raw proof, generates
full25c30c0..newHEAD package and sends same independent reviewer for bounded I3
re-review. Task5c remains unaccepted until that closure; no5d source release.
