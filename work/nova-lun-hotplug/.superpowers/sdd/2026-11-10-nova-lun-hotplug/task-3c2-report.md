# Task 3c2 — durable once-only attach executor

Status: attach implementation plus review fix round1 prepared; independent re-review is pending. The original DONE/self-review assessment below was superseded by review findings I1/I2; see the appended fix record. Full Task3/feature/native qualification remains incomplete. Base `44a8d69`, branch `feature/lun-hotplug`. Original commit **`e050e82` — Execute durable once-only LUN attach phases on compute**. Seven original implementation/test files committed. This report and validation logs remain in the existing git-ignored `.superpowers/sdd/2026-11-10-nova-lun-hotplug/` work area, as do the earlier unit reports.

## Public/internal contracts

- `nova.compute.lun_hotplug.Executor(manager).execute(context, operation_id, instance)` is the parent execution entry point. Manager supplies host, driver, volume_api and the pure device-name helper. It takes `lockutils.lock(instance.uuid, lock_file_prefix='nova-', external=True)`: the same in-process UUID semaphore used by existing `nova.utils.synchronized(instance.uuid)`, plus the external process lock. All compute/recovery containers on the same host must use the same configured lock_path **and underlying mount/inodes**. This is cooperative executor exclusion, not remote request fencing.
- `executor_identity()` lazily caches `(pid, generated UUID)`. A prefork child sees the inherited parent PID and generates a new UUID; repeated Executor construction in one process retains its identity. Simulated PID changes/reuse are covered. An already claimed operation is never automatically resumed, even by the same process identity.
- `ComputeManager.execute_lun_hotplug(context, operation_id, instance)` executes that real code without legacy error/rollback decorators. `ComputeAPI.execute_lun_hotplug(ctxt, operation_id, instance)` requires RPC6.6 and casts only operation ID plus instance to its owning compute; unsupported peers reject without fallback. Existing target6.6/service70/object fingerprints remain unchanged.
- `Executor.observe(operation)` projects only `{version: 1, operation_id, status, phase, reason_code}`. Duplicate delivery/restart returns the durable projection after instance/project/host/guard checks, with no new claim, phase mutation or native call. Turning the new-attach flag off does not block this observation. This is not an automatic fresh physical reconciliation/settlement API.
- `_Execution.check_guard`, `sealed`, `run_phase`, `bdm`, `attachment`, `connection`, `connected`, `device_phase` separate fresh durable checks, pure reads, exact sealed arguments and once-only dispatch. The shared `run_phase(phase, arguments, send, observe)` requires every prior entry of its explicit ordered flow to be CONFIRMED. Later detach should supply its own ordered flow and observations rather than duplicate or weaken this loop. `_Execution` is an internal helper, not an RPC/API object.
- `NativeAdapter.check_running()` is a narrow read-only wrapper around the existing strict `_guest()` UUID/persistence/RUNNING checks. It is used between phases where intentional live/config differences make full readiness inappropriate. Full readiness is required before planning and at the final invariant. Every native device effect is observed independently by its exact safe intent; an already present/colliding device before send prevents another attach.
- `repository.write_bdm(context, operation_id, expected_revision, phase, owner)` loads the sealed local-write arguments itself and performs only BDM create/link/CI-save inside the existing instance/topology/operation writer guard. Dispatch and confirmation remain separate commits. It never performs external I/O. The shared repository `_locked` and terminal instance CAS now also enforce original project identity, preventing a stale worker from advancing after project drift.

### Canonical admission request for Task4

Exactly these six keys are required:

```json
{
  "version": 1,
  "device_type": "lun",
  "disk_bus": "scsi",
  "delete_on_termination": false,
  "device": null,
  "tag": null
}
```

Version must be an integer1 (not boolean). The volume UUID is already fixed by the journal and is not duplicated in this request. `device` is null or an exact `/dev/sd[a-z]+` string. An accepted non-null name must be returned unchanged by the pure manager/driver helper, otherwise the request fails before effects; saved BDM/name and disk target preserve it. Null lets that helper choose a stable name which is sealed before the first effect. Non-null tags are explicitly unsupported in this unit, rather than silently discarded, because their guest metadata semantics are not wired yet. Fixed values above are mandatory; unknown/missing keys, arbitrary paths, connection_info, native intents, proof bits, BDM IDs and attachment IDs are rejected. Task4 must normalize the HTTP representation into this shape.

