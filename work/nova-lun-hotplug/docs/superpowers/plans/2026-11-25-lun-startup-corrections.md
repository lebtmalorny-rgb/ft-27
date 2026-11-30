# LUN startup verification correction plan

> Execute inline with systematic-debugging, TDD and verification-before-completion. Continue the established worktree; no agents, git mutation or deployment.

**Goal:** Resolve the nineteen bounded startup/local-power failures from2184/2185 without expanding backend behavior or weakening runtime guards.

**Architecture:** Investigate the existing contract first. Local-power capture deliberately interprets pending boot policy only for managed topology; source readiness is integer2, independent of global Service83/OVO1.21. Tests must create the topology they claim to exercise and replace only the external native peers they own. Production changes require a demonstrated missing contract and RED test; none is assumed.

**Tech stack:** Existing Nova unittest/SQLite/conductor wire and qualified os-brick peers on the local unit runner.

**Spec:** `/Users/dmitry/Desktop/cinder/docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md`; existing core and scope audit checkpoints. Original live FC/iSCSI attach/detach remains the objective.

## Constraints and review focus

- Preserve Service83 and OVO1.21, and the distinct local-power/target service floor82; do not lower production versions to match obsolete tests.
- Preserve compute SQL isolation, ownership, UNKNOWN/no-replay, native-effect guards and false feature defaults.
- Managed policy tests must publish topology through successful attach, not fabricate a nonempty marker. Ordinary VM boot-policy behavior remains separate and unchanged.
- Native connector peers retain qualified signatures; actual owned wrappers, Cinder and SQL paths remain under test.
- Select only six methods declared in InitialStartupTest; never load its inherited full LibvirtConnTestCase.
- Preserve all source before-images; final source freeze and review must prove the scope. No new backend implementation or hardware acceptance claim.

## Steps

- [x] Reproduce the19 existing failures with exact selectors from2186 verification; save four test files and1957-source baseline.
- [x] Correct policy/readiness/version tests in `nova/tests/unit/compute/test_lun_local_power.py` and `test_lun_local_start.py`. Move the three policy expectations to real managed attach setup; add ordinary compatibility and accepted readiness2 producer checks. Retain old-version refusals.
- [x] Correct native peer boundaries in `nova/tests/unit/compute/test_lun_startup.py` and `nova/tests/unit/virt/libvirt/test_lun_initial_startup.py`. Ordinary mixed restore replaces parent os-brick connect bodies, preserving encryption path and recording arguments; initial managed attach uses the SCSI core factory stub introduced by the earlier extraction.
- [x] Run focused checks after each group, then all bounded startup tests, target/adoption and core LUN tests against final source. Any newly reached failure must be traced before changing assertions or code.
- [x] Compile, flake8 F/E9/W6, scoped diff check, source/AST comparison and incremental patch review. Update delivery/status with exact counts and remaining package/runtime gaps.

Validation uses `validation/scope-audit-2026-11-25/run-evidence.py` and `validation/run-unit.py`, `OS_TEST_TIMEOUT=45`, companion `PYTHONPATH`; only the explicit initial-startup selection needs the existing fake synchronous tpool mode. Existing2184/2185 logs are the full baseline; new evidence begins2187.

Completed through2193:19 baseline failures resolved with four test files only. All103 existing methods retained (3moved),2positive/compatibility methods added. Final213 (105startup+108target/adoption) and494core passed after final freeze; static/hash/test-mapping checks passed. Runtime source/companion unchanged. Next minimal package and hardware acceptance remain separate and incomplete.
