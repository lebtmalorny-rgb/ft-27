# Task5a2z interface readiness — read-only preparation

2026-11-13. Checkout `work/nova-lun-hotplug`, branch `feature/lun-hotplug`;
observed HEAD `4302e7a7ed7472605ede0d3691e01fa6c0ae3fc1`. Accepted storage
`5f39d993aa560f8894eca7ee9eed28760ec0694a`, accepted network at HEAD, as assigned
by root. PVS is the sole source/test writer. Its dirty interfaces below are
observations, not accepted contracts. Its current report says implementation
in progress and explicitly lists unfinished work. No source release follows
from this note.

Read the closure brief, native/admin companions and parent routing/authority
map. Reuse their complete matrix; the slice below is only the first RED entry.
No suites, dependency imports, source/test edits, Git mutations or native/cloud
operations were performed. The only write is this ignored note.

## Stable predecessor seams to consume

* `storage_adapters.volume_driver(host, scope, connection_info)` at accepted
  network HEAD constructs fresh real FC/iSCSI volume drivers and owned
  connectors. The accepted function reads protocol/configuration, not an
  ordinary record from the scope. Preserve `qualify_selected()`, the pinned
  tuple and installed helper signatures, default iSCSI iface, root helper,
  multipath and scan settings from the accepted storage report. Pre-effect LUN
  qualification still needs wiring; this is not deployed-host qualification.
* The finite connector controls are `native_call`, local-only `check_native`,
  sticky `mark_incomplete`, worker registration/settlement and detach-only
  `require_removal`. `mutation_native.OwnedHelper/OwnedHost` are proxies only.
  State, `run_helper`, `_rpc` and `confirm` remain in compute
  `device_mutation._AttachInvocation` (48 onward). `_rpc` refuses a wrong native
  thread before the green semaphore; no repository/OVO/RPC occurs inside
  `native_call`. Reuse finite native controls with real LUN authority, not this
  ordinary constructor with a fabricated record/grant. No per-command RPC queue.
* `compute/lun_hotplug._Execution.run_phase` (295) checks/seals/dispatches, sets
  `_dispatch=(phase, revision)`, calls `send`, then clears `_dispatch` before
  observe/confirm. Thus the existing final guard no longer checks that exact
  dispatch tuple. Connect (592) reloads CI and checks the sealed digest before
  `NativeAdapter.execute_connection`; disconnect (882) checks connected
  identity and both domain removals. Preserve those real guards and inputs.
* `virt/libvirt/lun_hotplug.NativeAdapter.execute_connection` (813) reconstructs
  and compares immutable intent, selects cached `_get_volume_driver`, invokes
  `before_send`, then calls connect/disconnect. This actual consumer still does
  not use accepted owned connectors. Scope must originate only after winning
  dispatch, binding operation/instance/project/host, executor/generation,
  phase/revision and intent digest, and remain held through settled observation
  and final confirmation. Saved DISPATCHED/UNKNOWN cannot mint that scope.
* Detach retains `detach_send_guard`, `disks_absent`, released topology and
  exact BDM/attachment/CI. Factory removal proof additionally needs the accepted
  privileged selected-device preimage and absence checks. Existing
  `transport_absent` is checked after disconnect and again immediately before
  `attachment_delete_once`; neither XML nor adapter absence replaces the other.
  A general change to run_phase must account for local-write phases that update
  `self.op`; do not impose an unchanged connect revision on every phase.

## Current wire and management seams

`objects/service.py` is service70; compute manager target and public LUN RPC are
6.6. No `execute_device_mutation` entry exists in manager/rpcapi. The accepted
storage/network selectors remain private `_storage_mutation_transport` and
`_network_mutation_transport`; actual production API construction does not set
them. Storage consumes `require_storage_contract`, `reserve` and `cast`, with
`storage_mutation.receive`; network consumes `require_network_contract` and
`execute_network_mutation`, with `network_mutation.receive`. Preserve the
ordinary v2 attach/reserve receiver as well as storage flow1 consumers when
mapping a fixed stored kind/step to receivers. The final typed wire must carry
instance/token/handoff generation/fixed step, reload authoritative arguments and
reject version loss. Reserve and NIC attach remain calls; final volume attach/
detach and NIC detach remain casts. Recheck service71/RPC6.7 slots only after
accepted PVS release; do not advertise them from preparation.

`nova/cmd/manage.py:CATEGORIES` has no `device_mutation` group yet. The approved
group is an extension to existing nova-manage, using its admin context/cell
targeting pattern, not a presently completed command. Repository `get`,
`list_open`, `revoke_no_inflight`, `finish` and OVO counterparts are concrete
typed seams. `list_open` uses explicit instance/project and `closed_at=None`,
so WAITING remains discoverable independently of execution `_open` filtering.
Show requires a safe projection, explicit cell/instance/token and correct
project; discovery is scoped to the instance. Current list_open returns all
matching rows, so bounded command output still requires deliberate handling.

