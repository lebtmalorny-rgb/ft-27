# Task3d — compute/conductor repository boundary

Current status: implemented and locally verified on reviewed base
`f40aa498a9a772801fd76b8524e7c3ab67a8c9a4`; independent review pending.
Final evidence and handoff follow the historical preparation record.
Task3 as a whole still requires review; API/lifecycle/recovery/native acceptance
are separate later gates.

Historical preparation status: PREPARATION ONLY. The controller has not released source ownership;
Task3c3 overlap fixes and review are ongoing. No source/tests were edited and
no suites were run. The design below must be checked against the fresh reviewed
Task3c3 base before implementation. This is not completion or runtime evidence.

## Inspected contracts

Read the Task3d brief first, Task3c1/3c2/3c3 report interface/guard/identity
sections, the current DB and OVO repository, compute executor/preflight, generic
conductor object-action handlers/client, and the object indirection fixture.
The findings confirm the brief: compute currently uses direct journal/topology
DB calls, whereas BDM and Instance reads already use OVOs. Existing OVO journal
actions reload their authoritative rows. The guarded local writers currently
return None and do not consume the operation revision.

## Proposed implementation within the brief

1. Add a narrow compute-side repository facade with existing repository-style
   signatures for get_operation/get_topology and claim/update/seal_native_intent/
   dispatch/confirm/unknown/finish/write_bdm/write_detach. Reads call existing
   OVO classmethods; writes construct an ID-only VolumeHotplugOperation and
   invoke its remotable action. Return detached dict snapshots to retain the
   reviewed executor state machine. No direct DB fallback or SQL configuration
   belongs in this facade. Keep TERMINAL a pure constant independent of DB.
2. Add OVO write_bdm(expected_revision, phase, owner) and
   write_detach(expected_revision, phase, owner). Both delegate to the existing
   guarded DB writer, which reloads the sealed payload and preserves all
   instance/owner/identity checks. Neither accepts CI/XML or object-local intent
   as the writer's authority.
3. End each successful guarded local writer with _cas(context, row, {}) in
   its existing transaction and return the updated operation. Thus BDM changes,
   atomic CI/WWID changes, allocation/descriptor release, and operation revision
   commit or roll back together. Duplicate same-revision RPC conflicts before
   repeating the local mutation. No separate receipt column is needed because
   each DISPATCHED local phase already has a unique expected revision.
4. Local-send callbacks consume that returned operation. The existing finally
   clears _dispatch before the normal post-send guard/independent observation;
   physical sends retain their exact committed revision and once-only claim.
   No automatic RPC retry or refresh may reinterpret a missing reply as a
   permission to send. A lost local-write reply follows the existing guarded
   uncertainty path even if the DB effect committed. A lost finish reply can
   be observed as already terminal without replay or re-acquiring the guard.
5. Proposed object contract: VolumeHotplugOperation 1.1, explicitly rejecting
   backport below 1.1; InstanceLunTopology remains 1.0. Update object fingerprint
   and contract tests. Generic conductor object-action RPC signatures do not
   change. Service70/compute6.6 are unreleased branch contracts and can retain
   their numbers with their required object contract documented/tested. Old
   conductors lacking the object/version/method must reject without fallback.

## Boundary validation to implement after source release

Use actual ConductorAPI and ConductorManager object_action and
object_class_action_versions, with a transport fixture serializing complete
arguments/results through NovaObjectSerializer and JSON, including compound
admit responses. Reconstruct a distinct conductor RequestContext. Keep
DISABLE_DB_ACCESS=True and normal indirection on compute; temporarily enable DB
and disable indirection only within server dispatch, restoring both before
returning to compute NativeAdapter/stateful Cinder/domain/transport peers.
Assertions must reject direct compute DB work and native calls while a server
dispatch/DB transaction is active.

Meaningful RED: actual read-only preflight and full attach/detach fail on the
current direct DB boundary. Subsequent checks cover protected nested JSON and
identity round trips, mutated object-local intent, stale revision/unsupported
contract, duplicate guarded local RPCs, and lost committed claim/dispatch/
local-write/confirm/finish responses. Inspect real resource/effect counts and
active operation/task guards after restart/duplicate delivery. In particular,
lost claim or dispatch replies must not grant an external send; lost confirm
must not proceed to another phase; lost finish must not duplicate effects.

After changes, run the new boundary selection and one combined existing
executor/DB/OVO/manager/RPC selection with the existing .venv and
validation/run-unit.py. Record exact RED/GREEN commands, counts, exits and log
paths here; retain previous unit evidence and disclosed macOS/native limits.
No dependencies, deployments, remote actions or child agents are authorized.

