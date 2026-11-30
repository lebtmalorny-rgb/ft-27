# Task5a2i — common receiver, local checkpoint and descriptor completion

Status: DONE_WITH_CONCERNS, common internal unit with combined I1/I2
correction ready for independent re-review. See correction section below for
latest synchronization contract, bounded106-test GREEN and historical RED hangs.
Reviewed base: `7a221ea899e2dd735d7b1734e198238c8319ece9`; branch
`feature/lun-hotplug`. Explicit controller source release superseded the brief's
PREPARATION label. Sole source/test implementer, no children, dependencies,
remote/native actions, service restart, deployment, push or feature activation.
Scoped commit: `d84cb72a54626d92affae1e593faaee9d20100b5`
(`Add common flow2 device receiver and retained attach receipts`).
`git commit -m "Add common flow2 device receiver and retained attach receipts"`
returned exit0,12 files/1923 insertions/58 deletions. Precommit
`git diff --cached --check` returned0. Postcommit `git status --short` is empty.
Source ownership is released for controller/independent review.

## Concrete implemented contracts

- `volume_attach` flow2 is an exact new request branch. Required keys are
  `version=2, volume_id, device, device_type, disk_bus, delete_on_termination,
  tag, multiattach, boot_index, guest_format`. The actual shared ordinary helper
  retains nullable device_type/disk_bus and `boot_index=None, guest_format=None`;
  delete_on_termination is an explicit boolean. Source/destination remain fixed
  volume. Disk/CD-ROM are supported; a null device type means the ordinary disk
  default at verification. Missing keys fail before admission. Flow1 requests,
  records and receipts remain readable and are never rewritten/defaulted to2.
- OVO `InstanceDeviceMutation.VERSION=MIN_VERSION='1.1'`; new remotable
  `require_contract(context, flow_version)` and purpose-specific
  `write_volume_attach_state`. Internal receiver/dispatch call the remote
  contract check before protected work. An actual old1.0 conductor registry
  rejects before claim; explicit1.0 serialization refusal is tested. Fingerprint
  is `1.1-1c57f5d7814553ba8f8c460a8ca49195`. Service70/RPC6.6 are unchanged.
- `_reserve_device_mutation(context, instance, token_id, handoff_generation,
  step)` is an INTERNAL manager consumer, not an advertised RPC wrapper. It
  validates fixed reserve step, instance/project/host/flow, derives local host
  from manager and fresh UUID receiver identity, claims once, then uses the
  shared ordinary capability/candidate helper and the real driver name selection
  or fallback under the existing instance naming lock. Legacy reservation uses
  that same preparation and normal OVO create, including capability errors
  before BDM reads. Actual libvirt selection ignores requested device as before;
  request retains the original suggestion and the seal/result store chosen name.
- The controller approved flow2-only `handoff.return_host` for API→compute
  reservation: it is captured from authoritative source API owner_host, retained
  through claim, and checked for compute→API reserve_attachment handoff. It is
  never accepted from receiver payload. Flow1 handoff shape is unchanged.
  Duplicate/lost claim reads saved busy status; returned winning claim alone
  continues. Lost handoff reads saved reservation/return identity. A delayed
  winning receiver can finish after caller stops waiting. No BDM cleanup or
  automatic stale-name reselection occurs. Real DB conflicts cover duplicate
  candidate names and first-LUN exclusion.
- `write_volume_attach_state(context, token_id, *, expected_revision, owner,
  grant, bdm_uuid, volume_id, attachment_id, connection_info, volume_size)` is
  restricted to flow2 compute_volume_attach and one `bdm_connected` checkpoint.
  It takes existing instance barrier→topology→mutation locks/current authority,
  matches immutable grant/resources, reservation fields, exact previous BDM
  CI/size and topology revision, then atomically writes only CI/size and receipt.
  Parent remains DISPATCHED. No generic ORM dictionary, bypass or callable DB
  writer was added. Discovered CI is persisted in protected BDM; local receipt holds CI hash.
  The sealed expected preimage can retain prior CI.
