# Task5a2 — actual device routes and safe completion

Preparation only; implement after reviewed5a1 and explicit release, on reviewed
Task4b ancestry. Complete the one logical5a together with5a1; all5b-h remain.
Read task-5a-brief.md,5a1, final4a and Task6 no-inflight/receipt/retry contracts.

## Routing and version contract

New distinct service71/RPC6.7 contract (verify slots after4b) requires token-aware
receivers and native boundaries. Public ordinary request/response/body semantics
remain unchanged. Internal token is generated once per accepted API invocation
and carried through every hop, never reconstructed from stale Instance state.
Read-only eligibility checks can precede begin; every resource/BDM/port effect
must follow it. Call policy and ordinary validation as before.

Prefer one narrowly typed new RPC `execute_device_mutation(context, instance,
token_id, handoff_generation, step)` over many optional token arguments silently
dropped by old RPC versions. `step` belongs to a fixed kind/flow allowlist, not
an arbitrary method name; repository supplies authoritative args/results. The
reservation step may call synchronously to return a device name/receipt; final
volume attach keeps ordinary asynchronous semantics; NIC attach remains synchronous (`call`), while NIC detach retains its
existing asynchronous (`cast`) behavior. Losing/duplicate claim returns saved status or busy, never effects.

Token-aware compute must reject untracked direct calls for an activated device
contract. Legacy ordinary behavior remains for pre-contract hosts where new LUN
admission is impossible. Activation requires every producer/conductor/compute
writer upgraded plus pre-upgrade queued work drained/settled; compute version
alone cannot prove this. Token machinery stays enabled for capable hosts when
new-LUN feature flag is false, and for managed VMs indefinitely. Old RPC receives
no silently downgraded token. Source capability/trait propagation beyond this
version gate remains5c.

## Fixed normal flows and ownership handoff

Declare flow version1 and a small named phase allowlist in the pure5a1 contract.
Prefer existing successful ordinary helpers inside ONE retained helper grant;
do not rewrite every encryption/protocol/backend workflow into the LUN engine.
The grant remains unresolved across all its internal physical calls, local
saves and final verification. No owner transfer/revocation is possible during
it. Token-scoped switches/adapters disable unsafe retries/exception cleanup and
expose any ambiguous attempt; a partial helper stays UNKNOWN without a promise
to resume its private substeps. The selected backend's normal success must
actually settle all internal work before a helper receipt may be CONFIRMED.
Optional branches (stopped guest, encrypted disk, existing port) are validated
and sealed as helper input semantics, not operator-defined executable plans.

**Ordinary volume/CD-ROM attach:** API begin owns request; handoff to compute
`reserve_bdm`; compute claims, computes device name using the existing real
helper and commits reservation via apply_local; handoff back to API
`reserve_attachment`; API claims, dispatches attachment_create_once, confirms
attachment ID, then atomically binds it to exact BDM. Handoff to compute
`attach`; receiver claims and dispatches `compute_volume_attach` once, wrapping
the existing successful DriverVolumeBlockDevice.attach/driver attach behavior.
Inside that grant, scoped Cinder calls use *_once, connection/encryption/native
insertion keep their existing semantics, and local saves validate current
token/owner/grant. Disable the existing unconditional failure detach/disconnect/
attachment-delete/BDM-destroy branches for this route. Confirm the helper only
after complete return and strict BDM/Cinder/domain/transport outcome, retaining
needed protected result; then atomic descriptor finalization/finish. Preserve
ordinary disk/CD-ROM semantics and read-only CD-ROM; do not apply LUN
volume-type/WWID policy to ordinary disks.

Outputs needed across CONFIRMED helper boundaries must be protected results;
the helper's internal temporary values are not a resumable durable prefix.
If a crash loses them while DISPATCHED, keep that helper UNKNOWN. A timeout
after reserve RPC cannot destroy BDM by API finally. A timeout waiting for
receiver completion cannot revoke a claimed compute owner. A lost handoff reply
is resolved from record/receipt, not by minting another operation/token.