## Remaining gates

Await fresh reviewed Task3c3 base and explicit source ownership release.
Then implementation, RED/GREEN, self-review, scoped commit and independent
review are still required. Public API, lifecycle guarding, explicit recovery
settlement/ownership transfer and real native/hardware qualification remain
later gates. No production-complete Task3 claim is made.

## Implementation after source release

The controller released sole source ownership on reviewed clean base
`f40aa498a9a772801fd76b8524e7c3ab67a8c9a4`. The appended Task3c3 backing-observer
and late BDM-binding guard fix was reread and preserved. No native source or
phase/guard/identity logic was changed. The two local-send callbacks now consume
their acknowledged writer snapshots; the import points at the new facade.

### Exact facade and OVO APIs

`nova.compute.lun_hotplug_repository` is the compute-only facade. Every function
below returns a detached dictionary snapshot of its OVO result. There is no
retry, direct DB import/fallback, transaction manager, connection string or
credential in it. Its TERMINAL constant is pure.

```python
get_operation(context, operation_id)
get_topology(context, instance_uuid)
claim(context, operation_id, expected_revision, host, executor_id)
update(context, operation_id, expected_revision, changes,
       topology=None, owner=None)
seal_native_intent(context, operation_id, expected_revision, phase,
                   payload, owner)
dispatch(context, operation_id, expected_revision, phase, owner)
confirm(context, operation_id, expected_revision, phase, owner,
        observations=None)
unknown(context, operation_id, expected_revision, phase, owner,
        observations=None)
finish(context, operation_id, expected_revision, status,
       owner=None, reason_code=None)
write_bdm(context, operation_id, expected_revision, phase, owner)
write_detach(context, operation_id, expected_revision, phase, owner)
```

Reads invoke `VolumeHotplugOperation.get_by_id` and
`InstanceLunTopology.get_by_instance_uuid`. Each mutation creates only
`VolumeHotplugOperation(context, id=operation_id)` and invokes the matching
existing/new remotable method. Newly added instance methods are exactly
`write_bdm(expected_revision, phase, owner)` and
`write_detach(expected_revision, phase, owner)`; they hydrate themselves from
the DB-returned operation, consistent with other actions. They accept no fresh
CI/XML/BDM values or changed object-local intent as authority. Every guarded
local writer reloads and hash-verifies its immutable DB seal.

`write_bdm` and `write_detach` in `nova.db.main.lun_hotplug` retain their
signatures but now return the operation dictionary from `_cas(context,row,{})`.
This final CAS occurs within the same writer transaction as BDM create/link/
CI write, atomic derived-CI/first-WWID persistence, exact-binding BDM deletion,
or allocation/descriptor release. A failure after staging both changes rolls
back both changes. Duplicate same-revision delivery conflicts under `_locked`
before another mutation. Every current successful local phase consumes exactly
one operation revision and remains DISPATCHED until independent observation
and confirmation. No extra receipt schema/migration was needed.

`ComputeManager.preflight_lun_hotplug` uses this facade as well. Instance and
BDM reads retain existing remotable OVO paths. The reviewed physical send claim
`_dispatch=(phase, committed_revision)` is unchanged: it is checked after
blocking native reads and clears in the existing finally before post-send
observations. Local writes return their actual operation revision; there is no
extra send permission, phase, resume, takeover or reset.

### Object/service/RPC contract

`VolumeHotplugOperation.VERSION` and `MIN_VERSION` are now `1.1`; its fingerprint
is `1.1-a88f9fecbc1391c0c33086bc97161c3d`. Backport to 1.0 is explicitly refused,
as is invoking either local writer on a deserialized 1.0 object, before DB work.
`InstanceLunTopology` remains 1.0 with its existing fingerprint. Existing nested
JSON fields are unchanged; protected CI/XML/identity remain internal cell data.

The new version expresses guarded local-write revision receipt semantics.
Service70/compute RPC6.6 remain this branch's unreleased LUN contract; the service
history now documents the required conductor journal/topology object versions.
Generic conductor object-action signatures and RPC versions are unchanged.
No fallback to DB or older conductor was introduced. The normal registry rejects
a conductor that only provides operation1.0 when compute requests1.1, before
claim/native effects; tests replace only the server registry to exercise this.
The generic object compatibility-success test now explicitly checks the LUN
1.0 refusal and still runs other objects through its unchanged compatibility
checker. Manager/default/service and object hash tests were updated.

### Lost/duplicate RPC semantics

- Lost claim reply after commit propagates timeout; the durable claim and task
  guard remain, no local/native send starts, and a new process only observes.
