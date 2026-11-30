# Task 5e1a independent review

## Spec compliance

**Verdict: compliant with the bounded admission/accessor requirements; acceptance blocked by Important quality finding I1.** The finite version-2 requests, immutable before-image, generic effect/completion refusals, no-effect revocation, shared accessors and strict peer floor are present. This verdict does not accept actual lifecycle execution or the remaining 5e1 units.

Evidence: `nova/compute/local_power_contract.py:8-56`, `nova/db/main/local_power.py:19-108`, `nova/db/main/device_mutation.py:385-501,554-556,660-662,1244-1267,1298-1304,1339-1346`, `nova/compute/lun_startup.py:65-86`, `nova/objects/device_mutation.py:28-32,47-56`.

**Cannot verify from this diff:** actual stop/start/reboot receiver behavior, native run identity, effect settlement, boot overlay, serial/file readiness, share/task/metadata completion, SAN/QEMU/guest behavior and HA acceptance remain explicitly deferred (`task-5e1a-report.md:252-264`). The new source is not authority to activate these routes. SQLite and synchronous fake TPOOL do not validate backend lock scheduling; I1 is a concrete source-level ordering defect, distinct from that general evidence limitation.

## Strengths

- Request validation is finite and rejects caller-supplied snapshot/version evidence. The actual Nova API admits stop in active/error, start in stopped, soft reboot in active and hard reboot in active/stopped/paused/suspended/error; this unit preserves those VM states while deliberately requiring an initially empty task. Evidence: `nova/compute/local_power_contract.py:10-56`, `nova/compute/api.py:2813-2844,3598-3637`, `nova/compute/vm_states.py:70-73`, `nova/db/main/device_mutation.py:427-454`.
- Protected boot-policy capture retains the historical and authoritative current selected identities separately; only attachment identity is excluded from their comparison. Explicit clear remains distinguishable from no receipt. The existing policy-write/completion equality was not weakened. Evidence: `nova/db/main/local_power.py:33-67`, unchanged `nova/compute/pvs_contract.py:177-201`, `nova/db/main/pvs_mutation.py:40-76`, tests `nova/tests/unit/compute/test_lun_local_power.py:233-264,286-338`.
- Ownership remains bound to exact revision, owner generation, source host/node/VM/task/image and handoff destination. Generic seal/dispatch/apply/confirm cannot manufacture power authority, finish refuses version 2, and no-effect revoke restores only the saved task after checking the current state. Evidence: `nova/db/main/device_mutation.py:233-252,511-556,643-670,696-745,1244-1267,1339-1346`, `nova/db/main/local_power.py:93-108`, tests `nova/tests/unit/compute/test_lun_local_power.py:106-150,214-232,265-285`.
- Accessors retain startup request provenance and destination-specific binding provenance without constructing a fake startup request or weakening session type checks. Evidence: `nova/compute/lun_startup.py:65-86,397-409,474-508,578-585`, `nova/compute/lun_target.py:291-312`, `nova/virt/libvirt/driver.py:8156-8180,12117-12141`.
- Real object/conductor serialization is exercised with compute SQL disabled and transaction-free return boundaries. Strict MIN/VERSION 1.12, service 75 and unchanged compute RPC 6.10 are consistent with adding only an object-class method. Scheduling-disabled/forced-down service flags are positively covered as admission-only semantics. Evidence: `nova/objects/device_mutation.py:28-32,47-56`, `nova/objects/service.py:34,248-264`, `nova/objects/lun_hotplug.py:45-58`, tests `nova/tests/unit/compute/test_lun_local_power.py:179-193,248-264,349-476`; unchanged actual wire harness `nova/tests/unit/compute/test_lun_hotplug_conductor.py:38-107`.

## Issues

### Critical

None found in this bounded change.

### Important

**I1 — Local-power capture reverses the existing instance/topology lock order.**