Admission rereads the actual volume project/status/type UUID/encryption/multiattach/attached references, independently queries all attachment reservations, verifies driver support, flag and allowlist, and obtains fresh strict native readiness. Before Cinder create it repeats the volume/reservation checks. An allowed volume type does not waive protocol/whole-device/WWID authorization.

`attachment_record(record)` handles **actual Nova-translated** Cinder records: reserved fields are top-level, while mapped status/instance/volume metadata can be inside connection_info. It rejects missing or contradictory identity/provenance. Tests call the real `_translate_attachment_ref` for every stateful Cinder response. `prepared_ci` verifies any backend data.volume_id/top-level serial/volume_id against the authoritative operation/attachment/BDM volume before adding missing `serial=volume UUID`. The backend-without-data.volume_id success case is covered; this copies no legacy cleanup behavior.

## Ordered attach flow and sealed payloads

Each phase payload is `{version: 1, kind: 'attach', phase, flow: [ordered phase names], arguments: {...}}` under the repository's canonical SHA256 seal. All sends consume the freshly reloaded, hash-verified payload. JSON map key order is not execution order. The flow omits controller phases when an existing durable controller is validated and reused.

Before phase1: choose immutable BDM UUID/name with the pure helper; obtain pure native topology plan; persist BDM identity, all NOT_SENT phases and topology reservation under the owner/revision guard. The first sealed phase includes a semantic plan (device name, BDM UUID, original volume-type UUID and planned machine/controllers/allocations/preserved devices). DB timestamps and mutable revision bookkeeping are excluded. Each subsequent guard check compares the reserved semantic topology to that sealed plan. Only the new allocation's first physically proved WWID is added after connect; later uses prove it again.

| Order / phase | Exact sealed arguments and proof |
| --- | --- |
| 1 `bdm_create` | Native BDM values plus semantic plan. Guarded repository create uses immutable UUID/instance/volume/name, lun/scsi, volume source/destination, boot_index=-1, delete_on_termination=false. Fresh actual BDM read proves all supplied values. |
| 2 `attachment_create` | volume_id + instance_id. Call `attachment_create_once`; normalize response, independently show the ID and validate original instance/volume/reserved state, persist attachment ID before confirmation. |
| 3 `bdm_link` | attachment_id. Guarded BDM update and fresh equality proof. |
| 4 `controller_live` | Exact protected XML plus Task3b attach/live intent/hash. Check ownership/RUNNING and current ABSENT; call native once; observe exact MATCH. |
| 5 `controller_config` | Same controller, attach/config intent; exact separate persistent proof. Empty retained controllers are reused and never unplugged. |
| 6 `attachment_update` | attachment_id, trusted driver connector, mountpoint. Recheck reserved attachment/BDM ownership before `attachment_update_once`; compare real translated response with independent fresh attaching record. |
| 7 `bdm_prepare` | Serialized prepared connection_info. Native `connection_intent` validates protocol/authorization before this write; guarded BDM save and fresh equality proof. |
| 8 `connect` | Original Task3b connection intent, with BDM/attachment/volume IDs, entire prepared-CI hash and original Cinder target/LUN authorization. Fresh protected CI and current attachment authorization must match. Call `execute_connection` once; derived path stays protected. Strict whole-device + protocol + WWID + inventory proof must report CONNECTED. |
| 9 `bdm_connected` | Exact serialized derived CI after connect. Guarded save/equality proof, then a fresh physical proof from actual protected BDM. Persist verified allocation WWID before QEMU. |
| 10 `disk_live` | Exact protected XML and native attach/live intent, safe identity, observed paths, separate original authorized_paths and connection_ref. Check current protected BDM against sealed derived-CI payload, attachment identity and original Cinder authorization; require exact reference/hash/WWID and native ABSENT before sending. Observe exact MATCH. |
| 11 `disk_config` | Same protected disk with separate attach/config intent and actual persistent proof. |
| 12 `attachment_complete` | attachment_id. Before once-only complete, recheck attachment ownership, protected connection/physical identity, and both exact disk matches. Independent attachment observation must show attached. |

No DB writer transaction spans native effects or observations. The 48-point interruption matrix checks that every send sees a committed DISPATCHED from an independent DB context, and that the original context has no active enginefacade session at the I/O boundary. Fresh durable guard and RUNNING checks occur before and after sends and before confirmation. A stopped domain or moved owner cannot advance to the next effect.

