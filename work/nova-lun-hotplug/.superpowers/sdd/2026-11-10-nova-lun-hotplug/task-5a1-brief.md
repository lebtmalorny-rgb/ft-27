# Task5a1 — cell admission/receipts foundation

Preparation only; no source release. Read task-5a-brief.md and Task6 preparation.
Implement tests first only after reviewed4b handoff.5a1 alone does NOT complete
Task5a, does NOT protect actual ordinary APIs and does NOT permit activation.

## Bounded files and schema

New `nova/db/main/device_mutation.py`, `nova/objects/device_mutation.py`, pure
`nova/compute/device_mutation_contract.py`, compute-side
`nova/compute/device_mutation_repository.py`; scoped existing model/migration,
object registration/fingerprint, `nova/db/main/api.py` and LUN repository.
Reserve the service71/RPC6.7 choice, but advertise it only with the real5a2
receiver/wiring; a foundation-only compute must not claim that capability.
No compute SQL access. No generic callback
execution in conductor. Add DB/OVO/conductor tests under their matching dirs.

One expand migration adds:

- `instances.device_admission_generation`: BIGINT, NOT NULL, server default0.
  Internal DB column only; not an Instance OVO field, public field or request
  parameter. Existing create/deserialization continues to work. Generic
  instance updates must reject attempts to set it.
- `instance_device_mutations` with no cascade/FK to instance: `id` UUID PK,
  `instance_uuid` UUID, `project_id` string, `kind` string, `flow_version` int,
  `request` protected canonical JSON text, `request_hash` SHA256,
  `admitted_host` string nullable only for explicit offloaded DB-only flows,
  `admission_generation` BIGINT, `revision` BIGINT, `owner_generation` BIGINT,
  `owner_role` (api/compute/admin or null), `owner_id` string or null,
  `owner_host` string or null,
  `status` string, `handoff` protected JSON or null, `phases` protected JSON,
  `phase_results` protected JSON, `action_receipts` protected JSON,
  `reason_code` bounded safe string or null,
  `created_at`, `updated_at`, `closed_at` nullable. Index instance_uuid/closed_at;
  index status/admitted_host for retained events. Retain terminal receipts.

The request fixes kind/resource identities/client semantics and flow version;
later discovered BDM/attachment/port/CI identities go into immutable phase
results, not rewritten request. API creates one token UUID before its first
begin call; same UUID plus exact canonical request replays internally. A new
ordinary HTTP invocation still has normal ordinary semantics, not a new public
idempotency promise. Reject same token with changed project/instance/request.

`action_receipts` is a bounded append-only map for administrator action UUIDs:
canonical action/expected revision hash and saved result/revision. Replay lookup
precedes stale-revision rejection only after exact token/project/instance and
admin authorization. It is not an unbounded event store. Terminal completion is
retained as a named immutable result; generation/revision numbers alone are
never final-result receipts.

Statuses: `waiting` (trusted event, not admitted), `open`,
`needs_reconciliation`, `revoked` (held for explicit cleanup), `succeeded`,
`cancelled`, `failed`. Only the last three have closed_at. An open uncertain
record always blocks first LUN admission. Waiting event records also block
fresh LUN admission, but grant no native authority. Terminal failed means
known failure with all effects/resources accounted for, not timeout.

No expiry, lease timestamp, blanket force/ignore flag, caller-defined flow,
raw callable or user-supplied native proof. JSON remains protected internal
data; status consumers project explicit safe fields only.

## Portable admission serialization

Use one internal helper in a caller-owned cell writer transaction:

```text
read current (uuid, deleted, project_id, host, task_state,
              device_admission_generation=g) using authoritative DB session
UPDATE instances SET device_admission_generation=g+1
 WHERE uuid=:uuid AND deleted=0 AND device_admission_generation=g
       AND project_id=:project AND [operation-specific host/state predicates]
require matched row count == 1
then read/check current topology and mutation records in that transaction
```

This is an actual write, not a no-op. A losing CAS rolls back and returns a
conflict or retries the whole side-effect-free transaction from a fresh session.
SQLite BUSY/BUSY_SNAPSHOT is never success. Use existing bounded DB retry rules;
do not retry outside the transaction around native I/O. Re-read checked state
after a fresh transaction when retrying; no stale ORM object acceptance.

Lock order: instance CAS/write, topology (if any), mutation rows in UUID order,
then existing LUN operation if needed. All writers taking overlapping records
must follow this order; add the same instance barrier to LUN admission before
checking sparse records and acquiring task/topology. Existing LUN replay still
precedes fresh admission checks; existing guarded finish is not reimplemented.

The instance counter serializes DB decisions. It is NOT an owner revocation:
admitting a second unmanaged ordinary operation advances this counter but must
not invalidate the first. Effect authorization checks that token's separate
owner_generation/revision, admitted host and applicable instance state. Closed
token identity is never reused. Managed ordinary and lifecycle begin require
no other open token and no active LUN operation. Unmanaged ordinary begin may
coexist with other ordinary tokens, preserving existing resource conflicts;
first LUN requires no open/waiting ordinary record.

