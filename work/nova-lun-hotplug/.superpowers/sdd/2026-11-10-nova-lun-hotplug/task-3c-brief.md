# Task 3c — compute coordinator and versioned compute contract

Read the Task3 parent brief, then this integration supplement. This final unit
must connect the reviewed repository, native-intent/Cinder API and libvirt
adapter into a real complete attach/detach workflow. API and lifecycle wiring
are the following tasks, but this unit must have stateful integrated tests.

## Required behavior

- `execute(context, operation_id, instance)` on compute takes the instance UUID
  lock, including a host-shared external process lock for this new executor,
  refreshes durable state and claims the operation exactly once with a
  process-start executor identity. Duplicate RPC delivery only observes the
  existing claimed/terminal operation; it never replays native calls. Check
  operation/instance/project/host ownership and real RUNNING domain before each
  relevant effect, including after long calls. Stale workers may not advance.
  The external lock supports later same-host positive executor exclusion;
  document the required shared lock-path/container mount. It does not replace
  durable CAS, and releasing it never proves a timed-out remote effect settled.
- Add the new default-disabled compute config and empty volume-type UUID
  allowlist, task-state constant, strict compute RPC 6.6 and service version 70.
  Provide the driver capability and read-only preflight contract required by
  the next API task. Unsupported version/driver rejects; no fallback RPC.
  Turning the enable flag off must still allow safe detach and management of
  durable operations/topology. New attach validates actual owning project,
  available volume, no attachments/encryption/multiattach, allowed type UUID.
  Check `attachment_get_all(volume_id=...)` as well as volume metadata: the
  supplied Cinder volume view includes only ATTACHED refs and omits reservations.
- Before each effect, persist a sealed immutable native intent and DISPATCHED.
  Use an explicit versioned flow/dependency order; canonical JSON key order is
  not execution order. Persist the internal contract version with immutable
  intent so later code cannot silently reinterpret a pending operation.
  Call the native mutation once, then make strict observations and confirm only
  proven results. Failure after dispatch becomes UNKNOWN/needs_reconciliation
  with safe reason_code and retained resources/guard. Do not replay after a
  process restart, timeout or exception. Reconcile/resume later consume the
  same primitives; separate observations from effects now.
- Establish attach preflight and pure topology plan before external effects.
  Generate immutable BDM identity and stable device name without calling the
  legacy reserve helper's error decorators. Create/link native BDM and Cinder
  attachment, persist IDs before following effects. On lost create response,
  record/read the uniquely matching resource when possible, never create a
  replacement blindly. A unique attachment does not itself prove absence of a
  delayed create, so uncertainty and ownership remain guarded.
- New controller: live add -> prove -> persistent add -> prove. Retained
  controller: validate and reuse, no duplicate call. Then Cinder update ->
  connect -> actual whole-device/protocol/WWID validation -> save connection
  data in BDM before QEMU -> disk live -> prove -> disk persistent -> prove ->
  Cinder complete -> prove complete cross-component invariant -> finish.
- Save the derived WWID in allocation metadata and require it on later use.
  A Cinder connection type alone cannot authorize an arbitrary block device.
  Connection info and native XML hashes/identities must match sealed intents;
  do not reconstruct a different effect from mutable state on continuation.
- Detach: identify saved LUN by alias/BDM/volume/address; disk live detach once
  and wait/read actual absence; persistent detach once and prove absence; only
  then disconnect; delete Cinder attachment; destroy BDM; release allocation
  AND departing preserved-device descriptor via `release_allocation`; finish.
  Keep all controllers. Every uncertain cleanup step retains guard/history.
- Never call legacy blanket cleanup, power methods or controller hot-unplug.
  No failed hotplug path may disconnect or delete resources while QEMU may use
  the disk. Exceptions before any effects may finish failed; make sure such a
  finish leaves no uncreated controller/allocation in durable topology.
- Success is based on live+persistent device identity, BDM, topology, actual
  connected device and Cinder attachment. `invariant_verified` is trusted
  internal evidence, never copied from API request or unverified mock results.
  Exception reasons/status must not contain credentials/native request bodies.

## Test and review acceptance

- Use the real repository/SQLite and a stateful external fake, not only mocks
  returning expected booleans. Exercise successful attach/reuse/detach and
  observable resources after interruption/lost response after every phase.
- Inject failure before dispatch, after journal dispatch but before send, after
  native effect before response, and after response before durable confirmation.
  Restart with a new coordinator and prove no repeat native effect, no power
  calls, retained transport/attachment/BDM while the disk may be in use.
- Cover mismatched UUID/project/host, duplicate delivery, disabled/allowlist and
  protocol validation, strict phase order, incomplete live detach, partial
  controller/disk config, Cinder completion uncertainty and full cleanup.
- Test RPC version gating and consumer object/service version hashes. Run new
  tests plus directly affected manager/RPC/Cinder/DB and libvirt selections.
  This is a local source/unit result, not real Linux/QEMU/SAN acceptance.
- Close the Task3a review's small coverage gap with an explicit HTTP401 peer
  and a refresh-capable auth plugin: each new once-only Cinder mutation must
  still issue one native request and must not refresh/replay it. Preserve
  legacy authentication semantics. No production change is required if the
  existing allow_reauth=False boundary passes the new regression.

## Known integration traps

- `get_topology` raises named LunHotplugNotFound. Do not hide DB/schema failures.
- Task1 normal writes require original ACTIVE/host/taskstate and once-claimed
  owner. Recovery ownership transfer is a later explicit repository API; don't
  weaken normal methods to preempt it.
- `ComputeManager.reserve_block_device_name` has reverts_task_state/fault
  decorators; the LUN coordinator must not let those clear its durable guard.
  Pure `_get_device_name_for_instance` may be reused if its behavior is safe.
- `nova.virt.block_device` and `LibvirtDriver.attach_volume` use legacy implicit
  cleanup; the new path uses only the reviewed Task3b primitives.
- Read task-3a-report.md and task-3b-report.md for final signatures and test
  evidence. Read integration-notes.md only for the relevant consumer traps.

Commit scoped files and write task-3c-report.md with exact APIs/phase intents,
red/green results and limits. No child agents. Ask the controller if an interface
ambiguity blocks correctness; do not silently leave a placeholder path.
