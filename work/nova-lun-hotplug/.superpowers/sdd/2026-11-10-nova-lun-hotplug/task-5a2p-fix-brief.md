# Task5a2p combined review corrections

Read this first. Base for this fix is
`769cd860f6e927acf1e25fca2d8e72baf9dba0da`; task base remains
`4302e7a7ed7472605ede0d3691e01fa6c0ae3fc1`.
Read the complete `task-5a2p-review.md`. The original task brief and its root
clarifications remain binding. Root checked the cited predicates and native
locks; I1/I2 are real regressions against approved behavior, with no plan
contradiction requiring a user choice.

You are the sole source/test writer. Fix the three Important findings in one
combined batch, with focused RED/GREEN tests and scoped local commit(s).
No child agents, dependency changes/installs, cloud/native/power actions,
push/merge, global monkeypatch, or forced tracking of ignored SDD artifacts.

## I1: operation-specific share references

Separate safe positive allow/reuse from proof required for final deny. An
ordinary stopped VM on host A must be able to create/reuse its configured-IP
NFS rule when an unrelated settled mapping exists on host B. Retain exact
same-rule pending/DISPATCHED/UNKNOWN exclusion and the unqualified final-deny
boundary. Do not merely suppress every reference check for allow.

For qualified deny, any exclusion of a different principal must be tied to the
explicit administrator exclusive-host contract; cell-local current host/IP
observations alone cannot prove global exclusivity. Historical effect intent
must not disappear merely because a VM's current host changed. Reuse existing
durable intent/principal evidence; no global reference coordinator or new
Manila platform. Preserve same-rule shared users and exact reference recheck
with completion. Add positive multi-host allow and reuse, pending same-rule
refusal, and retain qualified/unqualified deny regressions.

## I2: independent unmanaged devices

Replace unconditional all-PVS/event instance exclusion with exact resource
claims for unmanaged VMs, symmetric in both admission orders. Retain exclusive
managed/started-LUN topology and genuinely instance-wide policy/lifecycle
operations. Boot-order replacement may remain instance-wide because its
validated attached-device set and atomic replacement cover that scope; explain
the actual boundary. Per-share/per-volume/per-port operations must not become
instance-wide solely because they are PVS or trusted events.

WAITING still blocks a NEW first LUN, grants no execution authority, and cannot
invalidate an already active LUN's completion. Conflicting UNKNOWN work remains
held. Event admit must respect actual resource conflicts, not every open row.
Consider fixed-IP operations whose actual admitted claim may cover more than
one port; do not invent disjointness where no fixed claim exists.

Correct native path lock/proof scope too: deleted VIF and extension currently
take unconditional instance locks. Reuse accepted target-specific unmanaged
proof/metadata rules (`target_v1`, `disk_target_v1` where applicable), while
managed topology stays exclusive. Do not remove locks yet retain whole-domain
proofs which reject a valid independent completion. No broad refactor/new
workflow abstraction.

Tests must exercise real DB/OVO admission in both orders, same-resource refusal,
and actual native/helper/typed receipt completion for independent devices in
both completion orders (extension A versus ordinary volume B and/or NIC as
appropriate, deleted VIF versus unrelated storage). Preserve WAITING/first-LUN,
active-LUN finish, host ABA and unknown-redelivery tests. Cover these in
`nova/tests/unit/compute/test_pvs_mutation.py`, relevant
`nova/tests/unit/compute/test_network_mutation.py`, and
`nova/tests/unit/db/main/test_device_mutation_concurrency.py` as needed; reuse
existing real fixtures and deterministic peers rather than mocked admission.

## I3: established style

Fix all 340 introduced E/F/W findings using the same cached checker and ignore
policy recorded in your style report. No new blanket ignores or dependency
edits. Six exact unchanged F824 warnings in `nova/privsep/fs.py` remain baseline;
report them separately. SQLAlchemy comparisons flagged E711 must use SQL
expressions such as `.is_(None)`, never Python `is None` inside query filters.
Formatting-only bulk changes should preserve AST; semantic query changes need
covering regression tests. Existing standalone-venv F811 is a separate tool
result and not a reason to relax the established checker.

## Evidence and handoff

Write full report to `task-5a2p-fix-report.md` with exact commands, output tails,
RED/GREEN counts, changed files, commits, current versions/hash, warning
classification, and any remaining concerns. Keep M1 dependency warnings
explicitly classified; no global suppression. Run covering PVS/network/DB
concurrency/object tests for the semantic changes, selected affected legacy
cases only when changed, then the established full task changed-file style
check, AST and git diff --check. Do not rerun unrelated broad suites.

Before returning DONE, report the exact resource-claim/native-proof rules and
the NFS principal/reference rules so the reviewer can assess the fixes. Return
only status, commit(s), one-line validation summary and report path. PVS is not
accepted until independent targeted re-review. Final5a2z remains unreleased.