**Ordinary detach:** begin before API `begin_detaching`; that mutation needs a
scoped single-attempt method and its own receipt. Compute handoff then exact
BDM/attachment validation and one retained `compute_volume_detach` helper grant:
token-aware native removal has no ambiguous retry and verifies absence before
host disconnect/encryption close, exact Cinder delete/legacy terminate path,
guarded BDM/cache changes and descriptor finish.
Legacy attachment_id=None path is a separately named fixed branch; do not
pretend existing initialize/terminate/attach/detach helpers are retry-free.
Offloaded attach/detach keeps its no-domain branch, with the same API-side
receipts/local writes and no fabricated running-domain verification.

**NIC attach/detach:** begin before placement/PCI/Neutron mutations. Compute
claims; one retained `compute_interface_attach`/`compute_interface_detach` grant
may cover the existing successful allocation/PCI, Neutron, VIF/native and cache
helper sequence if its nested attempts and cleanup pass the audit below.
Detach verifies domain absence before unplug/unbind/delete/release. Record
port IDs/preexisting provenance and exact allocation identities in the final
protected result; do not derive later cleanup resources from an unrelated
cache. An interrupted create whose ID was lost remains specifically uncertain.
No need to create a protocol-general NIC workflow engine.

Runtime helpers with multiple subeffects use one phase only when the adapter
contract proves a single invocation accounts for all subcalls, has no unresolved
retry and returns only after every subeffect settles. A successful composite
return after an earlier unknown subattempt is NOT CONFIRMED. If a necessary
helper cannot meet this bounded contract with narrow switches/adapters, report
that concrete functionality before implementation instead of redesigning every
backend or silently rejecting the whole ordinary feature. Read polling is not
a send grant. Splitting a demonstrably necessary small fixed boundary is allowed
only with an explicit reason; it is not the default implementation strategy.

Explicit successful or known-no-send failure branches may perform planned
cleanup under NEW grants whose exact resources derive from confirmed results.
Unknown previous helper/add/remove/connect forbids compensating disconnect/delete:
record needs_reconciliation. Cleanup grant/receipt obeys the same owner rules.

## Mandatory source wiring map (inspected4a base)

| Route and source | Required treatment |
| --- | --- |
| Ordinary disk and PVS2.107 CD-ROM: `api.py:_attach_volume`, `_attach_volume_shelved_offloaded`, `_detach_volume`, `_detach_volume_shelved_offloaded`; `manager.py:reserve_block_device_name,attach_volume,detach_volume`; `virt/block_device.py:_volume_attach,_legacy_volume_attach,_do_detach` | Token spans API-Cinder-RPC gap and each native/local/cleanup boundary. CD-ROM uses the same route, not a separate unguarded PVS exception. |
| `api.py:swap_volume`; `manager.py:swap_volume,_do_swap_volume,_swap_volume`; attachment controller `_update_volume_regular` | Managed-LUN swap prohibition from4a remains. Ordinary disk swap and BDM attribute edits on the same VM need admission and exact cleanup/output accounting; even ordinary swap can invalidate preserved disk identity. Direct BDM attribute writer must share transactional guard. |
| `api.py:attach_interface,detach_interface`; `manager.py:_attach_interface,_detach_interface`; `network/neutron.py:allocate_for_instance,deallocate_port_for_instance` | Begin before resource allocation. Per-port manager lock is not instance-wide exclusion. Token-aware native scope plus host-shared UUID lock for managed layout work; preserve unrelated unmanaged concurrency. |
| PVS2.106 `server_boot_order.py:update` -> `api.py:set_instance_boot_order` -> `InstanceBootDeviceList.replace` -> `db.instance_boot_device_set` | Existing writer only locks instance; use barrier and token-aware atomic local replacement/receipt. Protect delete_all/direct object callers too. No native effect or power action; retain pending_power_cycle result and allow valid completed-topology changes. GET/list remain reads. |
| `server_shares.py:create/delete` write ShareMapping BEFORE `compute.API.allow_share/deny_share`; manager allow/deny/mount/umount | Acquire at controller/service helper before first mapping write, not only compute API. Share/native/manila effects and cleanup join ownership. Incompatible frontend layout is rejected by explicit topology preflight before effects, not a silent universal lifecycle prohibition. |
| `manager.py:_process_instance_vif_deleted_event` at11635+ | It currently changes cache and directly driver.detach_interface. Persist trusted pending event; obtain token before either mutation, preserve event through active-LUN conflict, then verified descriptor removal. An already deleted Neutron port is not proof native detach settled. |
| `manager.py:extend_volume` at11689+; API external volume-extended dispatch | It currently saves BDM size before driver effect. Persist pending event/admit token first; exact BDM binding, native extension and DB size update are accounted for. Preserve safe failure state; managed LUN unsupported native size semantics must be explicit, never legacy fallback. |
| `api.py:volume_snapshot_create/delete` -> manager direct driver calls | Snapshot/block-job changes can modify backing/device state; acquire token and journal fixed native work, no stale-decorator-only exception. Retain existing offline-merge rejection. |
| `api.py:add_fixed_ip/remove_fixed_ip` -> manager/network update paths | Include exact port mutation when invoked on protected VM; ordinary retry loop across ports is not one settled attempt. Keep cache-only refresh distinct from a Neutron update. |
| Driver PCI/mdev attach/detach helpers invoked by resize/migration; `remove_volume_connection`, `_rollback_volume_bdms`; startup/periodic cleanup | They must require their owning lifecycle/migration token at the call boundary. Full lifecycle execution belongs5b/5f/5g, but no direct helper may manufacture ordinary authority to bypass active LUN. |
| PVS `add_runtime_ssh_key` and ordinary metadata/status reads | Metadata-only update, not frontend/storage change; do not invent a device hotplug reservation. Existing policy/state behavior and observational saves remain. |