Final success additionally proves full native readiness, saved topology, fresh BDM/name/IDs, exact sealed derived-CI/hash, actual physical connection/WWID/original authorization, both device scopes, exact attachment ownership/status, unique all-attachments view, and **independent volume** identity/project/type/encryption/multiattach/in-use/attached reference. The volume check is independent because Cinder can save attachment ATTACHED before its volume-state write. Only this internal proof sets invariant_verified, followed by guarded terminal finish. A later finish failure clears the proof bit when normal ownership still permits a journal update.

## Failure/once-only behavior

- Ordinary pre-effect rejection can finish failed and restore the original topology snapshot, leaving no phantom new controller/allocation. Crash/termination after claim is deliberately not automatic rollback/resume.
- Once any effect is dispatched or confirmed, failure retains BDM, transport, attachment, reserved topology and operation/task guard. DISPATCHED becomes UNKNOWN and status needs_reconciliation with safe `attach_uncertain`, when original ownership/state still permits that write. If the owner/project/host/task/vm-state guard has changed, no normal writer can advance; the existing durable evidence remains, potentially running/DISPATCHED, for the later explicit recovery protocol.
- Lost create responses never cause another create. A unique fresh instance/volume attachment match may be recorded as a candidate attachment_id while the phase remains uncertain; it does **not** prove no delayed duplicate exists. Lookup failure still records uncertainty rather than skipping the failure transition. BDM UUID was persisted before create and actual DB row/resource presence is checked throughout the interruption matrix.
- No reset to NOT_SENT, no replay of DISPATCHED/UNKNOWN after restart, no automatic takeover, timeout-based fencing, cleanup, disconnect, attachment deletion, BDM deletion, controller detach, VM shutdown/reboot/reset/pause. Unsupported `detach` fails before effects in this intermediate unit; there is no fake successful detach.

## TDD and validation evidence

Working directory: `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`. Existing `.venv` and `validation/run-unit.py` only. Every test/style command captured its own process exit. All retained logs are in `task-3c2-validation/` beside this report.

Common command prefix:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py
```

| Log(s) | Command selection / expected RED and verified GREEN |
| --- | --- |
| `attach-red.log`, `attach-green.log` | `nova.tests.unit.compute.test_lun_hotplug` initially contained the integrated success test. RED exit1, 1 failure asserting executor module missing; GREEN exit0, 1/1 after complete flow. |
| `matrix-red.log`, `matrix-green.log` | Entire executor module + `nova.tests.unit.compute.test_rpcapi.ComputeRpcAPITestCase.test_lun_execute_requires_66_without_fallback`. RED exit1, 71 tests: missing real manager/RPC entry points plus incorrect acceptance of mutated protected CI and independent volume-state drift (3 failures/1 missing-API error). GREEN exit0, 71/71. Includes all 12 phases x 4 interruption positions. |
| `guards-red.log`, `guards-green.log` | Entire executor module. RED exit1, 80 tests/3 failures: lost-create lookup failure left running status, project drift advanced the journal, and mutable topology silently changed reserved address. GREEN exit0, 81/81 after fixes plus the identity test. |
| `identity-red.log` | Exact `LunExecutorTest.test_executor_identity_is_stable_per_process_and_not_reused_pid`, exit1/1 expected failure from import UUID+reused PID. PID-aware lazy UUID passes in guards/final GREEN. |
| `send-red.log` | Exact executor tests `test_attachment_ownership_rechecked_before_cinder_update`, `test_disk_collision_before_send_never_issues_native_attach`, `test_future_phase_cannot_skip_confirmed_dependencies`; exit1, 3 tests/2 failures. Ownership drift still sent update and a present disk was attached twice; dependency skip already rejected. |
| `cinder-send-red.log` | Exact executor tests `test_volume_reservation_rechecked_before_create_send`, `test_attachment_ownership_rechecked_before_complete_send`; exit1, 2/2 expected failures before send-time rechecks. |
| `send-green.log` | Entire executor module after the send checks, exit0, 86/86. |
| `finish-red.log` | Exact `LunExecutorTest.test_finish_failure_invalidates_the_saved_proof_bit`, exit1, 1 failure: invariant_verified survived failed terminal commit. Covered GREEN by regression/final below. |
| `shared-lock-red.log` | Exact `LunExecutorTest.test_external_uuid_lock_excludes_a_separate_process`, exit1, 1 failure: a separate `lun-hotplug-UUID` lock did not hold Nova's legacy UUID semaphore. Corrected to the same UUID/nova- namespace; final GREEN proves in-process exclusion and a real separate Python process cannot acquire the fcntl lock during connect, but can after completion. |

Test-fixture diagnostics are not product RED proofs: the first success run required configuring a temporary oslo lock_path; the initial matrix used wrong enginefacade exception/module names, wrong context-manager accessor and compared an OVO list to a Python list (`matrix-diagnostic.log`, 62 failures/2 errors). They were corrected before meaningful `matrix-red`. An intermediate sealed-plan attempt included DB datetime bookkeeping which the strict JSON encoder rightly refused; the final plan contains only immutable semantic fields. The initial style diagnostic contains formatting findings, all fixed. These do not relax production checks.

Directly affected regression, `regression-green.log`: **exit0, 615/615 passed**, after the proof-bit correction:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_contract nova.tests.unit.compute.test_rpcapi nova.tests.unit.volume.test_cinder nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.objects.test_lun_hotplug nova.tests.unit.objects.test_service nova.tests.unit.objects.test_objects nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.privsep.test_lun_hotplug nova.tests.unit.virt.libvirt.test_lun_topology nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_lun_hotplug_capability_and_adapter_factory
```

