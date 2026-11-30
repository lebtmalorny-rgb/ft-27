# Task5a1 independent review

## Spec Compliance

- ❌ Issues found: the expanded `instances` schema is not compatible with the existing instance archiver because its matching shadow column is missing (`nova/db/main/migrations/versions/c7e5f3b0128d_add_device_mutation_receipts.py:16`). This is a foundation schema regression, not deferred Task5a2 wiring.
- ✅ The reviewed foundation implements the accepted split: sparse unmanaged admission, managed exclusivity, exact owner/revision authority, immutable receipts, no-inflight revocation, guarded local writes and ABA invalidation (`nova/db/main/device_mutation.py:52`, `:110`, `:188`, `:252`, `:396`, `:462`, `:523`). Managed descriptor-changing success is withheld (`nova/db/main/device_mutation.py:590`).
- ⚠️ This is only the Task5a1 gate for base `8a95a09af24097c5139bfbf14fdf9798cec7e272` to head `cff3db63025e95038c4ac1e1b4323099effa7d95`. Actual ordinary/native entrypoints, managed descriptor completion, admin/event integration and subsequent lifecycle/HA work remain separate mandatory units. No runtime SAN/QEMU/guest/HA acceptance or MySQL/PostgreSQL concurrency result is established by this diff.

## Strengths

- The instance barrier performs a real conditional increment, preserves observational timestamps, reloads state and rejects SQLite stale-snapshot write failure; token authority uses a separate owner generation/revision (`nova/db/main/device_mutation.py:52`, `:188`). The overlap tests use separate connections, WAL snapshots and explicit synchronization, check equal attempted generations, and exercise both ordinary/LUN winning orders (`nova/tests/unit/db/main/test_device_mutation_concurrency.py:61`).
- Native dispatch persists an exact grant before returning it and cannot reissue authority from an already dispatched row. Local BDM mutation and named result commit together; no-inflight revocation preserves retained resources and requires admin before action replay (`nova/db/main/device_mutation.py:396`, `:438`, `:462`, `:523`).
- Actual unmanaged lifecycle/hardware changes permanently invalidate token authority while preserving existing phases/results; peer ordinary admission does not perform this invalidation (`nova/db/main/device_mutation.py:110`, `:135`, `:252`).
- ID-only OVO actions and authoritative DB reload prevent forged object-local data from becoming execution authority; conductor tests cover response loss across dispatch, claim, local mutation and finish (`nova/compute/device_mutation_repository.py:34`; `nova/tests/unit/compute/test_device_mutation_conductor.py:41`). Nested protected JSON receives a real persisted OVO round trip (`nova/tests/unit/objects/test_device_mutation.py:26`).

## Issues

### Critical (Must Fix)

- None found in this task-scoped review.

### Important (Should Fix)

- **I1 — Add the admission counter to `shadow_instances` in the expand migration.** `nova/db/main/migrations/versions/c7e5f3b0128d_add_device_mutation_receipts.py:16` changes only `instances`. The existing archiver obtains every model column and supplies those names to an insert into reflected `shadow_instances` (`nova/db/main/api.py:4453`, `:4534`). After this migration the destination lacks `device_admission_generation`, so archiving deleted instances fails with `KeyError: 'device_admission_generation'` when SQLAlchemy compiles that insert. This affects ordinary maintenance even with the feature disabled. Add the matching shadow column and a focused migrated-schema/archive regression; the current new migration check verifies only the live table (`nova/tests/unit/db/main/test_migrations.py:486`).

### Minor (Nice to Have)

- **M1 — Final test output remains noisy.** The retained final regression log contains existing distutils, SQLAlchemy Inspector and Eventlet deprecation warnings (`.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a1-final-regressions.log:5`, `:7`, `:9`). These are not demonstrated new source defects and do not change I1 severity. Track their removal in the relevant baseline/dependency maintenance; do not describe this run as warning-free.

## Named focused checks and validation

- **Risk: generic backstop changes must remain in the same transaction as lifecycle/destruction writes.** Inspected the enclosing `_instance_update` and `instance_destroy` bodies/decorators because the supplied hunks end mid-function (`nova/db/main/api.py:1307`, `:2346`). The barrier participates in the caller writer transaction; failures roll back the ordinary mutation and token invalidation together. No additional entrypoint inventory was undertaken.
- **Risk: schema expansion may break the shadow-table archive contract.** Checked only the existing migration runner/environment and instance archiver (`nova/db/migration.py:54`; `nova/db/main/migrations/env.py:34`; `nova/db/main/api.py:4407`). They do not automatically mirror this added column; I1 is confirmed.
- **Narrow reproduction for I1:** ran existing `.venv/bin/python` with `PYTHONDONTWRITEBYTECODE=1`, using an in-memory SQLite database with minimal matching pre-upgrade `instances`/`shadow_instances` tables. Loaded and applied the exact new migration through Alembic `Operations.context(MigrationContext.configure(connection))`, reflected both tables, and compiled the existing archiver pattern `shadow.insert().from_select([c.name for c in source.c], sa.select(source)).inline()`. Output: `source counter present: True`; `shadow counter present: False`; `archive statement compile: KeyError 'device_admission_generation'`. Harness exited 0 after reporting the caught expected reproduction error. No source, index, HEAD or dependency mutations occurred.
- Read the complete supplied review diff in nonoverlapping segments; no git diff rederivation. Used the reported 667 passed/12 skipped, 75-foundation and 37-post-style results as implementer evidence and did not rerun those suites. No child agents, native/cloud actions or dependency operations were used. The only checkout write is this report.

## Assessment

**Task quality: Needs fixes.**

The admission/receipt architecture and SQLite/conductor tests are convincing within the accepted foundation scope. The missing shadow migration breaks an existing ordinary database maintenance path and must be corrected before accepting Task5a1.
