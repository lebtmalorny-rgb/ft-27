# Task3d independent review

## Spec Compliance

- ✅ Spec compliant for Task3d, base `f40aa498a9a772801fd76b8524e7c3ab67a8c9a4`, head `830d2c7e0119ea909b267cb7e5a644eafa137f79`. No blocking specification or code-quality finding.
- ✅ Compute journal/topology access uses the narrow OVO facade, including preflight; actions construct ID-only objects and return detached snapshots, without DB fallback or retries (`nova/compute/lun_hotplug_repository.py:21-90`, `nova/compute/lun_hotplug.py:20`, `nova/compute/manager.py:66,7331`). Normal compute still disables DB and configures conductor indirection (`nova/cmd/compute.py:58-59`).
- ✅ Local writers reload the sealed authoritative intent under the existing instance/topology/owner/revision guard, then atomically consume the operation revision with the BDM/CI/WWID/deletion/allocation effect (`nova/db/main/lun_hotplug.py:122-173,704-766,770-836`). The executor consumes returned snapshots and clears the physical-send claim before subsequent observation (`nova/compute/lun_hotplug.py:313-329,365-369,905-912`).
- ✅ Operation 1.1 refuses backport to 1.0 and refuses invoking guarded local writers on deserialized 1.0 instances (`nova/objects/lun_hotplug.py:48-58,92-95,241-259`). The service70/compute6.6 choice is explicitly documented as an unreleased contract (`nova/objects/service.py:241-246`); tests exercise an old server registry and old wire objects (`nova/tests/unit/compute/test_lun_hotplug_conductor.py:280-307`).
- ✅ Missing claim/dispatch replies cannot grant a send: claim completes before entering execution, and `_dispatch` is assigned only after dispatch acknowledgement. Claimed/terminal operations only observe on restart; failure leaves uncertainty or already-terminal state, without replay (`nova/compute/lun_hotplug.py:156-181,313-329,932-984`).
- ⚠️ Full lifecycle exclusion and explicit recovery/ownership-transfer acceptance remain Task5/Task6. Task4 public API is also outside this unit. No live broker, SQL HA, fencing, Linux native stack, SAN, QEMU or cloud qualification follows from this diff (`task-3d-report.md:293-299`, `task-3d-validation/combined-final.log:1-3`).

## Strengths

- The boundary test uses actual ConductorAPI/ConductorManager handlers and NovaObjectSerializer plus JSON, reconstructs a separate RequestContext, and restores compute's DB prohibition before replies and native work (`nova/tests/unit/compute/test_lun_hotplug_conductor.py:32-133`). It includes a direct-DB negative control and working preflight/full attach-detach (`:177-218`). This is substantive production-path coverage rather than mocked facade forwarding.
- The six local-write rollback probes fail after both effect and revision have been staged, then assert that resource changes rolled back and only failure transitions consumed revisions (`nova/tests/unit/compute/test_lun_hotplug_conductor.py:424-464`). This addresses the central atomicity requirement directly.
- Lost-reply cases deliver identical serialized requests again and inspect actual XML, attachment/volume state, connection state, BDMs, topology, effect order, guards and restart immutability (`nova/tests/unit/compute/test_lun_hotplug_conductor.py:154-175,310-391,467-491`). The duplicate local-write tests verify revision consumption while the phase remains DISPATCHED (`:394-421`).
- Protected JSON/identity round trips and injected changes to object-local request/native intent are tested against successful actual flows (`nova/tests/unit/compute/test_lun_hotplug_conductor.py:220-268`). Writer authority stays in the conductor's sealed DB state.
- Scope is narrow: a 90-line transport facade, two OVO actions and transactional revision increments; no new native effect, VM power action, controller removal, recovery takeover or rewritten phase machine appears in this delta (`nova/compute/lun_hotplug_repository.py:1-90`, `nova/objects/lun_hotplug.py:241-259`, `nova/db/main/lun_hotplug.py:766,834-836`).

## Issues

### Critical

- None found in Task3d.

### Important

- None found in Task3d.

### Minor

- **Existing validation warning noise:** `task-3d-validation/boundary-final.log:6-13` includes pbr/distutils, SQLAlchemy Inspector and Eventlet deprecations; repeated lockutils warnings continue throughout the recorded suites. The report discloses this accurately (`task-3d-report.md:278-280`), so it does not invalidate the task's assertions or indicate a new source defect, but the output is not pristine. Track dependency/test-harness cleanup separately; retain visibility of new warnings rather than broadly suppressing them.

## Focused checks and evidence

- Read the complete supplied review package once; recovered only its tool-truncated middle segment. No git commands, source edits, branch/index changes, child agents or test reruns were performed. This review file is the only write.
- **Named risk: OVO action hydration could lose returned fields after object change tracking resets.** Checked actual `ConductorManager.object_action` and client entry points (`nova/conductor/manager.py:171-190`, `nova/conductor/rpcapi.py:237-249`). The server compares object field values with a pre-action clone, independently of reset change tracking, so hydrated ID-only action results reach the facade.
- **Named risk: revision receipt breaks the once-only dispatch guard or a lost local reply advances cleanup.** The changed diff cuts off enclosing send/phase/failure helpers; inspected only those relevant helpers (`nova/compute/lun_hotplug.py:156-181,197-329,932-984`) and the enclosing DB writer/CAS bodies (`nova/db/main/lun_hotplug.py:122-173,704-836`). Receipt increments remain within local transactions, `_dispatch` clears in `finally`, and uncertain replies do not re-enter a send.
- **Named risk: the boundary fixture replaces the actual NativeAdapter or masks direct compute DB access.** Inspected the cut-off shared setup (`nova/tests/unit/compute/test_lun_hotplug.py:145-190`): the real NativeAdapter and fibre-channel config generation are used with stateful external peers. Checked production compute's two boundary assignments (`nova/cmd/compute.py:58-59`). The peers and identity probes still mean this is unit/in-process evidence.
- Recorded RED is genuine DBNotAllowed at both execute and preflight (`task-3d-validation/boundary-red.log:112-113,180-187`). Recorded GREEN shows 70 tests / OK (`task-3d-validation/boundary-final.log:285-287`) and 581 tests / OK (`task-3d-validation/combined-final.log:2079-2081`). The corresponding `.exit` files and `style-green.exit` contain 0. No unresolved doubt justified an additional probe; these are inspected implementer logs, not independently rerun results.

## Assessment

**Task quality: Approved.**

The implementation closes the disabled-compute-DB integration gap through the real versioned conductor contract and preserves the existing physical once-only state machine. Atomic local effect/revision receipts and the serialized lost/duplicate-reply matrix support accepting this unit; the disclosed warning noise and later API/lifecycle/recovery/native qualification gates remain explicit.
