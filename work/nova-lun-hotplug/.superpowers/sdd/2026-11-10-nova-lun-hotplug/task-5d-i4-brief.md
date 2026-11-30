# Task5d I4 — fresh serving DB identity independent of UUID cache

Source RELEASE to same sole author lun_adoption_executor from exact
2ba5d9b7d242eaa7f07938972c6c96e9e0a96678. Full5d BASE686b8a4 remains.
Read complete task-5d-i2-i3-review.md. Root read it fully: I1/I2/I3/M2 closed;
sole new ImportantI4, no Critical. Same reviewer idle for later fullfix review.
No5dacceptance or5e release; this is one bounded serving-authority correction.

## Required correction

_serving_cell currently freshly reads CellMapping but obtains expected engine
via set_target_cell whose cache is UUID-only. Same-engine equality can therefore
accept an old engine even after authoritative database_connection changed.
Reviewer refined one-case actual helper probe has successful baseline, persisted
same-UUID mapping change, fresh mapping mismatch and cachedengine==servingengine;
helper returns obsolete engine instead of conflict. Earlier import-order failure
and nondiagnostic conductor refusal are separately retained, not other proofs.

Validate actual serving DB identity against the CURRENT resolved authoritative
mapping URL/identity independently of UUID-only cache reuse before accepting any
same-engine shortcut. Validate a cached expected engine against that current
mapping too where used. URL parsing/comparison must stay bounded and internal;
invalid/missing identity refuses with fixed safe conflict, no credential/URL
output or arbitrary URI dereference. Do not change global CELL_CACHE semantics,
RequestContext serialization, retarget a serving write, create a new platform/
table, or refresh a cache to disguise that current writer is the wrong database.

Retain distinct independent SQLite-engine refusal, exact non-SQLite URL/parameter
identity and conservative alias qualification, actual writer selection/SQLdisabled,
API mapping reads outside held cell writer transaction, original-manager pin and
inside-TX bind recheck, all owner/revision/target/node/provider checks and all
receipt-progression wrapper coverage. Existing complete-BDM/proposal/boot fixes
must stay intact. No new lifecycle scope or wire bump unless actually necessary.

## Real regression proof

Add actual warm-cache/same-cell-UUID mapping-change refusal after a successful
unchanged-mapping baseline. Verify no destination/phase/local-receipt/revision
change on refusal at the real writer boundary, alongside actual helper check.
Retain real conductor SQL-disabled lost-marker positive, wrong serving DB and
source/target/instance mapping controls. No mocked serving guard, API mapping
getter, engine URL or fabricated authority. Prewarm using the actual context
path. Existing CellDatabases may use logical names differing from actual SQLite
engine URLs; do not weaken production validation to fit those names. Make the
positive fixture represent a genuinely matching mapping/engine (or isolated
real SQLite setup) and explain the adjustment. Current-mapping mismatch must
remain observable independently of that fixture convention.

True focused RED→GREEN and one covering target module/changed helper regression
selection are enough if no further issue. No earlier whole82/268/100 rerun,
no native/cloud/power, dependencies, child agents, push/merge/activation.
Use cached runner and existing warning profile, sync tpool only fake peers.

Append complete I4 report to task-5d-report.md with exact identity algorithm,
consumer continuity, supported/held URL semantics, actual raw commands/results
and every failed/fixture attempt, changed manifest and final commit/parent.
Keep task-5d-work.md current. Changed-path fullstyle/compile/fix+fulltaskdiff,
localcommit authorized. Root reads report/rawproof then same reviewer checks
entire2ba5d9b..newHEAD. No acceptance until I4closure and existing handoffs remain
explicit; no further user mechanism question is needed.

Latest actual writer-proof refinement: prior conductor-refusal fixture supplied
raw connector instead of required connector_evidence envelope and could refuse
for that unrelated reason. Author must use actual existing connector_evidence
helper, prove successful delegate baseline, then change persisted same-UUID DB
mapping and require target_claim refusal with full receipt/revision unchanged.
Correct all mapping-negative inputs to valid envelopes; retain exact earlier
nondiagnostic classification. No storage-contract production change is needed.
