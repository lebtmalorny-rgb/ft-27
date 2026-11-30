# Task3d — production compute/conductor repository boundary

Mandatory completion of Task3 after reviewed3c3, before public API. This fixes
an actual production integration gap rather than adding a feature: local
stateful tests so far run direct DB access, but real nova-compute disables it.

## Source evidence

- nova/cmd/compute.py:57-60 sets db.main.api.DISABLE_DB_ACCESS=True and
  NovaObject.indirection_api=conductor_rpcapi.ConductorAPI().
- db.main.api pick_context_manager_reader/writer invoke _check_db_access and
  raise DBNotAllowed in compute.
- Current ComputeManager.preflight_lun_hotplug and compute.lun_hotplug.Executor
  call nova.db.main.lun_hotplug functions directly. They therefore cannot run
  in an ordinary compute process. Task1 already supplied remotable journal/
  topology objects for most transitions; they are not being used here.
- New guarded local writers are write_bdm and write_detach, each taking only
  context, operation_id, expected_revision, phase, owner and loading immutable
  payload from the DB. Their native-local transaction contracts must survive.

## Required implementation

- Route ALL hotplug compute/manager journal/topology reads and mutations through
  versioned objects/conductor. Keep source-side DB access disabled. Use a clear
  narrow facade or existing OVO methods as appropriate, without reimplementing
  the reviewed phase/state machine. BDM/Instance reads also use their existing
  remotable object paths. Pure constants/hash/schema helpers must not trigger
  direct DB work. No SQL connection strings/credentials sent to compute.
- Add narrowly scoped remotable methods for the guarded BDM/detach writers,
  preserving atomic CI+WWID, exact binding and allocation release semantics.
  The conductor reloads the immutable DB intent, rather than accepting mutated
  object-local copies or fresh CI/XML arguments as authority.
- Preserve exact owner/host/project/task/VM-state/revision checks and committed
  DISPATCHED before native effects. No DB transaction spans any compute native
  call. Conductor/RPC loss must never authorize replay, automatic takeover,
  reset to NOT_SENT or cleanup. 
- Account for duplicate or lost generic object-action RPCs. Standard repository
  transitions CAS-increment operation revision, but current guarded local
  write_bdm/write_detach methods do not yet consume the expected operation
  revision. A duplicate same-revision BDM update or allocation release must
  not silently execute again. Use an atomic revision/receipt condition with
  the local write (or an equivalently proven native idempotency result), then
  adapt the facade/phase observer to its actual result. Keep physical sends
  and their once-only claim unchanged. Do not hold SQL locks across RPC.
- Update new-object/service/RPC contract tests and hashes where required. These
  objects/service versions are unreleased in this branch; explain any version
  choice, reject unsupported remote contracts, never silently strip state.
  Do not introduce an optional direct-DB fallback for old conductor services.

## Tests and evidence

Use meaningful RED on the actual compute boundary: DISABLE_DB_ACCESS=True on
compute, normal OVO indirection/serialization into a conductor-side context,
real SQLite repository there, actual NativeAdapter with stateful peers on
compute. Restore the disabled flag before returning to compute effects. A
direct repository call from compute must fail the test, not be hidden behind
a permissive stub. Read-only preflight and full attach -> detach must pass.

Exercise journal and protected JSON/identity serialization, stale revision,
unsupported object contract, changed object-local intent, duplicate guarded
local-write RPC, and lost conductor response after dispatch/local write/confirm/
finish. After restart or duplicate delivery, assert actual external effect
counts/resources/guards, not just call forwarding. No native effect may occur
inside the conductor's DB transaction or after an uncertain ownership grant.

Run the added boundary tests and existing combined executor/DB/OVO/manager/RPC
selections once after changes; retain earlier evidence rather than repeating
unrelated suites. Existing local .venv/validation/run-unit.py and disclosed
platform limits apply; no dependencies or native deployment.

Read Task3c1/3c2/3c3 final reports for exact signatures and original request/
phase/guard/identity contracts. No child agents. Commit scoped files; full
task-3d-report.md beside this brief must include exact facade/OVO APIs, lost-RPC
semantics, RED/GREEN commands/results/logs, source/remote-boundary evidence,
self-review and remaining API/lifecycle/recovery/native qualification gates.
Task3 is not complete before this reviewed unit passes.

Existing test support: nova/tests/unit/objects/test_objects.py
FakeIndirectionHack/IndirectionFixture serialize OVOs and call server methods
with indirection temporarily disabled; RemoteLunHotplugObjectTest already uses
it. That fixture does NOT model DISABLE_DB_ACCESS on compute or fully serialize
compound classmethod return values, so extend/use the actual conductor object
action/serializer boundary as needed rather than assuming it proves the new
compute path. nova/tests/unit/cmd/test_compute.py already verifies production
main blocks direct DB access. Preserve that behavior.
