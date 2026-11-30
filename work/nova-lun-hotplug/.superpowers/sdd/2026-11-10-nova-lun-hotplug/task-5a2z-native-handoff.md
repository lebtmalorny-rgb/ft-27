# Task5a2z native LUN consumer handoff

Read-only preparation against accepted storage `5f39d99`, refreshed against
accepted network `4302e7a` on2026-11-13; no source release, source/test change or
suite run. Companion to task-5a2z-brief.md, not a replacement. PVS package5a2p is
now the sole source writer, so consume its final accepted handoff before5a2z.

Bounded semantic refresh confirms `virt/libvirt/mutation_native.py` contains
only `OwnedHelper`/`OwnedHost` native-call proxies. It is NOT a standalone scope
state/authority implementation: local state, worker accounting, run_helper,
owner-thread RPC guard and confirm remain in compute `_AttachInvocation`.
`check_native` remains local-only; `_rpc` rejects off-owner native threads before
touching the green semaphore. The LUN adapter still calls cached
`driver._get_volume_driver` in `execute_connection`; this mandatory gap is not
closed by network acceptance. Extract/reuse finite native control as described
below while keeping a real LUN-specific authority adapter, no fabricated ordinary
record. Reconcile any later PVS scope extraction at its accepted handoff.

## Exact existing seam

`nova/compute/lun_hotplug.py:_Execution.run_phase` seals immutable arguments,
CAS-dispatches with the winning executor/generation/revision, sets `_dispatch`,
calls `send`, clears `_dispatch`, observes and confirms. `connect` reloads the
protected BDM CI, checks its digest against the seal and passes `check_guard`;
`disconnect` checks exact connected identity plus both disks absent and passes
`detach_send_guard`. These are the authority and input owners to preserve.

`nova/virt/libvirt/lun_hotplug.py:NativeAdapter.execute_connection` reconstructs
and compares the complete connection intent, then currently selects
`driver._get_volume_driver(connection_info)` and calls its connect/disconnect
once after `before_send()`. This only bounds the outer Nova call: cached legacy
connectors still own nested retry/cleanup/workers. Replace that selection with
accepted `storage_adapters.volume_driver(self.driver._host, scope, CI)`, not a
new os-brick factory/global patch or an ordinary attach helper invocation.

The factory constructs a fresh actual `LibvirtISCSIVolumeDriver` or
`LibvirtFibreChannelVolumeDriver` with an owned connector, same rootwrap executor,
root helper, `volume_use_multipath`, `num_volume_scan_tries` and
`volume_enforce_multipath`. iSCSI permits only default iface. FC passes CI data
as both connector properties/device_info on disconnect; iSCSI passes data/None.
Keep these real driver bodies: connect writes selected `device_path` (plus FC
`multipath_id`) into the invocation's CI. Persist that result only through the
existing `bdm_connected` phase after strict connected/WWID observation. Do not
mutate a shared cached driver, infer protocol from a saved path, or discard
normal single/multipath success behavior.

Factory qualification currently checks pinned os-brick6.11.1,
keystoneauth1 5.10.0, oslo.concurrency7.1.0, python-cinderclient9.7.0, selected
connector mappings and method signatures. `qualify_selected` also checks shared
LinuxSCSI helper seams. Make pre-effect qualification explicit in LUN readiness
before allocating/connecting, retain factory checks, and test old/unsupported
receiver/dependency refusal. This is the accepted tuple, not a deployed-host or
all-backend guarantee. Keep LUN's encrypted=False/multiattach=False exclusions.

## Minimum invocation control contract

Extract/reuse only native control, with a LUN-specific authority adapter.
Do not instantiate ordinary `_AttachInvocation` using fabricated record/grant,
BDM kind, token, flow, or local receipt. No second durable workflow is needed.

* Construct one fresh scope only on the stack that successfully dispatches
  `connect` or `disconnect`, bound to operation UUID, instance/project/host,
  executor/generation, exact phase/revision and immutable intent hash. A saved
  DISPATCHED/UNKNOWN row, duplicate delivery, observation or matching XML cannot
  construct it, revive it, or authorize a second helper.
* At helper start revalidate the exact retained dispatch on the owning native
  thread. Preserve LUN `before_send` after adapter reads and before effect.
  Native-only nested sends use retained local authority while the unrevokeable
  winning dispatch remains held; no durable RPC before each os-brick command or
  universal cross-thread RPC queue is required. Any actually RPCful adapter
  action must run/marshal to the owner, never issue repository/OVO/RPC calls
  from an os-brick native worker. Accepted storage `check_native` is **local
  state only**, not a fresh durable check. Preserve existing before_send checks
  and the fresh owner/final confirmation fence. No RPC runs under a native mutex;
  any necessary marshalling must not deadlock owner-side worker settlement.
* Supply `native_call(fn, ...)`, `check_native()` and sticky
  `mark_incomplete()` semantics used by owned executors/LinuxSCSI/FC/iSCSI.
  Register/account nested workers before work; release short original-native
  mutexes before yielding, callback, native I/O, lazy OVO or RPC. Every exception,
  unknown reply, rejected late launch and dropped worker result poisons this
  invocation. Later successful reads/helper return cannot clear that flag.
* Keep the dispatch binding and scope alive through complete helper settlement,
  exact result observation and the final confirmation gate. Current run_phase
  clears `_dispatch` immediately after send: integration must preserve an exact
  phase fence through confirmation, accounting for existing local-write phases
  if the primitive is changed generally. Limit native-scope use to these actual
  connection consumers; do not alter every phase or journal schema gratuitously.