The only subsequent behavioral change was UUID-lock namespace alignment. Final directly covering command, `final-green.log`: **exit0, 95/95 passed** (87 executor, 7 read-only manager contract, 1 strict execute RPC):

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_contract nova.tests.unit.compute.test_rpcapi.ComputeRpcAPITestCase.test_lun_execute_requires_66_without_fallback
```

Final style command, `style-green.log`: **exit0, empty**. No new ignore or per-file exception:

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/compute/lun_hotplug.py nova/db/main/lun_hotplug.py nova/compute/manager.py nova/compute/rpcapi.py nova/virt/libvirt/lun_hotplug.py nova/tests/unit/compute/test_lun_hotplug.py nova/tests/unit/compute/test_rpcapi.py
```

Separate `git diff --check` and staged diff check: **exit0**, empty. Existing macOS shim/storage-client/synchronous-tpool notices, pbr/distutils, SQLAlchemy, oslo_concurrency/eventlet and policy deprecation notices remain; test output is not warning-free. No full project/tox/native suites or full compute manager suite are claimed. No dependencies, harness changes, cloud/host/VPN/network effects or neighboring checkout edits.

## Self-review and remaining units

Reviewed phase order, committed dispatch boundaries, immutable flow/payload/hash/BDM/name/topology, original versus observed storage authorization, translated attachment provenance, CI preparation, runtime owner/RUNNING checks, exception-safe uncertainty, independent volume/attachment final proof, restart no-replay, retained resources, source separation and all seven scoped diffs. Self-review drove the concrete RED/GREEN corrections above. New executor module is 610 lines and focused on this single workflow/safety loop; no unplanned file split or unrelated refactor. No known correctness blocker remains in the attach unit.

Task3c3 must add actual detach: identify the original managed BDM/volume/alias/address, verify immutable original protected references, live detach once and independently prove absence, config detach once/prove absence, then disconnect, attachment delete, BDM delete and `release_allocation` including departing preserved-device descriptor; retain every controller. It must use the sealed-phase loop and add equivalent interruption/resource tests. Safe detach/recovery/restoration remain independent of the new-attach flag. Unsupported detach is explicitly not implemented here.

Task4 must normalize the documented request, perform API policy/admission checks and sanitized operation/topology/status exposure. Lifecycle/guard integration is later Task5. Explicit recovery settlement/ownership transfer is later Task6; a current MATCH/ABSENT or timeout/heartbeat expiry never settles an ambiguous old effect. Persisted uncertain operations are intentionally left guarded here.

Tests use real SQLite/OVOs and the real NativeAdapter with stateful external Cinder records, domain XML and transport fakes. They do not qualify real Linux privsep/sysfs/DM, real QEMU/libvirt asynchronous behavior, SAN/os-brick effects, guest hotplug, production DB concurrency/HA, deployed shared-container lock mounts, fencing or runtime recovery. **Native qualification remains false**, and the feature remains disabled by default and unexposed to tenant API in this unit.

## Review fix round1 — I1/I2 (2026-11-12)