- Lost dispatch reply never grants a physical send. The original executor can
  record UNKNOWN/needs_reconciliation when its ownership is still valid; it
  cannot reset, replay, clean up or steal ownership.
- Lost local-write reply leaves the committed BDM/CI+WWID/deletion/release and
  consumed revision durable. The phase becomes uncertain; neither a repeated
  object action nor restarted compute repeats that write or advances cleanup.
- Lost confirmation reply can leave the phase durably CONFIRMED, but the
  executor stops and marks needs_reconciliation rather than send the next
  phase. Protected resources and operation/task guard remain.
- Lost terminal finish reply after commit is observed as the already-succeeded
  operation with its guard already released; duplicate finish conflicts and
  restart does not replay the attach/detach.
- Identical duplicate claim, dispatch, local-write, confirm and finish requests
  are reconstructed from the same serialized request and rejected by the
  committed revision/terminal guard. No SQL lock is held across any RPC.

These statements are local test evidence for committed handler/lost-reply and
duplicate delivery. They are not live broker, distributed SQL/HA, fencing or
native request settlement proof. Explicit recovery remains Task6.

## Actual compute/conductor boundary evidence

`nova.tests.unit.compute.test_lun_hotplug_conductor.ConductorWire` replaces only
transport. Production `ConductorAPI` invokes real object-action methods;
requests and responses traverse `NovaObjectSerializer` plus JSON, including
the `(operation,replay)` admission return. Each delivery rebuilds a distinct
RequestContext and objects before invoking actual
`ConductorManager.object_action` / `object_class_action_versions` against the
real migrated SQLite cell. ExpectedException is unwrapped as RPC would deliver
its underlying exception; timeout is injected only after server completion.

Compute keeps `DISABLE_DB_ACCESS=True` and normal ConductorAPI indirection.
Only the server-dispatch scope temporarily enables DB and disables indirection;
both settings are restored before response decoding, timeout injection, native
domain reads or mutations. A direct compute repository call is asserted to
raise DBNotAllowed. Every native effect and RUNNING read asserts that compute
DB remains disabled, indirection is active, no server dispatch is active, and
the contexts have no active enginefacade transaction. Every server delivery also
asserts transaction exit. Positive preflight and full attach/detach therefore
cannot hide direct DB access behind a permissive repository double.

The actual NativeAdapter is used with the shared stateful translated Cinder,
domain XML and transport peers from the reviewed executor fixture. Only fixture
setup/helpers were extracted as a mixin; original tests remain unchanged.
There are 66 boundary tests: 46 lost-reply cases (claim/finish plus dispatch and
confirm at every attach/detach phase, and all six local writers), six identical
local-write redeliveries, six effect+revision rollback cases, and eight positive/
contract/serialization cases. Tests check exact ordered external event counts,
actual live/config XML, BDMs, connection state, translated attachment and volume
state, topology, operation/task guards, and immutable state after restart. The
rollback matrix fails after both local effect and receipt have been staged.
The changed-object-local-intent test alters request/native_intents in serialized
ID-only action requests; authoritative DB CI/identity and attach/detach succeed
unchanged. Nested protected JSON retains integer/bool/null/list/dict/float types.

Source evidence: nova/cmd/compute.py still sets DISABLE_DB_ACCESS=True and
NovaObject.indirection_api=ConductorAPI; it was not modified. Hotplug compute
module/facade import no nova.db module. Manager changes only its hotplug
repository import. DB writers and OVOs are the server-side DB boundary.

## RED/GREEN commands and logs