This map is an explicit coverage checklist. If deeper inspection finds another
effectful route, add its actual call chain and a test before declaring5a complete.
Do not hide omissions behind a guard decorator or label unsupported paths
"future" while enabling first LUN admission. Lifecycle bodies remain assigned
to later units; corresponding bypass prevention must hold while this feature
is disabled and in integration tests, with final activation gated on full5.

## No hidden attempts or legacy cleanup escape

- `volume/cinder.py:967-970,1018-1030` retries update/delete on500/504 and swallows
  delete404. Token path uses reviewed attachment_*_once where payload semantics
  match; add scoped equivalents for begin/roll_detaching and legacy volume
  actions when needed. `_SingleAttemptSession` pattern disables retries,
  reauthentication replay and redirects per request; never mutate shared client
  policy for unrelated callers.404 observation is not settlement of an old send.
- `network/neutron.py:250-273` sets configurable connect_retries; allocate/
  deallocate helpers also have internal cleanup. Provide a scoped single-attempt
  client/adapter per mutating native call and an attempt-uncertainty signal for
  the retained helper grant; preserve reads and legacy callers. Placement and Manila
  mutation clients need the same explicit attempt audit when reached.
- `virt/libvirt/driver.py:2356-2411` attaches then disconnects on broad failure;
  `virt/block_device.py:647-738` deletes attachment after driver error, and
  detaches/deletes after complete error. These branches must not run behind the
  token path. Put extraction in focused shared primitives plus token-aware
  sequencing, retaining the unchanged ordinary legacy branch where admitted.
- `driver.py:_detach_with_retry,_detach_from_live_with_retry` repeatedly sends
  for ordinary disk AND NIC, including timeout cases. Token-aware adapter uses
  one exact native remove and strict read/wait. No retry on UNKNOWN, no relaxed
  Guest.get_disk absence proof, no disconnect while domain access is uncertain.
  Audit os-brick/encryptor/os-vif callbacks and asynchronous local workers too.
- An outer receipt around an UNMODIFIED unsafe helper is insufficient. One
  retained grant around a proven helper with narrow retry/cleanup controls is
  preferred. Never revoke/transfer while it runs; every cleanup/local write must
  remain inside that current grant or obtain its own new guarded authority.

### Concrete bounded-integration questions, not blanket refusal

Source establishes unsafe default Cinder retries, libvirt detach retries,
driver/block-device exception cleanup, and Neutron connect retries/cleanup.
These need narrow scoped controls and attempt-count failure tests. It does not
yet establish whether every installed os-brick connector, encryptor, os-vif
plugin, Placement/Manila request or asynchronous block job returns only after
all effects settle. Inspect the actual invoked helper before changing it; reuse
a safe normal-success contract where it exists. If a required plugin hides an
unobservable ambiguous retry, identify plugin/function/call path and ask the
controller for a bounded extension; do not assert such a path CONFIRMED, promise
universal resume, or implement a speculative replacement storage/network stack.