Fix base: `e050e82`. Independent review in `task-3c2-review.md` reproduced two Important defects: I1 allowed an external mutation after owner/RUNNING drift during a pre-send read; I2 allowed terminal success after disappearance of the durable allocation WWID. The five-file fix already developed before the daemon restart was preserved and audited, rather than reimplemented. No additional production/test change was needed during the recovery audit. Independent re-review must still accept this fix; this record does not mark the complete feature or native qualification done.

### Changed contracts and safety boundaries

- `NativeAdapter.execute_device(intent, config, *, before_send=None)` and `execute_connection(intent, connection_info, *, bdm_uuid, attachment_id, before_send=None)` accept an optional trusted internal callback. The coordinator always passes `_Execution.check_guard`. The adapter runs the callback after its own potentially blocking validation/physical or volume-driver lookup reads and directly before its single mutation. The callback is neither serialized into the intent nor accepted from API/RPC input. Existing direct native callers retain their signatures/behavior when omitting it; future coordinator effects must supply it.
- Cinder create/update/complete callbacks explicitly call the fresh guard after their volume/attachment/physical/device observations and immediately before the once-only Cinder call. `check_guard` performs strict native RUNNING observation first, then fresh durable operation/instance/topology ownership checks, so a host change during that last native read is rejected. During the send window, `_dispatch=(phase, committed_revision)` requires the exact committed operation revision, current phase and DISPATCHED state. A same-owner transition to UNKNOWN or any intervening revision change cannot retain permission to send.
- The existing 12-phase attach flow and FLOW_VERSION remain unchanged; no new phase, replay, retry, takeover or cleanup path was introduced. Dispatch still commits separately before native I/O, and no DB transaction spans the native mutation. A rejection after dispatch retains uncertainty/resources and the active operation/task guard. If host ownership has changed, the normal writer cannot advance the journal and leaves its existing DISPATCHED evidence for explicit recovery. Same-owner rejection records UNKNOWN/needs_reconciliation. A restarted executor never resends it.
- The first successful `observe_connected` identity is copied immediately into protected execution state and sealed as `bdm_connected.arguments.identity`, together with the exact derived CI write. `repository.write_bdm` verifies the identity's BDM/volume/canonical-CI hash reference and nonempty WWID, then persists allocation WWID and BDM CI inside the same guarded writer transaction. An existing different WWID conflicts. Failure of the local BDM write rolls back both updates. Dispatch/confirmation remain independent commits.
- `require_saved_identity` requires the nonempty, already-normalized WWID from that immutable first seal to equal the durable allocation value. `check_plan` allows first discovery only before the guarded connected-BDM write/confirmation; after persistence, `connected` and final proof require exact saved identity and compare physical WWID, protocol, original authorized_paths and protected connection_ref to the first seal. Missing/changed/unnormalized durable WWID cannot be silently rediscovered. Final disk proofs also explicitly compare their sealed WWID to that identity.
- Native state and DB ownership are separate systems: an out-of-band domain change strictly after its final successful observation remains possible. This fix closes changes during the operation's own pre-send observations; it does not claim atomic DB/libvirt fencing. No repeated final polling or transaction across native I/O was added. Lifecycle writers honoring the operation guard remain a Task5 obligation.

### Meaningful regression coverage and retained RED/GREEN

The integrated tests use the real SQLite repository/OVOs and NativeAdapter with stateful fake Cinder records, domain XML and transport. The new read-window matrix injects drift while the target phase is already durably DISPATCHED: create volume read, update/connect/controller attachment read, adapter connection-driver lookup, adapter disk physical inspection, completion persistent-device observation, and final native RUNNING read. Both host drift and stopped-domain cases assert that the target effect did not occur, resources and operation guard remain, and a later delivery cannot replay after the test restores the host/domain. This retains the reviewer's original create-host and connect-domain repro boundaries and adds host/revision drift during the final native read. Native unit tests independently prove read -> callback -> effect ordering and zero mutation when the callback rejects.

Identity tests prove the first identity is actually sealed, a changed physical WWID after connect cannot be adopted, loss before connected-BDM confirmation blocks QEMU, and missing/changed/unnormalized durable WWID after connected-BDM or attachment-complete confirmation cannot produce success. The atomic-write regression reads the staged WWID inside the actual writer transaction, forces the BDM update to fail, and proves both allocation WWID and derived CI rolled back while transport/resources remain guarded. A mutation-boundary test asserts no enginefacade transaction is active at any of the eight external effects. The earlier 48 interruption cases remain in the executor module.