- Receipt contains checkpoint/token/phase/seal/grant/owner generation, canonical
  input/output hashes and output identities, exact before_revision R and
  committed_revision R+1, and its own full-body hash. The fixed input is resource
  IDs + canonical CI hash + size; its stored-state output has the same shape.
  Original immutable grant retains dispatch revision R. Zero receipts require R;
  one exact same-grant receipt requires R+1. Extra/broken/hash-altered links,
  unrelated revisions, wrong owner/resource/payload and ABA reject. Other phases
  retain exact dispatch-revision authority. Parent confirm/UNKNOWN accepts only
  the narrow validated chain and current authority; confirm records original
  dispatch_revision and exact local_receipt_hash. Final confirmed state accounts
  for exactly the one additional confirm CAS, not arbitrary later revisions.
- Exact local replay with original R or current R+1 checks CURRENT scope/state/
  owner/grant and actual BDM output, then returns unchanged saved record without
  another BDM write, receipt or token revision. Failed BDM+receipt transaction
  rolls both back. UNKNOWN/current invalidation cannot replay the checkpoint.
- `dispatch_attach(...instance_uuid, project_id, expected_revision, owner,
  phase, intent_hash)` constructs `_AttachInvocation` only from a newly returned
  dispatch. Saved rows cannot recreate execution through a public resume method.
  Scope copies record/owner/grant, checks current authority before starting,
  starts retained helper once, serializes local writes, tracks explicitly passed
  workers, waits for all workers before confirmation and latches uncertainty.
  Polling never clears uncertainty or revives execution. Valid full proof still
  cannot confirm while a registered worker remains unsettled.
- `DriverVolumeBlockDevice.attach(..., device_mutation_scope=scope)` binds that
  invocation to one actual device BEFORE native peers. Only the concrete volume
  attach class/method accepts the seam. `save()` routes through purpose-specific
  writer; actual update_db finally uses the same receipt on success and skips
  mutation on error/uncertainty. Modern helper failure skips its existing native
  cleanup when scoped and retains any saved checkpoint. Unscoped helper/save
  behavior remains unchanged and is tested concurrently with a retained scope.
  No global save monkeypatch, ContextVar or remote serialized scope is used.
- Pure `nova.virt.libvirt.device_mutation.capture` consumes exact running
  live+config or stopped config observations and canonicalizes ordinary
  `_snapshot` descriptors/addresses/controller representations. It verifies
  stored machine/controllers/allocations/descriptors, including managed LUNs.
  `disk_attach` permits exactly one target addition, preserves every other
  frontend descriptor/controller, checks exact saved resource binding, explicit
  source/transport expectation and CD-ROM readonly. `interface_attach` is the
  pure port/MAC identity/addition validation primitive only, not a wired NIC flow.
  Backend paths/raw XML/CI do not enter the verification result.
- Flow2 helper intent includes exact IDs, previous CI/size and captured baseline
  (instance, topology revision/preimage hash, scopes and canonical snapshot).
  Its strict result is exact IDs + `attached=True` + verification containing
  kind/baseline_hash/result_hash/delta/binding/scopes/source_hash/readonly.
  DB checks shape, hashes, CI receipt linkage and resource identity; it also
  rejects rehashed malformed/noncanonical/colliding addresses or aliases.
  Native truth is still the trusted observation coordinator's responsibility.
- Existing concrete volume_attach finish now checks all named results, current
  BDM/checkpoint, original topology preimage/revision and result linkage. In one
  transaction it appends only the validated descriptor, increments topology
  once, persists terminal receipt and closes token. Machine, managed controllers,
  allocations, unrelated descriptors and active LUN pointer remain unchanged.
  Ordinary finish clears no unrelated task state. Rollback includes topology,
  terminal receipt and closure; exact terminal replay increments nothing.
  Unmanaged success creates no topology; flow1 managed finish still rejects.

## Boundaries and required downstream work

This is NOT full Task5a/5a2 completion or rollout permission. The internal reserve
consumer is wired only for targeted tests/internal callers. Public API producers,
compute RPC wrapper, service71/RPC6.7 advertisement, full storage/NIC/PVS/admin
consumers and safe direct-call qualification remain their later5a2 packages.

