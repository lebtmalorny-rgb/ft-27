# Task5a2i targeted re-review — I1/I2

## Spec Compliance

- ✅ Spec compliant for the two requested corrections and the explicit owner-native-thread RPC clarification. **I1 closed; I2 closed.** Reviewed base `d84cb72a54626d92affae1e593faaee9d20100b5` through head `e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`; this is a targeted fix review, not a fresh whole-branch approval.
- ✅ I1: scope state uses an original native mutex, while owner-thread greenlets serialize RPCful work through a separate cooperative semaphore. Wrong-native-thread calls reject before entering that semaphore, reading lazy BDM fields, calling repository methods or invoking the helper (`nova/compute/device_mutation.py:23`, `:56`, `:90`). This satisfies the accepted bounded contract; it does not claim arbitrary-thread conductor RPC support.
- ✅ I2: canonical XML-address serialization now renders USB endpoint tuples as dotted ports and is shared by snapshots, saved snapshots, controller-port handling and delta validation (`nova/virt/libvirt/device_mutation.py:22`, `:46`, `:195`, `:210`). Existing occupancy and semantic validation still execute; collisions and unrelated descriptor drift are not relaxed.

## Strengths and closure evidence

- **I1 — synchronization:** native mutex sections contain detached state copies/checks/updates rather than repository calls, helper callbacks or lazy OVO reads. `run_helper` performs current authority validation under the cooperative gate, commits its once-only start under the native mutex, and releases both locks before the helper callback (`nova/compute/device_mutation.py:110`). `bind_device` and `save` perform potentially yielding BDM reads outside the native mutex and recheck sticky uncertainty before effects (`:183`, `:198`).
- **I1 — uncertainty and receipt authority:** save retains a returned committed receipt but rechecks poison before returning to the helper; a waiting second save then rejects without another checkpoint request. Worker accounting and settled-worker prerequisites remain intact, and confirmation still validates the strict result (`nova/compute/device_mutation.py:198`, `:232`). The fix does not introduce replay execution, owner transfer or a new durable continuation.
- **I1 — regression quality:** original native threads contend on state, register/settle workers and poison the scope; another test pauses an actual conductor checkpoint response while a second owner-thread greenlet queues a save and a native worker poisons the scope. It checks one committed R→R+1 receipt, zero remaining workers and confirmation refusal. All five owner-only methods are exercised from a wrong native thread with transport interception (`nova/tests/unit/compute/test_device_mutation_v2.py:480`, `:518`, `:593`). These tests directly address the original failure and the danger of retaining an OS mutex over yielding RPC.
- **I2 — regression quality:** fixtures cover tablet ports `1` and `1.2`, disk ports `2` and `2.3`, equivalent numeric bus spelling, snapshot/saved-snapshot round trips, live/config comparison, endpoint drift, and both XML and serialized-delta collision rejection (`nova/tests/unit/virt/libvirt/test_device_mutation.py:155`, `:193`). Real DB/conductor finish tests preserve existing USB endpoints and verify a nested USB disk remains readable by `_same_device`, with one topology revision increment (`nova/tests/unit/db/main/test_device_mutation_v2.py:375`, `:388`).

## Issues

### Critical / Important

- None found in this targeted correction. The two Important findings from `task-5a2i-review.md` are closed.

### Minor / retained baseline

- Test output still contains the previously identified distutils, SQLAlchemy Inspector and oslo_concurrency eventlet deprecation warnings (`task-5a2i-fix-green.log:5`, `:7`, `:9`, `:11`, under this report directory). The passing run is not warning-free. These match the categories documented in the original review; the correction adds no new warning category in the inspected evidence. Retain the baseline cleanup item without expanding this fix into dependency work.

## Verification evidence and limits

- Read the complete supplied `.superpowers/sdd/review-d84cb72..e813a94.diff` in nonoverlapping ranges 1–300, 301–565 and 566–782, plus the updated brief, original review and report correction appendix. No git rederivation and no outside-diff source inspection were needed for an unanswered integration risk.
- Inspected retained final GREEN output: `task-5a2i-fix-green.log:328` records **106 tests in 4.012 seconds**, with `OK` at `:330`. The native contention, wrong-thread rejection, yielding checkpoint, USB endpoint and DB/conductor nested-port cases are present. The appendix records normal child exit0 under a bounded 60-second supervisor; no timeout or termination behavior is inferred from that successful run.
- Inspected retained formatting/static evidence: `task-5a2i-fix-format.log` records AST equivalence for all five files after final formatting, `task-5a2i-fix-style.log` is empty, and `task-5a2i-fix-static.log` records five AST checks plus diff-check exit0. These are inspected author-run artifacts, not fresh reviewer executions.
- No suite or additional reproduction was run: the supplied tests answer the concrete I1/I2 doubts. No source/index/HEAD change, dependency operation, storage/native/cloud action, process cleanup attempt or child agent. This report is the only write.
- The two historical unbounded I1 RED attempts are explicitly **not** completed/cleaned-up runs. Their process termination remains unverified; the reported sandbox denial is not bypassed. This does not invalidate the separately recorded bounded GREEN, and it must remain visible in execution provenance (`task-5a2i-report.md:305`).

## Downstream requirements

- ⚠️ Storage adapters must explicitly marshal `poll`, `run_helper`, `bind_device`, `save` and `confirm` to the scope creator's native thread. Passing the scope to native workers supports state/uncertainty/worker accounting, not direct cross-thread RPC (`nova/compute/device_mutation.py:90`; brief's accepted clarification).
- ⚠️ Full UUID-lock orchestration, trusted CI/source/attachment binding, real live/config observations, nested native retry/cleanup behavior, remaining storage/NIC/PVS/admin consumers and version rollout remain required downstream. The ordinary read-only disk boundary remains disclosed and unchanged; it must be resolved or qualified before claiming complete old disk semantics (`task-5a2i-report.md:335`).
- ⚠️ Local original-thread/greenlet and real DB/conductor unit results do not establish SAN/QEMU/guest, native storage-driver scheduling, hardware or HA acceptance. No feature activation is approved by this re-review.

## Assessment

**Task quality: Approved for the I1/I2 correction.** The fixes address both reproduced causes with bounded interfaces and meaningful regression coverage, without weakening immutable receipt authority, worker settlement, sticky uncertainty or descriptor collision/drift checks. The original review's other scoped conclusions stand, together with the explicit downstream and warning-baseline limits above.