* Before confirm require helper returned once, no registered/pending workers,
  no uncertainty, fresh owner/revision/intent and exact result. A parent return
  with an outstanding worker is not completion. A late result must be discarded
  once poisoned/closed; no CI save, BDM write, Cinder cleanup or confirm can be
  driven by that result. Existing `fail()` retains DISPATCHED→UNKNOWN and
  needs_reconciliation evidence; native-call timeout or helper cancellation must
  poison the live scope even when unwinding uses BaseException. Caller transport
  timeout alone does not cancel/poison a still-running winner or revoke authority;
  that original invocation may finish once if all its evidence remains valid.

The accepted iSCSI `_connect_vol` adapter catches worker failure, marks sticky
uncertainty and settles `_WorkerProgress` counters so the installed parent loop
can join. Its swallowed exception is deliberately **not** successful helper
completion. Scope worker checks and the final fence must enforce that distinction.
The accepted `_Executor` forces attempts=1/raise_timeout=True; later retry and
attach-error cleanup enter poisoned scope and must produce zero native sends.

## Disconnect authority and exact proof

Provide the factory scope's `require_removal()` from the LUN detach prerequisites,
not a fake ordinary descriptor receipt: exact sealed disk/BDM/attachment/CI,
confirmed live and config removal, strict `disks_absent()`/released topology,
and fresh `detach_send_guard`. Establish that removal fact on the owner thread;
worker-side require_removal checks the retained immutable fact plus local scope
state under the unrevokeable dispatch. Existing durable before_send checks stay
on the owner thread; only actually RPCful adapter actions require marshalling. Connect scopes never
have removal authority, including after a known/unknown connect failure.

Preserve `_Disconnect._bind_disconnect` → privileged
`inspect_connection_devices(selected_path, exact_names)` before removal and
`_complete_disconnect` → `connection_devices_absent(proof)` under the installed
connector lock. Empty names, missing paths, permissive no-session exit, changed
binding or swallowed VolumeDeviceNotFound are not absence proof. Never enable
force/ignore_errors. Ensure an outer libvirt driver swallowing an exception
cannot hide the scope's sticky failure. After settled helper success, retain
LUN `transport_absent()` using sealed protocol identity/saved WWID, live+config
absence and overlap checks. Recheck it before attachment_delete as already done.
Neither adapter absence alone nor LUN XML alone authorizes Cinder deletion.

## Named source gaps for5a2z

1. Winning-dispatch construction and lifetime/finalization fence in `_Execution`;
   pass the invocation explicitly to the two connection calls.
2. Native-only shared control reuse plus LUN owner-check/removal adapter;
   owner-thread execution of actual RPCful actions and rejected/late-worker
   outcome handling; no new per-command durable authority coordinator.
3. `NativeAdapter.execute_connection` factory selection and qualified preflight,
   preserving exact input checks and before_send; no cached legacy delegation.
4. Exception/timeout-to-UNKNOWN and no-confirm/no-follow-on gates covering a
   normal outer helper return after an internally caught failure.
5. Actual core path tests below, including prerequisite removal and physical
   absence proof. Existing ordinary storage tests alone do not qualify core LUN.

## Compact RED matrix (actual core receiver and installed bodies)

Use real LUN repository/claim/run_phase/NativeAdapter plus actual Nova volume
and selected installed FC/iSCSI bodies; replace syscall/transport/domain peers,
not connect/disconnect or scope finalization. Bounded subprocess/worker joins.

| Case | Required failure before integration; final assertion |
| --- | --- |
| FC and iSCSI attach, single and multipath | Owned factory reached once; exact returned CI/WWID committed, all workers settled, one confirm; cached helper untouched. |
| FC and iSCSI detach, single and multipath | Only after both domain removals; exact device preimage/absence then LUN transport absence; one Cinder delete and final release. |
| First command reply loss, each protocol/direction | One attempted effect; no repeated command, attach cleanup, logout/unlink/delete follow-on; UNKNOWN and retained allocation/attachment. |
| Nested caught error/VolumeDeviceNotFound | Even an apparently normal outer return cannot confirm or advance; sticky failure retained. |
| iSCSI multipath late worker, dropped result/parent return | Pending worker prevents confirm; poisoned late launch emits zero command; later success cannot restore eligibility; installed counters settle without hang. |
| Owner/revision/CI drift at existing before_send and final confirmation fences | Owner-thread durable check refuses at the required fence; nested native sends use retained local checks. Actual RPCful actions remain owner-thread-only; no held native mutex across RPC. |
| Detach missing/rebound selected device or path; false absence | Zero attachment deletion/BDM destruction/allocation release; exact binding proof required, not exit status/path absence. |
| Caller transport timeout versus helper cancellation; duplicate/restart DISPATCHED/UNKNOWN | Transport timeout leaves original winner eligible to finish once; cancellation/uncertain native call poisons it. Neither allows a new scope/replay/cleanup; active durable guard remains. |
| Unsupported tuple/signature/iface and mismatched sealed reference | Pre-effect refusal; no legacy fallback or fake ordinary token. |

No new user decision is needed. The one implementation coordination dependency
is the accepted NIC native-control contract (names/location and handling of
actually RPCful actions); requirements above remain stable regardless of naming.
Actual Linux/QEMU/SAN behavior, real wire activation and remaining5a2z acceptance
remain unqualified by this preparation.
