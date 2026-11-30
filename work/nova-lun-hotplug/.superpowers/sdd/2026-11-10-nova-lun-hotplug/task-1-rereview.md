# Task 1 scoped re-review — fix round 1

Commit reviewed: `19e6e53`, using `review-cd9ca12..19e6e53.diff` and the appended fix-round report.

**Original Important finding: ADDRESSED.** Both `_instance()` and `_topology()` now call `populate_existing()` before their locking reads. Retained ORM entities are refreshed before `_locked()` evaluates instance host/task/vm state and topology ownership, closing the stale identity-map guard bypass identified in the original review.

The four added regression tests directly cover retained stale instance host, instance task state and topology active-operation guards, plus successful admission/claim in a nested writer with a retained Instance. The rejection tests assert the operation remains `NOT_SENT` at its original revision.

**New Critical/Important breakage in the fix diff: none found.** The two production changes preserve interfaces and lock ordering. The original blocking review finding is closed.

Verification evidence was reviewed as reported: fresh RED had three assertion failures and one stale-state conflict error; the scoped GREEN suite passed 44 tests, with flake8 and diff-check passing. No tests were rerun. This re-review was limited to the supplied fix diff and report; it makes no additional production-database or runtime claim.
