# Spec compliance: Issues found

- **Attach-scoped verdict: needs fixes.** The committed flow substantially implements Task3c2, but it can issue an effect after ownership/domain state changes during its own pre-send reads, and its terminal invariant accepts loss of the required durable WWID. See Important findings I1 and I2. Reviewed base `44a8d69`, head `e050e82`, using the supplied diff package once; no source/index/branch changes.
- **Code-quality verdict: needs fixes.** The phase loop, exact sealed payloads and conservative uncertainty handling are sound foundations; the two demonstrated gaps are localized but violate safety/invariant requirements.

## Strengths

- `nova/compute/lun_hotplug.py:114` uses the shared UUID/external lock and observes an already-claimed operation without replay. `nova/tests/unit/compute/test_lun_hotplug.py:544` exercises both the legacy in-process lock and an actual separate process.
- `nova/compute/lun_hotplug.py:220` explicitly orders phases, seals arguments, commits DISPATCHED before send, reloads the sealed arguments, and confirms only after observation. `nova/tests/unit/compute/test_lun_hotplug.py:612` checks all 48 phase/interruption combinations with independent DB visibility and resource-state assertions.
- `nova/compute/lun_hotplug.py:50` rejects extra client authority and preserves accepted names; `:70` normalizes actual translated Cinder provenance; `:308` binds protected BDM CI to the sealed prepared/connected data and independently checks the original Cinder target/LUN authorization.
- `nova/db/main/lun_hotplug.py:133` adds project identity to the shared writer guard. `:704` applies local BDM writes under the instance/topology/operation/owner guard without external calls inside the transaction.
- `nova/compute/lun_hotplug.py:530` independently reads the volume and all attachment records, rather than treating attachment completion as proof of the complete invariant. Failure handling retains uncertain resources and contains no replay, cleanup, power operation or controller unplug.

## Critical

- None established in this attach-scoped review.

## Important

### I1 — Refresh ownership and RUNNING after pre-send reads, before mutation

- **Locations:** `nova/compute/lun_hotplug.py:243`, `:434`, `:457`, `:478`, `:509` (also device send at `:340`).
- `run_phase` checks the guard immediately before calling `send`, but the send callbacks themselves perform potentially long Cinder/physical reads before invoking the actual mutation. They do not recheck the durable guard and RUNNING after those reads. Consequently the pre-send check can be stale at the actual effect boundary; the post-send check only detects the violation after the effect has happened.
- **Demonstrated failure, real SQLite and existing stateful peers:** in the second `get_lun_volume` call (the create callback's admission recheck), change the actual instance host from `compute1` to `compute2` before returning the valid volume. `attachment_create_once` still executes, creating one attachment; the journal remains `running` / `attachment_create=DISPATCHED` because the stale owner cannot subsequently update it. Separately, stop the domain during an `attachment_get` performed inside the connect callback. Transport `connect` still executes with the domain stopped, then becomes UNKNOWN / needs_reconciliation.
- **Evidence:** `/tmp/task-3c2-review-guard-repro.log`; exactly two focused in-memory tests through the existing validation runner, exit **1**, **2 failures**. Assertions that the respective effects must not occur both fail. These tests inject changes during reads, not between an already-refreshed guard and an immediately adjacent mutation.
- **Fix:** place a fresh durable ownership/state/RUNNING check after each callback's pre-send external observations and immediately before its mutation. Preserve committed dispatch and no-replay behavior if the recheck fails. Add regressions for these read-to-effect boundaries, including device and completion callbacks; do not hold a DB transaction over the native call.

### I2 — Final success accepts disappearance of the durable allocation WWID

- **Locations:** `nova/compute/lun_hotplug.py:198`, `:335`, `:499`, `:530`.
- `check_plan` always removes the current allocation's WWID before comparing topology. `connected` accepts a missing saved WWID and derives it again. The final invariant compares disk connection references but does not require the previously persisted allocation WWID to remain present and equal to the sealed disk identity. Thus loss of the durable identity after its initial save is indistinguishable from first discovery.
- **Demonstrated failure, injected durable-state drift:** immediately after `attachment_complete` confirmation, remove only `allocations[volume_id]['wwid']` from the real topology row, leaving all other identities/resources intact. Execution returns **succeeded**, clears the active operation guard, and stores `invariant_verified=True` while the finished allocation has **no WWID**. This is a state-drift test, not a claim that the ordinary write path spontaneously drops the field. It is directly relevant to the promised complete saved-topology invariant and the existing address-drift defense.
- **Evidence:** `/tmp/task-3c2-review-wwid-repro.log`; one focused in-memory test through the existing validation runner, exit **1**, **1 failure** (`'succeeded' == 'succeeded'`).
- **Fix:** distinguish first discovery from subsequent uses. After WWID persistence, require a nonempty normalized allocation WWID matching the physical proof and sealed disk identity; explicitly verify that requirement before terminal success. Missing or changed durable identity must retain the guard for reconciliation, not be silently rediscovered.

## Minor

- **M1 — Validation output is not pristine:** `.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-3c2-validation/final-green.log:5`, `:7`, `:9`, `:11` contain pbr/distutils, SQLAlchemy and repeated oslo_concurrency/eventlet deprecation warnings. These are disclosed existing dependency/harness notices, not evidence of a new attach failure. Keep their baseline explicit and address them in the appropriate harness/dependency maintenance scope.

## Checks and boundaries

- Read the attach/shared briefs, Task3c1/3b interface reports, Task3c2 report, and entire supplied review diff. No broad repository crawl or git commands. Additional focused reads addressed named integration risks: native connection/device reference validation (`nova/virt/libvirt/lun_hotplug.py:335`, `:400`, `:464`, `:561`); translated attachment/volume provenance (`nova/volume/cinder.py:391`, `:521`); pure name allocation (`nova/compute/manager.py:2110`); and existing DB claim/update/finish guards (`nova/db/main/lun_hotplug.py:100`, `:446`, `:459`, `:649`). The runner was read solely to execute the three isolated repro tests without editing source/tests.
- Retained evidence inspected: `task-3c2-validation/regression-green.log:1770` reports **615 tests / OK**; `final-green.log:390` reports **95 tests / OK**. These suites were **not rerun**. The only new executions were the three focused failing repro tests above. Their assertions test actual resource/journal state, not just mock invocation order.
- ⚠️ **Cross-task dependencies remain unverified here:** Task3c3 safe detach and combined acceptance matrix; Task4 HTTP normalization, policy/admission and sanitized public exposure; Task5 lifecycle exclusion/restoration and legacy API behavior under real concurrent operations; Task6 settlement, positive old-executor exclusion and ownership transfer. Their absence is not an attach-unit finding. Feature-disable behavior for future detach/recovery/restoration is likewise a following-unit gate.
- ⚠️ **Deployment/runtime boundaries:** host-shared lock mount/inode configuration, production DB concurrency/HA, actual Cinder/libvirt/QEMU/SAN/os-brick/guest behavior and fencing cannot be established by this diff or local fake-peer tests. No host/cloud effects or hardware acceptance were performed.

## Assessment

**Task quality: Needs fixes.** Resolve I1 and I2 with focused regression evidence before accepting the attach unit; the existing no-replay/resource-retention design should remain intact.