Existing lifecycle task CAS and arbitrary-task-state updates need this same
barrier.5a1 provides the purpose-specific DB helper/backstop; actual entrypoint
wiring is5a2/5b. `_instance_update` must reject conflicting task/vm/host/node/
hardware changes during active LUN/managed ownership even without expected
task state. Direct instance_destroy rejects them too. Permit unrelated observed
power_state/cache/progress/time updates. Validate exact owner/revision for
authorized transitions and consume it. Do not expose an admin bypass boolean.
Do not globally block ordinary unmanaged lifecycle merely because a sparse
ordinary token exists; stale operation then cannot send under a changed host/
task and remains explicitly unresolved until safely disposed.

## Exact remotable methods and authority

`InstanceDeviceMutation` OVO1.0 implements the fields above with lossless nested
JSON like the reviewed journal OVO. Class methods return OVOs/typed results,
not arbitrary model objects. Compute facade returns detached dicts and invokes
normal ConductorAPI object indirection. No SQL fallback. Signatures below are
the proposed fixed API; use keyword parameters after context/id.

```text
begin(context, token_id, instance_uuid, project_id, kind, request,
      admitted_host, initial_owner) -> (record, replay)
get(context, token_id, instance_uuid, project_id) -> record
list_open(context, instance_uuid, project_id) -> [record]
handoff(expected_revision, owner, next_role, next_host, next_step)
claim(expected_revision, handoff_generation, step, receiver) -> record
seal(expected_revision, owner, phase, intent) -> record
dispatch(expected_revision, owner, phase, intent_hash) -> (record, grant)
confirm(expected_revision, owner, grant, result) -> record
mark_unknown(expected_revision, owner, grant, reason_code) -> record
apply_local(expected_revision, owner, phase, intent) -> record
revoke_no_inflight(expected_revision, expected_owner, action_key) -> record
finish(expected_revision, owner, outcome, completion) -> record
```

`owner` is exact `{role,id,generation,host}` from current record; host is API
service identity for api ownership, admitted compute identity for compute.
Store both roles correctly; a compute lock never retires an API worker.
initial_owner has generation0 chosen by repository and an invocation/process
identity, not authenticated user identity. Never trust object-local request or
phases; repository reloads authoritative row and validates every operation.

- **begin:** scoped replay first; barrier; named kind's allowed instance states;
  no active LUN; exclusive managed check or unmanaged concurrent rule; insert
  token and, for managed lifecycle, expected task transition in one transaction.
  No sparse token may turn off Task4a LUN policy/replay/feature/capacity checks.
- **handoff:** only current owner, exact revision, every dispatched phase
  CONFIRMED and no UNKNOWN. Increase owner_generation/revision, clear active
  owner, persist `{generation,to_role,to_host,next_step}`. Old sender loses
  grant authority. It remains a held token until the matching receiver claims.
  Only fixed next role/step transitions in the kind contract are allowed.
- **claim:** current exact handoff generation/step/host, no owner, current
  instance ownership/state; CAS winner assigns one receiver id. Duplicate
  delivery reads existing claim/result and gains NO send authority. Reply lost
  after successful claim must not be interpreted as permission by another
  worker. API timeout never cancels claimed compute work.
- **seal:** immutable phase args/hash binding exact kind/flow/token, resources,
  applicable topology revision and predecessor results. Fixed role/phase/deps
  allowlist from pure contract module; no caller-supplied arbitrary plan.
- **dispatch:** CAS NOT_SENT to DISPATCHED with new record revision, owner
  generation, phase/seal hash, grant UUID. Return grant once. Only a caller
  actually receiving that winning grant may call native I/O once. Reading a
  DISPATCHED row or replaying a lost dispatch response never grants a send.
- **confirm:** exact current DISPATCHED grant/owner/revision; required native
  completion and strict outcome established by coordinator. Atomically write
  CONFIRMED and immutable phase_results envelope with phase, seal hash, grant,
  dispatch revision/owner generation, output hash and needed protected output.
  Later stages hydrate these results, not mutable rereads presented as original
  output. Confirmation error/lost response never causes native replay.
- **mark_unknown:** preserve seal/grant/results, mark unresolved outcome and
  keep exclusion. No reset to NOT_SENT or implicit cleanup. An API waiting for
  compute must not change a compute-owned phase just because its RPC timed out.
