# Task5a1 targeted I1 re-review

## Spec Compliance

- ✅ Spec compliant within the accepted Task5a1 foundation scope. **I1 is closed:** the expand migration now adds the same BIGINT, NOT NULL, server-default0 admission counter to both `instances` and `shadow_instances` (`nova/db/main/migrations/versions/c7e5f3b0128d_add_device_mutation_receipts.py:16`). This restores the existing archiver's all-model-columns copy contract.
- ✅ Reviewed fix `7a221ea899e2dd735d7b1734e198238c8319ece9` against `cff3db63025e95038c4ac1e1b4323099effa7d95`. The preceding full core review remains applicable; this correction changes only the expand migration and focused migration/archive tests.
- ⚠️ Approval remains foundation-only. Task5a2, later lifecycle/HA work, MySQL/PostgreSQL execution and SAN/QEMU/guest acceptance remain outside this gate; no activation permission is implied.

## Strengths

- Both pre-existing live and archived rows are seeded before upgrade; checks cover column presence, BIGINT type, non-nullability, migrated default0 and omitted-column inserts for both tables (`nova/tests/unit/db/main/test_migrations.py:481`).
- The new test calls the real archiver after normal create/lifecycle/delete writes, verifies counter3 and legacy/default0 preservation, verifies an untouched live row, and checks a second archive pass does not duplicate work (`nova/tests/unit/db/main/test_api.py:6111`). This directly covers the previously reproduced defect instead of asserting only schema shape.
- Runtime admission, owner authority, immutable receipts and archive implementation are unchanged by the fix (`.superpowers/sdd/review-cff3db6..7a221ea.diff:6`).

## Issues

### Critical (Must Fix)

- None.

### Important (Should Fix)

- None outstanding. I1 from `task-5a1-review.md` is resolved by the matching shadow-column migration and meaningful archive regression.

### Minor (Nice to Have)

- Prior M1 remains nonblocking: existing deprecation warnings and baseline style findings are disclosed, not represented as warning-free validation (`.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a1-report.md:122`, section “Independent review I1”). No new defect identified in the fix.

## Named focused checks and validation

- **Risk: I1 fix might still leave the archive destination structurally incompatible or lose the admission counter.** Read the complete supplied fix diff once and compared its two-table migration and actual archive assertions against the established all-columns archive contract from the original review. Both tables receive the identical counter definition and the tests verify exact copied values and live-row preservation. No new uncertainty required an outside-code check or another reproduction.
- Read the author's I1 section with exact retained RED/GREEN commands and results: RED2 reproduced missing shadow column plus real archive KeyError; GREEN8/8 with zero skips covered SQLite model sync/walk and selected real archive paths. These are implementer execution evidence; no suites or tests were rerun during this review.
- No source/index/HEAD mutations, git diff rederivation, child agents, dependencies, native operations or cloud actions. The only write was this re-review report.

## Assessment

**Task quality: Approved.**

The bounded fix closes the schema compatibility defect and adds regression coverage for both migration defaults and actual archival data preservation. No introduced regression is apparent in the supplied diff; the earlier foundation review and downstream acceptance limits stand.