All following logs were retained unchanged in `task-3c2-validation/`; their summaries were inspected after restart. With common prefix `NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py`:

| Retained log | Selection and outcome |
| --- | --- |
| `review1-red.log` | `nova.tests.unit.compute.test_lun_hotplug`: 112 tests, exit1, 22 expected failures before the fix. |
| `review1-i1-green-i2-red.log` | Same module: 112 tests, exit1, 7 remaining intentional I2 failures after I1. |
| `review1-green.log` | Same module: 112 tests, exit0, OK after both fixes. |
| `review1-send-revision-red.log` | Exact executor `test_review_dispatch_revision_during_final_native_read`, `test_review_connected_bdm_failure_rolls_back_wwid_with_ci`, native `test_device_guard_hook_runs_after_physical_read_before_mutation`, `test_connection_guard_hook_runs_after_driver_read_before_mutation`: 4 tests, exit1, 1 expected failure proving a same-owner UNKNOWN/revision transition still allowed send before `_dispatch` binding. |
| `review1-focused-green.log` | Entire compute executor + native adapter modules: 153 tests, exit0, OK. |
| `review1-final-green.log` | Entire executor, native adapter, DB repository, LUN objects and manager-contract modules plus three LUN RPC tests (execute gate, preflight gate, unknown preflight response): 202 tests, exit0, OK. |
| `review1-style.log`, `review1-style-green.log` | Initial formatting findings, then corrected code passes style with empty output. These are style diagnostics, not product RED tests. |

### Fresh post-restart verification of the exact saved fix

Working directory: `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`. Existing runner and `.venv` only. One focused regression run, without repeating the historical 615-test selection:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_hotplug nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.objects.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_contract nova.tests.unit.compute.test_rpcapi.ComputeRpcAPITestCase.test_lun_execute_requires_66_without_fallback
```

`review1-resume-green.log`: **200 tests in 20.418s, OK; exit0** stored independently in `review1-resume-green.exit`. Composition: 115 executor, 39 native adapter, 32 DB, 6 LUN object, 7 manager-contract, 1 execute-RPC tests. The count differs from retained 202 only because unchanged preflight RPC gate/unknown-response tests were not repeated. This freshly covers the original review repros, new actual-read windows, immutable identity, atomic rollback, no open transaction, old interruption matrix, manager wiring and execute RPC.

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/compute/lun_hotplug.py nova/db/main/lun_hotplug.py nova/virt/libvirt/lun_hotplug.py nova/tests/unit/compute/test_lun_hotplug.py nova/tests/unit/virt/libvirt/test_lun_hotplug.py
git diff --check
```

`review1-resume-style.log` and `review1-resume-diff-check.log`: **empty, exit0**, with separate `.exit` files. No new ignores/per-file exemptions. A separate staged diff check is recorded before commit. All prior logs remain present.

### Recovery audit and limits

Audited all five saved diffs, I1/I2 against the actual send/read ordering, same-owner revision invalidation, sealed first identity, protected CI hash, original storage authorization, writer transaction/rollback and unchanged phase flow. No speculative scope expansion or unresolved new attach-scoped issue was established by that audit. The fix is ready for independent re-review; its approval is not presumed.

Existing dependency/harness notices remain visible: macOS capabilities shim, unavailable import-only storage_client, synchronous fake-I/O tpool mode, pbr/distutils, SQLAlchemy and oslo_concurrency/eventlet deprecations. M1 remains disclosed; this is not warning-free output. No dependencies installed, no harness/neighboring source edits, no host/cloud/network effects. No production MariaDB concurrency/HA, deployed lock mounts, Linux DM/sysfs/privsep, real Cinder/libvirt/QEMU/os-brick/SAN/guest/fencing qualification. Feature remains disabled by default. Task3c3 detach/full matrix, Task4 API/policy, Task5 lifecycle exclusion and Task6 explicit settlement/ownership transfer remain outstanding.

Fix commit: **`b5d4473` — Fence LUN attach sends after reads and preserve first identity**. Exactly the five audited implementation/test files were committed (439 insertions, 25 deletions). `review1-resume-staged-diff-check.log` is empty, `.exit` is 0. The report and all evidence remain in the ignored SDD directory, outside the source commit. Independent re-review is the next gate.