- **apply_local:** a fixed purpose-specific DB writer validates current token,
  sealed exact arguments and dependencies; local mutation + phase result +
  CONFIRMED + revision commit atomically. No generic SQL/callback/ORM values
  executor.5a1 implements only the minimal BDM/instance/receipt foundation
  needed for its real tests. Exact boot-order/share/PCI/cache/descriptor writers
  and validators are added with their corresponding5a2 consumers, not as unused
  speculative handlers. All remain required acceptance obligations. Lost reply is settled by
  its named durable result, not merely "revision advanced". An old queued
  writer fails generation/revision after revocation.
- **revoke_no_inflight:** same barrier/row transaction checks no DISPATCHED or
  UNKNOWN (and no unaccounted retry); increments owner generation/revision,
  records action identity, removes owner/handoff authority. If no effects or
  retained resources, close as cancelled. Otherwise keep status revoked and
  closed_at NULL; explicit cleanup has not occurred. New permitted admin owner
  may claim a fixed cleanup handoff for only NOT_SENT work. Exact action-key
  retry is a saved result, changed action/revision conflicts. No remote evidence
  JSON can bypass the no-inflight check.
- **finish:** validate exact outcome contract and all required named receipts;
  no unresolved grant, no abandoned resources. For managed device changes,
  atomically compare/commit exact verified descriptor delta with preserved
  unaffected descriptors and expected topology revision, close token and clear
  only its own task state when it owns one. Unmanaged completion need not create
  topology. Finish cannot clear an unrelated active LUN/token or rewrite
  historical phases. Already-terminal exact replay is read-only.

`grant` and `phase_results` are protected, never bearer capabilities reusable
outside exact token/owner/revision/phase. Service-side policy/identity checks
remain required. Unknown native settlement is outside5a1; it supplies honest
retention, not a permissive generic evidence provider.

A native phase may be one existing ordinary helper, provided5a2 establishes
that its complete success accounts for every internal attempt and disables
unsafe exception cleanup. Its grant stays DISPATCHED through every internal
physical call and guarded local save; no revoke/handoff/finish may occur in
that interval. An incomplete helper is one unresolved phase, not an inferred
CONFIRMED prefix of its private implementation. Do not require a separately
recoverable journal phase for every encryption/backend call. Local OVO writes
inside that retained grant must validate its current token/owner/grant and exact
resource binding; none accepts a reusable bypass flag. Their duplicate-delivery
behavior must be idempotent or carry a purpose-specific local receipt.

Add narrow `enqueue_event` / `admit_waiting_event` class methods in5a2 if required
by the event map there. They may reuse the row and barrier but never invoke
native calls or grant effects while another operation owns the instance.

## Tests required before foundation handoff

Use real repository state and separate committed DB sessions/connections,
never a mock returning a conflict. Use deterministic barriers/events, no sleep
as ordering proof. A file-backed sqlite fixture is acceptable for sqlite
semantics; same connection/in-memory transaction nesting is not concurrency.
Exercise both scheduled admission orders and truly overlapping transactions;
where supported execute database-specific tests through existing infrastructure
without installing dependencies or claiming unrun MySQL/PostgreSQL evidence.

1. Ordinary begin wins versus first LUN admit; LUN wins versus ordinary begin;
   losing transaction leaves no token/task/topology leak. Two unmanaged tokens
   coexist; completing either cannot invalidate the other. Managed begin is
   exclusive. Replay changes no counter and cannot bypass scoped authorization.
2. Both sessions read the same instance generation; only one CAS commits, loser
   refreshes/gets conflict. Include stale snapshot/BUSY handling, rollback after
   instance increment/token insertion, absent topology and migration default.
3. Dispatch-before-revoke refuses revocation even before physical send;
   revoke-before-dispatch rejects old generation. Native-return-before-confirm
   still blocks revocation; confirmed-prefix/no-send suffix allows it. Cover
   API owner, queued compute handoff, receiver claim and duplicate late delivery.
4. Every stale host/generation/revision/phase/seal/hash/resource substitution
   rejects. Lost dispatch reply yields zero caller sends; late successful
   compute completion after API timeout retains one final receipt, not cancel.
5. Local BDM mutation and named receipt rollback together (boot-order/descriptor
   variants follow with their5a2 consumers);
   duplicate and queued old local writer cannot apply twice or after revocation.
   Lost local reply plus final read proves exact result without second write.
6. Protected outputs survive failure/restart, altered result conflicts, required
   result missing prevents later phase, UNKNOWN cannot become NOT_SENT. Add
   exact nested serialization via ConductorAPI/ConductorManager with compute
   DISABLE_DB_ACCESS=True and all native calls asserted outside transactions.
7. Direct arbitrary-task update, reset and instance_destroy cannot clear active
   LUN/managed owner; observation-only saves remain. Preserve baseline
   non-LUN behavior and no new Instance OVO field/backport leak.

Use existing `.venv` and `validation/run-unit.py`, retained RED/GREEN logs,
object fingerprints, migration/service-version tests and focused review.
Never label5a1 "admission integration complete": actual API/native routes,
single attempts, administrator disposition and PVS callers are required5a2.