Evidence: `nova/db/main/device_mutation.py:55-91` calls `local_power.capture(..., _topology(...))` before the instance counter CAS. `_topology` takes `FOR UPDATE` (`nova/db/main/device_mutation.py:99-103`). Existing protected instance writes acquire the instance barrier first and then topology (`nova/db/main/device_mutation.py:120-148`), as do existing ownership operations (`nova/db/main/device_mutation.py:233-252`). Actual instance updates reach this guard at `nova/db/main/api.py:2374-2382`.

For a managed VM, one transaction can hold the instance lock inside a protected instance update while a concurrent local-power admission obtains the topology lock. The update then waits for topology, and admission waits for the instance CAS. This is an actual opposite lock order, not merely missing runtime coverage. The local admission has no deadlock retry wrapper: `nova/db/main/local_power.py:82-90` uses the transaction-only decorator defined at `nova/db/main/api.py:195-210`. The competing instance-update path does have its own retry (`nova/db/main/api.py:2265-2280`), but the database may choose admission as the deadlock victim. Consequently valid admission can escape as a backend deadlock error depending on timing. Atomic rollback prevents a partial publication; it does not make the acquisition order sound.

Fix by acquiring the instance row lock before any topology lock or snapshot reads, while still capturing the original counter/task before changing either. Preserve the existing CAS checks and service → instance → topology/journal ordering; do not move snapshot capture after the increment or add external I/O. Add a focused check for the corrected acquisition order; backend concurrency qualification remains a separate limitation. No broad suite or backend installation is needed for this review finding.

### Minor

**M1 — Successful validation output is not pristine.** The report explicitly records capability/storage-client shims, synchronous TPOOL and dependency deprecations (`task-5e1a-report.md:217-224`). These are not evidence of a new feature warning, but the shim/TPOOL warnings materially constrain native/asynchronous coverage. Keep them visible in acceptance evidence and track dependency warning cleanup separately. Do not present the 205/28 results as native/backend concurrency proof or silence these warnings to imply such proof. Root already inspected the raw output; this reviewer did not rerun it.

## Named checks and review boundaries

- Read the task brief first, then full implementer report, then the complete supplied `review-1fe710b..edb8709.diff` once to EOF in three consecutive non-overlapping ranges. No git command, source inventory or full changed-file reread was used.
- **Generic ownership/effect cross-contract risk:** inspected only the unchanged portions of `_locked`, handoff/claim, dispatch/confirm/mark_unknown/apply_local and revoke that the diff context omitted or cut off. They establish that the new refusal gates are actually reached and that current revision/owner/source checks protect revocation.
- **Snapshot inputs and policy-provenance risk:** inspected unchanged `startup._topology`, PVS boot-row/input/completion helpers, `pvs_contract.boot_binding` and `storage_contract.bdm_binding`. Their inputs are database-only and preserve complete validated saved topology, current volume CI/attachment data and exact selected boot identities. Native identity is not inferred from these values.
- **Snapshot lock-order risk I1:** inspected the unchanged instance-update guard entry and transaction/retry wrappers. This provided the concrete opposing acquisition path and established that admission has no retry wrapper. No behavioral probe was run: SQLite cannot establish the target row-lock behavior, and the source ordering is explicit.
- **Finite API-state compatibility risk:** inspected only stop/start/reboot API state decorators and the two reboot VM-state constants. No network/documentation lookup or API/native invocation occurred.
- **Strict serialization/old-peer risk:** inspected `_JournalObject.obj_make_compatible` and the existing `ConductorWire` harness. The harness uses the real serializer/conductor handler with a transport substitution and restores the SQL prohibition before callbacks; the new tests are substantive boundary checks.
- No tests, style suites or compile checks were repeated. The reported 205/205 and subsequent 28/28 plus 13-path checks remain implementer evidence independently inspected by root, not new reviewer runs.
- Read-only locator attempts encountered missing guessed object filenames and one unmatched shell glob; the exact `_JournalObject` declaration was then located by a symbol-only search in `nova/objects`. These were unsuccessful reads, not validation failures. Only this ignored report was written; no source/test/index/HEAD mutation occurred.

## Assessment

**Task quality: Needs fixes.**

The finite contract, refusals, provenance and serializer tests are well scoped. Correct I1 before accepting the foundation: capture-before-mutation is required, but it must preserve the existing database lock order.
