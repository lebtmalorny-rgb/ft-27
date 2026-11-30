# Task 5e1a I1 independent re-review

## Spec compliance

**Verdict: compliant. I1 is closed at the source/ORM level.** The five-line production change acquires the Instance row lock before reading its populated state and before entering the existing topology/snapshot path. Capture remains before the original counter/task changes; the non-local-power branch retains its existing behavior. Evidence: `nova/db/main/device_mutation.py:55-84`.

Reviewed fix BASE `edb87093b54c99fc3b0ff5fe6124f48c74433b91` through HEAD `294ff14ec84b56dedd286ebf203aaf5d45b34603`; original task BASE remains `1fe710bb5484e12afa41972f48d04e196bdafcef`. The prior bounded functional verdict and cross-task exclusions remain in force. This approval covers the finite admission/accessor foundation with I1 corrected, not actual stop/start/reboot support.

**Cannot verify from this diff:** real MySQL/MariaDB/PostgreSQL row scheduling, Galera routing, both concurrent interleavings, native/SAN/guest behavior, or the later lifecycle receiver/effect units. Task7 backend qualification remains required. SQLite execution plus dialect compilation is explicitly not a backend deadlock-elimination result (`nova/tests/unit/compute/test_lun_local_power.py:507-513`; report I1 appendix, “Focused proof and limits”).

## Strengths

- **Correct acquisition order with the original before-image.** `with_for_update()` is conditional and applied to the existing `populate_existing()` query before `first()`. The new code neither increments the counter early nor shifts capture after the task change, and it introduces no retry blanket, new writer abstraction or external call (`nova/db/main/device_mutation.py:63-84`). The previous review established the existing opposing path's Instance → topology order; the fix now matches it.
- **The regression observes real executed statements.** The scoped `before_execute` listener inspects statements submitted by the real selected writer engine, including transaction state and lock intent, compiles those same statements for MySQL/PostgreSQL, and removes itself in `finally`. It does not replace the query or journal with mocks (`nova/tests/unit/compute/test_lun_local_power.py:24-60`).
- **Meaningful positive and compatibility controls.** The managed fixture first completes a LUN topology through the existing executor, then asserts Service write → Instance lock → topology lock → Instance write, original generation/task capture, one admission increment, the admitted task and zero further fake native events (`nova/tests/unit/compute/test_lun_local_power.py:493-536`). The ordinary volume control verifies its original nonlocking initial Instance read and counter-before-topology ordering, without a local-power receipt (`nova/tests/unit/compute/test_lun_local_power.py:114-130`).
- **Validation claims are appropriately bounded.** The I1 appendix preserves expected RED (two tests, one genuine ordering failure and one passing control), GREEN, the style correction and the 97-test affected selection. It does not claim backend concurrency from those results. Root independently inspected their raw outputs and the 13-path checks; this reviewer did not repeat them.

## Issues

### Critical

None found.

### Important

None remaining in this bounded review. Previous **I1 is resolved** by `nova/db/main/device_mutation.py:65-69`. The source now requests the Instance lock before any topology/snapshot query, eliminating the particular inverse acquisition order identified in the first review. This statement concerns the source ordering, not unexecuted backend concurrency qualification.

### Minor

**M1 retained — validation warnings and shims.** Existing macOS capability/storage-client shims, synchronous TPOOL and dependency deprecations remain documented in the I1 appendix. They constrain native and asynchronous evidence; they are not a newly introduced feature warning or a reason to reopen the corrected source ordering. Keep the warning profile and Task7 limits visible in subsequent acceptance records. Evidence: `task-5e1a-report.md:217-224,370-373`.

No additional code-quality or scope finding was identified in this fix.

## Checks and boundaries

- Read the complete I1 brief, complete I1 report appendix and entire supplied `review-edb8709..294ff14.diff` once to EOF (two paths, 106 insertions).
- Compared the five production lines directly against I1's required ordering and original-counter/task invariants. Checked the two new tests and scoped trace helper against the specific failure and unchanged generic branch.
- Reused the concrete unchanged-path evidence established in the original review; no new unchanged-code inspection or changed-file reread was necessary.
- No test, style, compile, git command, behavioral probe, backend process, network operation or broad source inventory was run. There was no unanswered source doubt requiring an additional probe.
- Source, tests, index and HEAD remained read-only. Only this ignored re-review report was written.

## Assessment

**Task quality: Approved for this bounded unit.**

The narrow fix resolves the specific lock-order defect while preserving admission snapshots and generic behavior. The new tests protect the relevant ORM ordering and before-image contract, with real backend concurrency and actual lifecycle execution still explicitly outside this approval.
