# Task3c3 review — b5d4473..7bee4da

## Spec Compliance

- ❌ **Issues found:** the complete-topology proof can accept another known disk already using the departing LUN at entry, then disconnect/delete resources while that surviving disk remains in both QEMU scopes. See I1 (`nova/virt/libvirt/lun_hotplug.py:423-435`; `nova/compute/lun_hotplug.py:734-739,863-873`). This violates the binding requirement to preserve transport/BDM/attachment while QEMU may use the disk.
- ✅ The requested six-phase local detach is implemented, with immutable plan, mutation-boundary guard, actual per-scope observations, transport/Cinder/BDM checks, descriptor release and guarded finish (`nova/compute/lun_hotplug.py:34-35,664-909`). There is no placeholder detach path.
- ⚠️ Task3d remains a mandatory production dependency: current direct repository access is intentionally not the deployed conductor/OVO boundary (`nova/compute/lun_hotplug.py:893-895`; `task-3c3-report.md`, “New local writer for Task3d”). This is an agreed following task, not an additional Task3c3 defect.
- ⚠️ Public API/policy, ordinary lifecycle guard integration and explicit recovery/ownership transfer remain Tasks4/5/6. Hardware/SAN/QEMU/guest, Linux native inventory and HA acceptance are not established by this local diff or the reported unit results.

## Strengths

- Precise BDM/CI/WWID bindings are retained throughout disk and transport mutation; callbacks recheck the committed dispatch guard after adapter reads (`nova/compute/lun_hotplug.py:679-732,838-848,863-869`). Tests exercise binding/host/revision drift during those reads (`nova/tests/unit/compute/test_lun_hotplug.py:1206-1285,1491-1524`).
- Local BDM destruction checks the entire protected binding; allocation release validates the exact sealed transformation and retains controllers/history/operation guard within the writer transaction (`nova/db/main/lun_hotplug.py:766-828`). Rollback and finish-conflict tests use real repository state (`nova/tests/unit/compute/test_lun_hotplug.py:1372-1427`).
- The six-phase/four-window interruption matrix checks durable DISPATCHED before send, absence of a writer transaction across effects, retained observable resources, restart non-replay and rejection of another operation (`nova/tests/unit/compute/test_lun_hotplug.py:1106-1188`).
- The shared read-only layout gate precedes new attach effects, accepts representative Nova serial/console/log/graphics services and rejects unsupported hardware/backend disagreement (`nova/virt/libvirt/lun_hotplug.py:134-184,525-534`; `nova/tests/unit/compute/test_lun_hotplug.py:1586-1654`). Existing safe detach ignores the new-attach enable flag (`nova/tests/unit/compute/test_lun_hotplug.py:209-233`).

## Issues

### Critical

- None identified separately from I1.

### Important

**I1 — A surviving known disk may still use the LUN being disconnected.**

- **Evidence:** `nova/virt/libvirt/lun_hotplug.py:423-435` verifies known frontend identities and captures current device hashes. `_validate_detach_layout` at `:178-184` only compares live/config fingerprints. Neither checks that another known disk's source is the departing LUN. `_devices_digest` at `:191-197` removes only the departing alias, so its expected “absent” state deliberately retains that other disk. `nova/compute/lun_hotplug.py:734-739,863-873` therefore accepts that state as permission to disconnect.
- **Concrete trigger:** after a successful managed attach, change the already-preserved ordinary `sda` disk in both live and persistent XML to `type='block'` with `<source dev='/dev/mapper/test-lun'/>`, retaining its target and address, then execute detach. The preserved frontend check accepts this because unchanged `lun_topology._shape` explicitly excludes disk backend/type (`nova/virt/libvirt/lun_topology.py:61-66`), and both current scopes agree. This is a same-domain source conflict, not other-domain/host-wide use detection.
- **Observed result:** one focused reproduction returned `succeeded`; effects were `detach_disk_live`, `detach_disk_config`, `disconnect`, `attachment_delete`. Both XML scopes still contained the ordinary disk with the departing source. Transport was disconnected, attachment and BDM counts were zero, and `active_operation_id` was cleared. The test asserting that disconnect must not occur failed.
- **Fix:** before accepting the entry snapshot and before cleanup, establish that no remaining same-domain disk references the departing physical LUN. Reject positive overlap and unresolved relevant identity rather than blessing them as a fresh baseline. Exact duplicate source must at least fail; equivalent paths to the same whole device must not bypass the physical identity rule. Preserve the operation/resources on post-dispatch ambiguity. Add a regression for a known disk rebound before entry in both scopes; current tests cover unknown extra frontends and source changes after the baseline, which do not cover this case.

### Minor

**M1 — Recorded final test output is not pristine.** `task-3c3-validation/layout-parity-final-green.log:5-11` contains pbr/distutils, SQLAlchemy and Eventlet deprecation warnings, with repeated lockutils warnings later. These are reported existing harness/dependency warnings, not evidence of a newly introduced product defect. Track their cleanup in the test environment, or maintain an explicit reviewed baseline so new warnings are distinguishable; do not describe the final result as warning-free.

## Verification and scope

- Read the Task3c3 brief (including approved topology/service clarifications), shared Task3c brief, report and the entire supplied review diff once. No Git operations or production/source/test code edits were performed.
- Named focused checks beyond diff context: (1) mutation-boundary and native-identity risk — inspected the cut-off `check_guard`/`run_phase`/binding helpers and adapter `_guest`/`_ready_snapshots`/`detach_preflight`; (2) baseline-source risk — inspected unchanged `lun_topology._snapshot`/`_shape` and existing fixture XML; (3) local writer ownership risk — inspected `_locked`, `_owner` and `finish`. These checks explain the actual callers and acceptance of I1; no broader repository crawl was used.
- Existing final log/exit inspection confirms **359 tests, OK, exit0**; the report records the earlier **713** selection before final topology hardening. Neither selection was rerun.
- One new narrow test was justified by I1 and run against the real SQLite coordinator/NativeAdapter with the existing stateful domain/Cinder/transport fake: `NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python /tmp/review_lun_detach_source_overlap.py`. Result: **1 test, 1 failure**, 0.774 seconds. Script: `/tmp/review_lun_detach_source_overlap.py`; full output: `/tmp/review_lun_detach_source_overlap.log`. No native host/storage mutation occurred. The test is a local logical counterexample, not hardware acceptance.

## Assessment

**Spec compliance: Needs fixes. Task quality: Needs fixes.** The journal, cleanup transactions, interruption coverage and guard boundaries are strong, but a proven same-domain surviving-source case defeats the central cleanup invariant. Resolve I1 within Task3c3 before accepting this unit; retain the mandatory Task3d and subsequent lifecycle/recovery gates.