All commands ran in `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`, with
the existing .venv/validation runner and no dependency/harness changes. Full
logs and separate process `.exit` files are under sibling `task-3d-validation/`.
For each test row below, the exact command is this common prefix followed by
the named selectors:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py
```

| Log | Exact selector(s) and observed result |
| --- | --- |
| `boundary-red.log` | `nova.tests.unit.compute.test_lun_hotplug_conductor`: 3 tests, 2 expected errors, exit1. Actual preflight and execute reached direct repository calls and raised DBNotAllowed; negative direct-DB control passed. Meaningful production-boundary RED before source changes. |
| `local-revision-red.log` | `nova.tests.unit.db.main.test_lun_hotplug.LunHotplugTest.test_local_bdm_rpc_duplicate_consumes_revision`: 1 test, 1 expected failure, exit1. Repeated real same-revision bdm_link returned None instead of conflict. |
| `boundary-green1.log` | Both selections immediately above: 4 tests, OK, exit0, 1.434s. First real serialized preflight and full attach/detach GREEN plus revision regression. |
| `rpc-matrix-green1.log` | `nova.tests.unit.compute.test_lun_hotplug_conductor`: 60 tests, 1 fixture failure, exit1, 28.401s. The old-server probe patched Nova's registry subclass although OVO lookup uses the shared oslo registry; corrected to patch the actual registry only in server dispatch. Other59 passed; no product behavior was weakened. |
| `object-contract-red.log` | `nova.tests.unit.compute.test_lun_hotplug_conductor.LunConductorBoundaryTest.test_old_conductor_rejects_new_class_contract_before_claim nova.tests.unit.objects.test_objects.TestObjectVersions`: 5 tests, 1 expected stale fingerprint failure, exit1, 0.645s. Corrected old-server probe passed; new fingerprint was taken from the real checker. |
| `boundary-final.log` | `nova.tests.unit.compute.test_lun_hotplug_conductor nova.tests.unit.objects.test_objects.TestObjectVersions`: 70 tests, OK, exit0, 31.104s. Includes all six rollback probes. |
| `combined-final.log` | Full command below: **581 tests, OK, exit0, 91.314s**. Includes strengthened exact per-phase physical/resource assertions in all lost-reply cases and all earlier executor regressions. |
| `style-first.log`, `style-final.log`, `style-final2.log` | Formatting diagnostics only: four E501 lines, then one remaining 80-column comment twice, exit1. Corrected by shortening comments/wrapping test statements. No product RED claim. |
| `style-green.log` | All12 scoped source/test files using style command below: empty log, exit0. |
| `diff-check.exit` | `git diff --check`: empty output, exit0. |

The 581-test combined command was run once after all behavioral changes:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_hotplug_conductor nova.tests.unit.compute.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_contract nova.tests.unit.compute.test_rpcapi nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.objects.test_lun_hotplug nova.tests.unit.objects.test_service nova.tests.unit.objects.test_objects nova.tests.unit.conductor.test_conductor.ConductorTestCase nova.tests.unit.conductor.test_conductor.ConductorRPCAPITestCase nova.tests.unit.cmd.test_compute
```

The normal `test_compute_main_blocks_db` passed. Existing 3c3 native/privsep
383-test and final native51-test evidence remains retained in that report; those
unchanged native suites were not repeated here. No full Nova/tox suite was run.

Style command:

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/compute/lun_hotplug.py nova/compute/lun_hotplug_repository.py nova/compute/manager.py nova/db/main/lun_hotplug.py nova/objects/lun_hotplug.py nova/objects/service.py nova/tests/unit/compute/test_lun_hotplug.py nova/tests/unit/compute/test_lun_hotplug_conductor.py nova/tests/unit/compute/test_lun_hotplug_contract.py nova/tests/unit/db/main/test_lun_hotplug.py nova/tests/unit/objects/test_lun_hotplug.py nova/tests/unit/objects/test_objects.py
```

The runner still discloses macOS capability shims, unavailable optional vendor
storage_client and synchronous tpool; logs retain existing pbr/distutils,
SQLAlchemy, policy and Eventlet/lockutils warnings. Passing is not warning-free.

## Self-review and remaining gates

Reviewed every production diff, exact facade signatures, ID-only request
serialization and OVO hydration, object/service version refusal, atomic local
effect+revision rollback, lost grant/response and duplicate semantics, preserved
native mutation callbacks, first WWID/CI/binding equality, and terminal guard
behavior. No direct DB access/optional fallback was enabled on compute. No
physical-send revision or effect count was relaxed. Comments clarified protected
cell object transport versus public response data. No new unresolved source
blocker was found; independent review is not presumed.

The feature remains disabled by default. Public API/policy/status exposure is
Task4, lifecycle and ordinary mutation guarding is Task5, and explicit positive
exclusion/settlement/ownership transfer recovery is Task6. No real RabbitMQ,
Linux privsep/sysfs/DM, SAN, QEMU/libvirt/os-brick/Cinder, guest, cloud,
MariaDB/Galera, HA/fencing or host-shared lock-mount qualification was performed.
No remote effects, deployment, dependencies or child agents were used.

## Commit and handoff

Commit **`830d2c7` — Route LUN hotplug repository actions through conductor
objects**. Twelve scoped source/test files, 684 insertions/27 deletions.
`git diff --cached --check` before commit was empty/exit0; `git status --short`
after commit is empty. Final combined/style exit files both contain 0. The
report/logs stay in the existing ignored SDD evidence area.

Status **DONE_WITH_CONCERNS**, ready for independent review. Concerns are the
explicit later API/lifecycle/recovery and live native/transport/HA qualification
gates, not an intentionally incomplete compute DB bridge. No source ownership
transfer to Task4 is implied before the controller accepts this review unit.