Concrete cases which this bounded design intentionally cannot automatically
settle: lost native Cinder create/update/delete without a correlated final
receipt; an interrupted whole helper with possible remote work or lost internal
resource IDs; and already admitted pre-upgrade ordinary work with no token.
The first two retain explicit uncertainty for actual Task6/maintenance evidence;
the third requires rollout drain/settlement before activation. None justifies
silently rejecting otherwise successful ordinary functionality. No additional
structural impossibility of the whole-helper approach was established by this
source-only preparation. Async snapshot merge already waits for block-job
completion in `driver.py:4020-4023,4073-4076`; keep that wait under its grant and
verify final outcome, rather than treating job launch as helper completion.

## Safe administrator disposition and event retention

Deliver narrow admin show/reconcile/cancel with exact cell/instance/token
identity, expected revision and stable action key. Suggested local surface:
`nova-manage device_mutation show|reconcile|cancel`; use existing cell targeting
and OVO, safe projections, no raw CI/XML and no unbounded cell scatter mutation.
Show is saved-state only. Reconcile may perform read-only native verification
under correct ownership and finalize an already complete receipt/invariant.
Cancel invokes no-inflight revocation and closes only never-effectful tokens;
confirmed allocated resources stay retained for explicit guarded cleanup.

Positive cases required now: queued-unclaimed/no-effect cancel; no-inflight
logical revocation of old API sender; final receiver/local result committed but
reply lost; completed receipts plus invariant close exactly once. Unknown native
create/update/detach remains held with a safe reason until Task6's actual evidence
contract exists; cached rows/XML/heartbeat cannot authorize release. A still
running old API sender paused before dispatch fails after revocation; paused
after grant prevents revocation even if native call has not started.

Trusted events use `enqueue_event(event_type, instance, resource_id,
source_event_identity)` to persist a waiting record under the same instance
barrier, even while another operation owns the guest. Caller-supplied tenant
flow/phase/evidence is never accepted. Use an available stable native event ID;
where absent, coalesce only an equivalent still-open event for that resource,
never conflate a later event after a terminal receipt. `admit_waiting_event`
checks no conflicting owner and claims before any cache/BDM/native effect.
Existing compute periodic framework retries only WAITING admission or observes
receipts; it never replays DISPATCHED/UNKNOWN native effects. Re-observe current
resource state and source host at admission; don't run a stale event on a new
owner by substituting the new host. If event admission is deferred, API/worker
acknowledgement requires the durable waiting row, not log-and-drop.

## Meaningful integration acceptance (beyond5a1 tests)

- Real API -> actual begin DB -> delayed reserve RPC -> API Cinder create ->
  delayed final compute RPC -> actual receiver/native peers -> finish. Pause at
  each gap and concurrently admit first LUN in another DB session. Every order
  proves exclusion with actual row state and zero losing effects.
- Ordinary successful disk/CD-ROM and NIC attach/detach, with existing managed
  topology and without it. Retain unaffected addresses; verify final native
  XML plus persisted descriptor delta. Test two unmanaged ordinary tokens can
  progress without invalidating one another. Feature-disabled new attach still
  uses protection and permits existing-topology operations.
- Actual HTTP500/504 lost effect in Cinder transport fixture asserts exactly one
  send and zero automatic attachment/BDM/disconnect cleanup; likewise NIC lost
  create/update, libvirt detach timeout and late old receiver. Later unrelated
  success must not overwrite earlier unresolved attempt as CONFIRMED.
- Pause API sender before versus after dispatch; revoke concurrently. Validate
  old local writers/finalizers, reservation callback and cleanup cannot send or
  delete after authority loss. Original claimed compute can complete after API
  RPC timeout and leave a single durable result. No transaction during I/O.
- Real PVS boot-order DB replacement versus LUN admission in both orders;
  direct OVO bypass, CD-ROM ordinary route, protected BDM update/swap and share
  first-mapping-write ordering. Assert actual DB/native mutation counts.