Storage must own the actual UUID-lock orchestration across capture → seal →
returned dispatch → retained native helper → settled workers → observed native
verification → confirm/finish. The common primitives do not themselves fetch
libvirt XML, infer backend source from a driver-specific CI, or hold that entire
storage operation's UUID lock. `capture`/`disk_attach` are pure observations;
source expectation must come from a trusted storage adapter and exact attachment,
not tenant input or current-cache guessing. Matching XML can never clear scope
uncertainty or a persisted UNKNOWN. Scoped native peers in tests are doubles.
Full nested retries, native worker/cleanup interception, swap/snapshot/BDM PUT,
offloaded/no-domain, detach/replace and NIC durable finish are not claimed.

Supported common disk-bus request values are null/ide/usb/virtio/scsi/sata;
ordinary read-only disks beyond required readonly CD-ROM semantics fail closed.
Additional demonstrated successful helper save fields require explicitly bounded
checkpoint extensions with their consumer. No generic save fallback exists.

## Verification and self-review

- Affected regression: **685 tests, 685 passed, 0 skipped, exit0**,101.194s,
  `task-5a2i-regression-final.log`. Includes existing DB/OVO/conductor/ordinary
  helper/LUN/manager reservation tests and new flow2 tests. Not a full Nova suite.
- After that run, self-review found missing-handoff input raised AttributeError;
  fixed after RED7, then real conductor **30/30**, exit0,2.371s (`green7`).
- Self-review also found hash linkage alone accepted rehashed malformed delta;
  RED8 confirmed it. Repository structural validation was added; final focused
  DB/conductor/pure descriptor/LUN topology run **97/97**, exit0,3.544s (`green8`).
  No unrelated broad rerun. Subsequent two formatting changes were checked
  AST-equivalent, no behavior changes after that final GREEN.
- Cached flake8 E/F/W: exit0 across all12 changed/new Python files; final log
  empty. Base7a221ea same tracked changed files also exit0. **0 introduced and
  0 unchanged baseline findings** remain; `style-baseline.log` records this.
  Full Nova hacking is not claimed. `static.log`: all12 files AST parsed,
  `git diff --check` exit0. No dependency changes.
- Initial affected368-run exposed expected version/fingerprint update plus two
  real legacy reservation ordering regressions. Corrected capability validation
  before BDM read, explicit MIN1.1 compatibility refusal and expected fingerprint.
  All other affected tests passed in that run; no baseline failure was hidden.
- Existing macOS capabilities shim fails actual Linux calls closed; VSBD shim is
  import-only. Final broad regression used NOVA_UNIT_SYNC_TPOOL=1 for fake I/O;
  it does not prove asynchronous libvirt/tpool/native scheduling. Green8 did not
  use that shim. Eventlet worker tests use actual GreenPool and scope locking;
  native threaded adapters remain downstream. Existing deprecation warnings
  remain. Real SQLite DB/conductor serialization/WAL admission regressions ran;
  MySQL/PostgreSQL, native Cinder/libvirt, hardware or cloud acceptance did not.

Self-review covered version/readability, reservation defaults/actual driver name,
fixed handoff origin, no replay-created execution, current authority and ABA,
exact receipt chain/preimage/output hashes, both actual save paths, no hidden
OVO fallback, worker settlement, strict descriptor identity/collisions/scopes,
atomic managed topology+receipt+closure, unchanged legacy behavior and scope.

## Exact commands and retained development logs

All commands run in `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`.
For the test table, expand aliases below into exact space-separated arguments.
Command is `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py
<arguments> > .superpowers/sdd/2026-11-10-nova-lun-hotplug/<log> 2>&1`.
Only regression1/regression-final/green6 additionally set
`NOVA_UNIT_SYNC_TPOOL=1` before `.venv/bin/python`.

Early tool commands through green5 appended `; tail -N <log>` for display:
those shell wrappers returned0 even when unittest FAILED. Their table entries
report actual log outcome, not a false passing shell status. Direct commands
from red6 onward retained runner exit codes (0 or1) separately. Failed fixture
experiments and failed implementation iterations remain on disk.

Aliases:
- D = `nova.tests.unit.db.main.test_device_mutation`
- D2 = `nova.tests.unit.db.main.test_device_mutation_v2`
- C2 = `nova.tests.unit.compute.test_device_mutation_v2`
- P2 = `nova.tests.unit.virt.libvirt.test_device_mutation`
- P = `nova.tests.unit.virt.libvirt.test_lun_topology`
- V = `nova.tests.unit.objects.test_objects.TestObjectVersions`
- M = `nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase`