Revoke input remains `expected_revision`, complete `expected_owner` shape
(`role/id/generation/host`, including nulls) and UUID `action_key`. Preserve the
same expected owner verbatim on lost-reply retry: receipt hashing precedes the
revision check and revoke changes owner/generation. Confirmed resources remain
held; DISPATCHED/UNKNOWN cannot be cancelled. All-confirmed reconciliation
must verify the actual completion invariant and finalize once, not relabel
revoke as success. Task6's packaged Keystone client remains the LUN recovery
HTTP surface; no second ordinary HTTP/client family is needed.

## Provisional PVS handoff questions before release

1. What accepted PVS commit, OVO/MIN version/fingerprint, support negotiation
   and exact fixed receiver/step map supersede accepted network OVO1.5?
   Current dirty OVO says1.6 and `require_pvs_contract(1)`; private
   `_pvs_mutation_transport`, `pvs_mutation.receive` and `pvs_events.receive`
   cannot be frozen from unfinished work. Include periodic/direct/lifecycle
   handoffs and qualification names in that final report.
2. Does final PVS preserve the FC/iSCSI factory's finite native-scope interface?
   Dirty `storage_adapters.volume_driver` currently unconditionally evaluates
   `scope.snapshot['kind']` before protocol selection to recognize
   `volume_extended` NFS/RBD. Accepted HEAD has no such dependency. Resolve or
   explicitly document this concrete coupling before the LUN consumer reuses
   it; do not fabricate ordinary snapshot/kind data to satisfy the branch.
3. What is the final bounded event-history/discovery result contract and
   ownerless expected-owner shape? Current provisional
   `InstanceDeviceMutation.list_pvs_event_history(instance_uuid, project_id)`
   delegates to VM/project-scoped `pvs_events.history`, but the inspected query
   ends in `.all()` with no explicit row bound/pagination. Existing list_open
   already includes WAITING. Current revoke adds a WAITING/no-owner/no-phases
   path under the same barrier; consume accepted replay/receipt semantics
   after review rather than creating another cancel endpoint.
4. Confirm final WAITING admission split and native scope ownership in the
   accepted report: all admitted/unclosed work excludes first LUN; WAITING
   additionally excludes NEW first-LUN admission, but cannot invalidate an
   already active LUN or prevent its finish. Independent unmanaged work stays
   concurrent. Any changes to shared control need an explicit final handoff;
   current PVS report says proxies remain shared and core LUN is unchanged.

These are predecessor interface questions for root/PVS acceptance, not new user
decisions. No architecture expansion is proposed.

Root relayed both concrete findings to the sole PVS writer during this pass.
The intended resolution is fixed: FC/iSCSI factory retains a finite
native-control-only scope contract, with extension-record coupling kept at a
fixed PVS extension seam; event history is bounded at query/result level, not
only projected after `.all()`. Await the accepted implementation/handoff of
these rulings; this readiness pass neither fixes nor reviews that source.

## First bounded RED slice after explicit source release

Start in the existing `LunExecutorFixture` / `LunExecutorTest` core path with
real repository, claim, run_phase and NativeAdapter. The current fixture
installs fake cached `connect`/`disconnect` methods; those are insufficient for
this slice. Reuse accepted storage syscall/transport peers around actual Nova
FC/iSCSI drivers and installed connector bodies. Do not replace their
connect/disconnect, authority checks or scope finalization with mocks.

1. Parameterize one single-path successful connect then disconnect for FC and
   iSCSI. Spy the real accepted factory and fail if cached driver is reached.
   Assert winning-dispatch binding reaches the installed body, exact returned
   CI/WWID reaches bdm_connected, both domain removals precede disconnect,
   device preimage/absence plus LUN transport absence precede Cinder delete,
   all workers settle and each phase confirms once. On current source the
   factory-reached assertion is expected RED; no result was run or claimed.
2. Inject first native command reply loss through those peers, with installed
   exception/cleanup behavior intact. Assert one attempted command, no replay/
   compensation or later BDM/Cinder success, sticky uncertainty and retained
   UNKNOWN/guard/resources even if an outer helper catches the error.
3. Bound one iSCSI multipath late-worker case and one owner/phase-revision or CI
   drift at existing before_send/final-confirm fences. Pending worker/poison
   prevents confirmation and late success cannot clear it. Native worker
   checks stay local; actual RPC checks occur on the creator native thread.
4. Duplicate delivery / saved DISPATCHED or UNKNOWN may observe but create no
   new scope and execute no connector. Distinguish a caller transport timeout
   (original winner may still settle once) from helper cancellation/native
   uncertainty (scope poisoned). Keep subprocess/join bounds and explicit
   send/cleanup/confirm counts; do not begin with a broad affected-suite run.

This first slice does not replace the native-handoff matrix's remaining
single/multipath, protocol/direction, strict disconnect and unsupported-tuple
cases. Preserve encrypted/multiattach LUN exclusions and ordinary behavior.
No attach/recovery path may auto-power/pause/reboot. etcd and Masakari→Ironic
context is not fencing or settlement evidence. Future implementation follows
the applied root SDD workflow only after accepted PVS and explicit root release;
all5 integration/runtime qualification and lifecycle5b–h remain gated.