- Persist VIF-deleted/volume-extended while LUN guard active; verify no immediate
  driver/cache/BDM change, no dropped event, eventual single admission after
  release, host-change refusal and duplicate-event coalescing. Unknown events
  remain visible and are not periodic replays.
- Guard direct manager/alternate/PVS/lifecycle-helper callers before effects;
  old service/RPC cannot drop a token. Serialization through real conductor
  with compute SQL disabled; protected result fields never leak in existing4a
  public GET/list/errors or administrator safe output.
- Administrator real cancellation, revoked-with-resources retention, completed-
  receipt reconciliation and honest remote-UNKNOWN refusal; same-key retries,
  stale revision, wrong cell/instance/project/role and no SQL disposal shortcut.

Use current runner/provenance and only affected regressions: volume/interface/
boot-order/share/event/API/manager/driver/Cinder/Neutron, DB/OVO/conductor/version
and existing LUN tests selected by actual changes. No native/hardware readiness
claim. Independent review must assess the wiring map and each hidden cleanup
route, not just count passing new tests. Finish5a only when5a1 AND5a2 pass;
continue the previously accepted5b-h sequence afterward.


## Bounded dependency adapter ruling after source audit

Read task-5a2-adapter-audit.md before native integration. Small Nova-side
invocation-owned compatibility adapters/subclasses at the demonstrated iSCSI,
encryptor and OVS seams are permitted within this task. Do not modify installed
site-packages or neighboring dependency trees, monkeypatch global plugins,
strip synchronization decorators indiscriminately or vendor whole libraries.
Preserve definite-rejection retry and read polling where its completion is
proved; stop ambiguous retries, swallowed errors and destructive cleanup.
The whole helper retains one unresolved grant until every subcall settles.

Bind private-interface support to an explicit validated dependency contract;
actual deployed versions are not established by local imports. Installed audit
versions are evidence for the local implementation only. Unsupported private
interfaces must be detected before protected native work, never silently fall
back through an unsafe path. Coordinate capability/rollout qualification with5c
and preserve unactivated ordinary hosts' existing behavior; do not advertise
LUN support merely because service/RPC version is new. Requirements currently
allow os-brick>=6.10.0, os-vif>=3.1.0 and openstacksdk>=4.4.0, which is broader
than the audited versions. Test isolation from simultaneous unscoped callers
and document the supported dependency set. A concrete seam needing unbounded
library replacement must be escalated before implementation.

## Mandatory shared LUN connector consumer at final closure

Root found a concrete cross-task gap while5a2s qualified installed adapters.
`nova/virt/libvirt/lun_hotplug.py:813-835`, `NativeAdapter.execute_connection`,
currently performs one call into a cached legacy volume driver after the final
before_send guard. That limits Nova wrapper sends, but reaches the same nested
os-brick retries/cleanup/workers. A single wrapper call is not proof of the
required native single-attempt/settlement contract. Existing local core tests
do not close those installed-library seams.

Final5a2 closure must reuse the reviewed package2 iSCSI/FC connector adapters
for actual LUN connect/disconnect. Package2 owns the concrete adapter interface
and must report its remaining LUN consumer; closure owns integration if not
naturally completed inside package2. Keep the existing LUN journal and phase
order, with no fabricated ordinary BDM token or second durable workflow. If
necessary extract only the shared invocation control needed by these two real
consumers: native_call, check_native, sticky uncertainty and worker accounting.
Create it only in the invocation that receives the winning LUN dispatch, never
by reading a DISPATCHED/UNKNOWN row. Preserve owner-context RPC boundaries and
the exact before_send authority check. Normal confirms require all workers and
calls settled; unknown retains the current LUN guard/resources and cannot be
cleared by matching XML or a later successful subcall.

The actual core attach/detach paths must exercise installed selected connectors
with native peers, including lost/partial command response, late worker, hidden
cleanup and strict disconnect refusal. Assert send/cleanup counts and retained
phase authority, not only a mocked driver call count. Keep LUN encryption and
multiattach exclusions, saved identity requirements and same-domain overlap
checks. Dependency incompatibility fails before protected native effects and
is included in target/activation qualification; unactivated ordinary behavior
is unchanged. No native/hardware proof follows from these local tests. This is
a required source integration gap, not a waived runtime-only limitation.