| Log (prefix task-5a2i-) | Arguments | Outcome/exit |
| --- | --- | --- |
| red1.log | D2 |6 errors: borrowed fixture super misuse; tail wrapper0 |
| red1b.log | D2 |6run,5errors: actual flow2 request rejected; tail0 |
| green1.log | D2 D |38run,1 test argument duplicate-grant error; tail0 |
| green1b.log | D2 D |38pass; tail0 |
| red2.log | P2 |5errors: new pure module absent; tail0 |
| green2.log | P2 P |51pass; tail0 |
| red3.log | C2 |11run,9errors: new scope/receiver/OVO methods absent; tail0 |
| green3.log | C2 |11run,6errors: receiver pending/test used nonexistent BDM getter; tail0 |
| green3b.log | C2 D2 |17run,3errors: frozen dirty-field false rejection and missing fixture root name; tail0 |
| green3c.log | C2 D2 |17pass; tail0 |
| red4.log | D2 |10run,3errors: flow2 final result unsupported; tail0 |
| green4.log | D2 C2 |24pass; tail0 |
| red5.log | C2 |21run,1failure: wrong binding reached native peer;1 fixture host-arch error; tail0 |
| green5.log | C2 |21pass; tail0 |
| regression1.log | broad command below without final four LUN modules |368run,1fingerprint failure/3errors (compat + two capability-order); tail0 |
| red6.log | C2.DeviceMutationV2ConductorTest.test_aba_before_helper_start_prevents_native_send |1failure; exit1 |
| green6.log | C2 V M.test_reserve_block_device_name_raises M.test_reserve_block_device_name_multiattach_raises |28pass; exit0 |
| acceptance.log | C2 D2 P2 |47pass; exit0 |
| regression-final.log | full command below |685pass; exit0 |
| red7.log | C2.DeviceMutationV2ConductorTest.test_receiver_without_handoff_rejects_before_claim C2.DeviceMutationV2ConductorTest.test_delayed_winning_receiver_survives_caller_timeout |2run,1missing-handoff error; exit1 |
| green7.log | C2 |30pass; exit0 |
| red8.log | D2.DeviceMutationV2Test.test_rehashed_invalid_descriptor_cannot_complete |1failure; exit1 |
| green8.log | D2 C2 P2 P |97pass; exit0 |

Exact affected regression command:

```sh
PYTHONDONTWRITEBYTECODE=1 NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.db.main.test_device_mutation nova.tests.unit.db.main.test_device_mutation_v2 nova.tests.unit.db.main.test_device_mutation_concurrency nova.tests.unit.compute.test_device_mutation_contract nova.tests.unit.compute.test_device_mutation_conductor nova.tests.unit.compute.test_device_mutation_v2 nova.tests.unit.objects.test_device_mutation nova.tests.unit.objects.test_objects nova.tests.unit.virt.test_block_device nova.tests.unit.virt.libvirt.test_device_mutation nova.tests.unit.virt.libvirt.test_lun_topology nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_reserve_block_device_name_with_tag nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_reserve_block_device_name_raises nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_reserve_block_device_name_multiattach nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_reserve_block_device_name_multiattach_raises nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_reserve_block_device_name_raises_on_duplicate nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.objects.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_conductor nova.tests.unit.compute.test_lun_hotplug > .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a2i-regression-final.log 2>&1
```

