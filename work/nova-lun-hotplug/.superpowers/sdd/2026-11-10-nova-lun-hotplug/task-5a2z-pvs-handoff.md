# PVS predecessor handoff for final5a2z

Accepted source snapshot4a4736572f8a77619e748218c58cd3a89d29f2aa. Complete
PVS review plus targeted correction re-review are Approved; root has resolved
the cross-task handoffs below. Source release is in `task-5a2z-brief.md`.

## Versions and entry points

InstanceDeviceMutation VERSION/MIN_VERSION1.6, fingerprint
`1.6-1c90d01d4dfd2da937eef1c84a258296`. Independent storage support1/2/3,
network1 and PVS1; public service70/RPC6.6 remain unchanged. Recheck planned
71/6.7 before introducing the final wire. No public activation occurred.

Private selector `_pvs_mutation_transport` is still unset in production.
Its concrete facade currently needs:

- `require_pvs_contract(context, host, 1)` for admission qualification;
- `execute_pvs_mutation(context, instance, token_id, generation, kind)` for
  fixed `share_allow`/`share_deny`, consumed by `pvs_mutation.receive`;
- `wake_pvs_events(context, host, token_id)` as a wake hint after durable enqueue.

Boot replacement/reset is `pvs_mutation.replace_boot`: local typed atomic
replace plus receipt/finish, no native compute effect. It still negotiates the
PVS contract before admission. Do not invent a boot native helper to fit RPC.
Share producer persists mapping prepare before handoff; receiver reloads exact
fixed input. Preserve existing share API asynchronous behavior.

`pvs_events.produce` captures selected external events before normal dispatch;
`enqueue_direct` and the extension decorator capture direct legacy delivery
before its action-event wrapper; manager periodic calls `process_pending`.
`pvs_events.receive(compute, context, instance, token_id)` only attempts
WAITING admission, using host/cell/resource checks and an atomic claim. It
observes an already admitted/UNKNOWN record without minting new authority.
The two exact kinds are `network_vif_deleted` and `volume_extended`.

WAITING has no owner, handoff or phase authority. Its wake hint must not become
a fabricated ordinary handoff/generation or reconstruct an invocation. Wire
the fixed event wake/admission consumer alongside the typed ordinary receiver,
preserving this distinction and the durable periodic fallback. Resolve exact
cell/instance/project/source from trusted stored input, not arbitrary kwargs.

## Factory and native control

The provisional factory coupling found during your readiness pass is removed:
`storage_adapters.volume_driver(host, native_control, connection_info)` has no
ordinary-record/snapshot dependency. PVS extension uses a separate explicit
`extension_volume_driver` seam. Shared `mutation_native` contains proxies only;
state/worker/helper/RPC controls remain in the compute invocation. Your core
LUN consumer must construct real winning-dispatch authority as already briefed.
No fake ordinary token or snapshot is needed or permitted.

## Admission and admin discovery

PVS fix report describes symmetric resource claims for unmanaged devices.
Managed topology remains exclusive; WAITING blocks NEW first-LUN admission,
but cannot invalidate active LUN completion. Unknown effects remain held.
Unmanaged extension/deleted-VIF use accepted target-specific proofs and only
managed operations hold the instance native lock.

`list_open` still returns all unclosed rows, including WAITING/UNKNOWN, and is
currently unbounded. Final management discovery must deliberately bound the
query/result, not truncate after an unbounded fetch.
`InstanceDeviceMutation.list_pvs_event_history(context, instance_uuid,
project_id, limit=100, after_id=None)` is bounded1..1000, ordered by UUID;
marker must belong to the exact instance/project/event set. Continue from last
ID until empty; this is not a stable snapshot, so fresh discovery is required
for concurrent inserts before a cursor. Closed stale/terminal events remain
inspectable. Do not create a second public ordinary HTTP token/client family.

No-effect WAITING cancel uses existing `revoke_no_inflight`, with explicit
expected owner `{'role': None, 'id': None, 'generation': 0, 'host': None}`,
exact expected revision and stable action key. Replay must reuse the original
owner input, not re-read changed ownership. Cancel/admit races and lost reply
already have real DB coverage. DISPATCHED/UNKNOWN cannot be cleared.

## Later mandatory consumers and limits

Task5b reconstructs current and pending shared mount references before use via
`restore_owned` / `restore_pending`. Task5e constructs real lifecycle owners,
persists child mount intent before dispatch and commits mapping status with
the parent receipt via the transactional subwriter. PVS fake-child tests are
helper evidence only; final5a2z does not complete those lifecycle tasks.

NFS `[manila] share_access_nfs_scope=exclusive-host` is default unqualified;
authoritative host/cell/compute/configured-IP construction states a deployment
contract, not effect settlement. Task5c/rollout qualify actual principal and
backend semantics; general shared CephX nova final deny remains held.

Managed `device=lun` capacity extension remains unqualified v1, held before
native observation/dispatch as `needs_reconciliation/pvs_event_unsupported`,
phases empty. The existing no-effect disposition applies. Ordinary managed-disk
extension is separately supported; Nova refusal does not undo external Cinder
resize. Task5c/7 must preserve this limit in qualification/operator guidance.