Exact final style command (exit0); style1/2 retained initial new formatting
findings, style3 retained the final two E501 findings before AST-equivalent fix:

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/compute/device_mutation.py nova/compute/device_mutation_contract.py nova/compute/device_mutation_repository.py nova/compute/manager.py nova/db/main/device_mutation.py nova/objects/device_mutation.py nova/virt/block_device.py nova/virt/libvirt/device_mutation.py nova/tests/unit/db/main/test_device_mutation_v2.py nova/tests/unit/compute/test_device_mutation_v2.py nova/tests/unit/virt/libvirt/test_device_mutation.py nova/tests/unit/objects/test_objects.py > .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a2i-style-final.log 2>&1
```

## Independent review I1/I2 — combined bounded correction

Review `task-5a2i-review.md` correctly reproduced two Important defects at
`d84cb72a54626d92affae1e593faaee9d20100b5`: eventlet-patched RLock cannot hand
ownership across original native threads, and the semantic USB comparison key
contains tuple-string ports which cannot be reparsed as XML attributes. Both
are corrected together; no storage adapter, readonly-disk expansion, public
activation, dependencies or native Cinder/libvirt/cloud action was added.
Correction commit: `e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`
(`Fix native worker scope synchronization and USB address roundtrip`).
`git commit -m "Fix native worker scope synchronization and USB address roundtrip"`
returned exit0;5 files,394 insertions/65 deletions. Precommit cached diff-check
returned0; postcommit working tree is clean. Source ownership released for
independent re-review of combined fix `d84cb72..e813a94`.

### I1: short native state sections and owner-thread RPC gate

The scope now uses `eventlet.patcher.original('_thread').allocate_lock()` ONLY
for short, non-yielding state sections. Repository calls, callbacks and potentially
lazy OVO reads execute outside that mutex. A separate eventlet semaphore serializes
RPCful operations cooperatively on the scope creator's original/native thread;
it is never entered from a different native thread. The controller explicitly
accepted this bounded owner-thread contract and recorded its storage dependency.

- Any original/native worker can safely use `snapshot`, `grant`, `uncertain`,
  `mark_incomplete`, and `worker()` entry/exit. Native worker registration,
  decrement and sticky poison remain synchronized with owner greenlets.
- `poll`, `run_helper`, `bind_device`, `save`, and `confirm` require the creator's
  native thread. Other greenlets on that thread are supported and serialized.
  Calls from a different native thread raise DeviceMutationConflict BEFORE
  the cooperative gate, repository, lazy BDM access or helper callback.
- Storage adapters must explicitly marshal RPCful operations back to that owner
  thread; this package adds no cross-thread RPC queue, background executor,
  ContextVar inference or durable resumption. Merely replacing the original
  lock with an OS RLock while retaining it across RPC was deliberately avoided.
- The retained helper begins once after current authority validation. No mutex
  or RPC gate is held during the helper callback. Worker registration/settlement
  and the existing no-confirm-until-all-workers-settle rules remain intact.
- A native worker can poison while a real conductor checkpoint reply yields.
  The owner retains the committed receipt after the reply but rechecks poison
  before returning to the helper. A queued second green save rejects without
  another RPC/write; uncertainty is never cleared by the returned receipt.

New tests use actual original `threading.Thread/Event`, not a green-thread proxy:
state-lock contention, snapshot/accounting/poison, pre-transport rejection of
all five owner-only methods, and native poison while a real ConductorWire
checkpoint response yields with a second green save queued. The last test checks
one real committed R→R+1 receipt, no concurrent second checkpoint request, all
workers settled, and confirmation refusal after sticky poison.

### I2: canonical serialized USB address attributes

A purpose-specific `_serialized_address` keeps the existing semantic validation
but writes dotted endpoint ports (`1`, `1.2`, `2.3`) instead of comparison tuple
strings (`(1,)`, `(1, 2)`). Snapshot, saved snapshot, controller-port XML handling
and repository delta validation all use that same serialization. Existing
`lun_topology._address`, `_semantic_address`, `_same_device` and topology
comparison rules are unchanged. No malformed historical record is silently
rewritten.

Tests cover root/nested USB tablets, ordinary USB-disk additions, equivalent
numeric bus spelling, exact snapshot→saved-snapshot roundtrip, live/config
comparison, endpoint drift, address collisions and real DB plus conductor
capture/seal/confirm/managed finish with preserved USB endpoints. Nested USB-disk
completion persists `port=2.3`, preserves tablet `port=1.2`, increments topology
once and remains readable by existing `_same_device`.

### Exact correction verification and limits

- `task-5a2i-i1-red.log` and `task-5a2i-i1-red2.log` retain the actual
  `greenlet.error: Cannot switch to a different thread` and old-lock test
  stranding. They are **unbounded historical RED attempts**, not completed
  unittest runs; no exit0/count is claimed for them. The first showed the
  contention failure then stranded during old-lock cleanup/next test. Adjusting
  the test's second-worker signal exposed the same old-lock stranding again.
- Identifiers: first RED session `16363`, PID `32891` (observed by pgrep);
  second RED session `83205`, PID unavailable. Ctrl-C written to the first
  pipe-mode session did not stop it. `kill -TERM 32891` returned exit1,
  `operation not permitted`; no alternate kill route was attempted. A later
  read-only pgrep failed (`sysmond service not found`), so termination/current
  process status is **not verified**. These were isolated local unit-test
  processes/daemon threads, with no storage/cloud/native side effects or source
  writes. Controller has the session/PID identifiers. Do not describe them as
  completed or cleaned up.
- Subsequent runs used the bounded supervisor shown below. I1 GREEN:
  **34/34 passed, exit0**,2.545s (`task-5a2i-i1-green.log`), no synchronous tpool
  shim. I2 RED: **4run,1failure/3errors, exit1**,0.373s
  (`task-5a2i-i2-red.log`), literal USB port mismatch and actual reparsing failures.
- Combined final focused GREEN: **106/106 passed,0 skipped, exit0**,4.012s
  (`task-5a2i-fix-green.log`), real DB/conductor and pure topology tests, including
  all existing tests in the four named modules. No 685-test rerun. The final
  formatting changes are AST-equivalent (original Event tuple construction
  retained); `task-5a2i-fix-format.log` records this, so no suite rerun for style.
- `task-5a2i-fix-style.log`: cached flake8 exit0, empty, all5 changed files.
  Six introduced formatting findings are retained in `fix-style-red.log` and
  corrected. No remaining new or unchanged baseline style findings in these
  files. `task-5a2i-fix-static.log`: five AST parses and diff-check exit0.
  Existing distutils/SQLAlchemy/oslo_concurrency deprecation warnings remain.
- This demonstrates local original-thread/greenlet scope synchronization under
  normal Nova eventlet bootstrap, not real native storage-driver scheduling,
  cleanup, Cinder/libvirt or hardware acceptance. Full storage UUID-lock and
  native-verification orchestration and ordinary readonly-disk semantics remain
  mandatory downstream checks, as before.

Exact historical I1 RED command (same arguments for red2, different output log;
no supervisor was used in those two failed development attempts):

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_worker_contends_with_owner_state_and_settles nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_yielding_checkpoint_serializes_green_saves_and_native_poison nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_worker_rpc_methods_reject_before_transport > .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a2i-i1-red.log 2>&1
```

Exact bounded final GREEN command; the supervisor owns the unittest child and
sets a60-second timeout. The observed child returned0 normally; no timeout or
termination behavior is claimed from this successful run.

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python - <<'PY'
from pathlib import Path
import subprocess
command = ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.db.main.test_device_mutation_v2', 'nova.tests.unit.compute.test_device_mutation_v2', 'nova.tests.unit.virt.libvirt.test_device_mutation', 'nova.tests.unit.virt.libvirt.test_lun_topology']
with Path('.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a2i-fix-green.log').open('w') as stream:
    result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=60)
print('runner exit', result.returncode)
raise SystemExit(result.returncode)
PY
```

I1 GREEN used that exact supervisor shape with timeout45, log
`task-5a2i-i1-green.log`, and only
`nova.tests.unit.compute.test_device_mutation_v2` after `validation/run-unit.py`.
I2 RED used timeout45, log `task-5a2i-i2-red.log`, with exactly these arguments:

```text
nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_usb_endpoint_roundtrip_and_nested_disk_delta
nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_usb_endpoint_drift_and_collision_reject
nova.tests.unit.db.main.test_device_mutation_v2.DeviceMutationV2Test.test_managed_finish_preserves_usb_endpoint
nova.tests.unit.db.main.test_device_mutation_v2.DeviceMutationV2Test.test_managed_usb_disk_nested_port_finish_roundtrip
```

Exact final style command, exit0:

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/compute/device_mutation.py nova/virt/libvirt/device_mutation.py nova/tests/unit/compute/test_device_mutation_v2.py nova/tests/unit/db/main/test_device_mutation_v2.py nova/tests/unit/virt/libvirt/test_device_mutation.py > .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a2i-fix-style.log 2>&1
```
