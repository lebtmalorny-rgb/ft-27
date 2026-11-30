# Task6 preparation — bounded recovery and shared uncertainty evidence

Status: PREPARATION ONLY; proposals require controller agreement and fresh
Task4/5 integration review. Inspected committed base
`830d2c7e0119ea909b267cb7e5a644eafa137f79` plus Task4a's evolving read-only
controller/schema/policy/view files. Task4a owns source. This file is the only
write: no source/test edits, suites, dependency installation, children, commits,
remote actions or power operations were performed.

Read Task6 brief first; Task5 preparation's ordinary failure-disposal/fencing
sections, integration notes, Task3d/4 reports, accepted design recovery section
(`docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md:120-155,174` in
the parent workspace), and the targeted contracts below. Source evidence is
not proof of deployed Cinder, libvirt, lock mounts, fencing or Linux hardware.

## Decisions to carry into implementation

1. Ship working same-host cooperative recovery: acquire the same external
   UUID lock, exclude the prior cooperative invocation, atomically retire its
   generation, and continue a validated CONFIRMED prefix / NOT_SENT suffix.
   This is positive exclusion, not heartbeat expiry. The lock must stay held
   through reads, ownership transition and the new execution invocation.
2. Represent executor retirement, native request settlement and observed
   resource outcome separately. An XML match, attachment row, boot epoch,
   receipt or lock has a defined scope; none is a universal fence flag.
3. Keep normal claim/ACTIVE/host/revision/once-send contracts unchanged. Add
   recovery-specific repository/OVO methods and sealed-plan hydration; never
   call normal attach()/detach() as a resume implementation.
4. Recover creates a linked immutable operation and atomically transfers the
   guard. Old phase states/hashes stay unchanged. A new effect implementing
   an explicit recovery plan is not permission to replay an uncertain old
   call; old pending effects must first be excluded/settled.
5. Task5 sparse ordinary records use the same evidence classification, but
   retain their own narrow operation/token schema. Include API-side Cinder
   ownership and queued receiver cancellation; compute retirement alone is
   insufficient for an API worker that can still send. For a fully journaled
   sender with no unresolved dispatch, atomic logical revocation can positively
   exclude further cooperative effects without killing the API process.

## Actual contracts and consequences

| Inspected source | Consequence |
| --- | --- |
| `nova/compute/lun_hotplug.py:157-180,203-254,295-329` | Whole invocation takes host-shared external UUID lock. Claimed operations only return saved status on ordinary delivery. Physical send requires the exact committed dispatch revision, checked again after native reads. |
| `nova/db/main/lun_hotplug.py:122-171,471-480,563-636` | Normal ownership requires live DB instance, same host/project/task/ACTIVE, active topology pointer and exact revision. Claim is once-only generation1; no recovery ownership method exists. Seals cannot change, UNKNOWN cannot reset. |
| `nova/compute/lun_hotplug.py:493-645,799-930` | Normal attach/detach start with fresh initial admission assumptions, planning and resource checks. They do not hydrate a partially completed flow. Calling either again fails or attempts to reinterpret state. |
| `nova/compute/lun_hotplug.py:647-680,792-797` | Attached invariant includes domain/device identity, topology, BDM, full transport identity and exact Cinder attachment/volume/list agreement. Detached invariant includes both disk scopes, host transport, Cinder, BDM and released topology. Reuse constituent strict readers, not an unsafe broad success predicate. |
| `nova/virt/libvirt/lun_hotplug.py:366-442,535-590,722-790` | Current domain reader requires RUNNING and persistent configuration. Missing/error domain is not absence. Device/transport readers distinguish MATCH/ABSENT/MISMATCH/UNKNOWN but explicitly do not prove settlement. Full readiness requires live/config agreement and therefore cannot be the first gate for intentional partial recovery. |
| `nova/db/main/lun_hotplug.py:729-855`; Task3d facade/OVO | Local BDM/topology writes and operation revision commit atomically. Compute uses conductor, never direct SQL. Queued old DB calls can be excluded by generation/revision CAS; this is stronger than attempting to cancel a native request. |
| `nova/compute/lun_hotplug.py:932-970` | Lost create may discover a unique attachment identity, but never confirms it. `fail()` can clear observations, so that mutable dictionary is unsuitable for indispensable durable completion receipts without changing its contract. |
| `nova/objects/lun_hotplug.py:91-118` | Operation1.1 has owner generation and `recovery_of`, but no owner history, independent action receipts, inverse recovery link or protected native result receipt. These require explicit representation and version review. |

Current Task4a GET and public view are saved-state readers with an allowlist.
Do not turn GET into native reconciliation or reuse orphan-history cell scatter
for a mutation. Administrator action must identify one authoritative live
instance/cell and recheck project/instance/operation binding. Existing historical
read after deletion remains available; recovery of a deleted/archived instance
cannot recreate it or infer cell ownership from a partial scatter result.

## Evidence contract: three different answers

Proposed internal evidence is server-produced, stored protected and tied to
operation/token, phase, intent hash, owner host/executor/generation, native
resource identities and observed revision. Public input contains action,
expected_revision, UUID idempotency key and optional recovery target only.
There is no accepted `fenced`, `force`, raw evidence JSON, host path or script.

| Evidence class | Accepted narrow meaning | Does not establish |
| --- | --- | --- |
| `cooperative_lock` | Same source host, same shared mount/inode UUID lock held by recovery, with all participating executors using it. Old cooperative invocation has left its critical section. | Cinder/libvirt/os-brick work already handed off has completed; API workers on other hosts are retired. |
| `db_generation_barrier` | Instance/topology/operation locks plus generation/revision replacement serialize against old conductor writers. A writer committed before the barrier or must reject afterward. | Any physical request that passed a pre-send check before the barrier has been cancelled. |
| `no_inflight_revocation` | Every possible effect requires an atomic durable dispatch grant; all prior grants are truly CONFIRMED and no DISPATCHED/UNKNOWN grant exists. Atomic owner revocation prevents that cooperating sender from acquiring any new grant. | A sender with an outstanding grant or hidden/automatic earlier retry has been retired; merely checking a token immediately before a call is sufficient. |
| `confirmed_phase` | This phase's normal coordinator completed its call and strict postcondition verification under its valid dispatch claim. Its protected result, if needed later, is durable. | Arbitrary out-of-band mutations never occurred or the current invariant still holds. |
| `native_result_receipt` | Exact request/resource/digest has a correlated final completion/cancellation contract from its authoritative executor. | A matching current row by itself is such a receipt. No generic external receipt provider currently exists here. |
| `host_boot_changed` | Under the additional constraints below, old host-local processes/QEMU/native local call execution cannot continue after a different independently observed host kernel boot. | Remote Cinder/SAN work completed, a persistent write succeeded, current domain is safe, or all transport operations settled. |
| `resource_observation` | Exact current per-scope descriptor/WWID/BDM/attachment state, with read errors preserved. | Retirement or absence of a counteracting late effect. |

Internal assessment returns separate `executor_exclusion`, per-phase
`settlement`, and `outcome`; safe reason codes describe missing prerequisites.
Evidence expiry is invalidation of an observation, not permission to steal an
owner. Recheck durable owner/revision after blocking reads, and native host
binding/epoch before dispatch where that proof is relied upon. No DB transaction
spans libvirt, privileged inventory, RPC or Cinder calls.

## Concrete accepted action cases

All mutating cases also require correct policy/key/revision, exact saved
identity, current topology ownership and no unresolved effect outside the
specific local-DB settlement case. They run with the positive exclusion above.

| Starting case | Action and exact permitted work |
| --- | --- |
| All phases CONFIRMED, final finish reply lost/not sent | Reconcile reads the complete corresponding invariant and can close/release exactly this operation. Already-terminal replay returns its saved result without new effects. |
| Partial attach: through `disk_live` CONFIRMED, `disk_config` and `attachment_complete` NOT_SENT | Resume same operation from persistent disk phase, using the exact live disk seal's XML/identity with config scope and the existing attachment; then complete and verify. No second live attach, new BDM, new attachment or reconnect. |
| Same partial attach, administrator chooses attached | Recover creates new immutable linked plan containing only config disk insertion and existing Cinder completion, plus final verification. Source phase map is preserved. |
| Same partial attach, administrator chooses detached | Recover creates new plan to remove the proven live disk, confirm both scopes absent, disconnect existing transport, delete exact attachment/BDM and release allocation. It skips already-absent config disk; keeps controllers. Original attach ends failed with confirmed compensation. |
| Partial detach: `disk_live` CONFIRMED, `disk_config` NOT_SENT, both Cinder and transport still intact | Resume removes config only, then disconnect/delete/release in normal safe order. Alternatively recover attached adds only the missing live disk after exact transport/WWID and persistent disk verification. The prior live detach is already confirmed, so no unresolved old detach can counteract the new attach. |
| Attach controller_live CONFIRMED, controller_config NOT_SENT, disk phases NOT_SENT | Reconcile records partial state only. Resume/recover explicitly adds the same controller in config, retaining its live index/alias/PCI address. Detached recovery may then clean confirmed reserved resources; live controller is retained. |
| Settled partial controller exists only in config and is unused by every disk/device | Recovery may preserve it by explicitly adding its matching live controller, or use the spec's bounded compensation: remove only that newly introduced unused persistent controller. No live controller removal; validate all references and release its reserved topology only with the verified compensation. |
| Target already fully achieved and all old effects settled | Recover may create/complete a linked zero-native-effect plan and atomically resolve history. It must still verify the full invariant and controller policy. |
| Local DB phase DISPATCHED/UNKNOWN, preceding phases CONFIRMED | Recovery's DB barrier serializes old object actions; compare exact sealed result under the same authority. If committed, reconcile confirms the local effect without writing it again. If uncommitted, leave original phase unchanged and use an explicitly new recovery plan for the missing local work; never reset the old phase. |
| Task5 sparse token reserved, no native dispatch; or queued RPC with receiver unclaimed and no earlier unsettled effect | Owner-specific CAS cancellation competes with receiver claim. Losing/delayed receiver rejects a terminal token. Previously confirmed resources require explicit cleanup before release; cancellation is not cleanup. |
| Task5 ordinary API sender at a fully durable CONFIRMED prefix / NOT_SENT suffix, with every effect and subattempt accounted for | Atomically revoke its generation after checking no outstanding dispatch. A new permitted owner may execute only the explicitly planned NOT_SENT work or cleanup. A still-running old API process can observe the token but cannot acquire a send grant. No API host fencing service is required for this case. |
| Task5 receiver/native final receipt committed, API response lost | Show/reconcile reads the exact receipt and can finalize this token once. It cannot release a subsequent admission or rerun the call. |

The local DB case needs no Cinder/libvirt inference: all effectful statements
are in the conductor transaction, and old-generation delivery becomes invalid.
Its barrier and result observation must be implemented together so a queued
write cannot land after a supposedly absent result was inspected. A scalar
revision increment alone is not a named completion receipt: other updates also
consume revisions. Compare the sealed expected BDM/topology outcome or add an
explicit per-phase transactional local receipt if needed for unambiguous audit.

Cases above are implementation acceptance cases, not claims they already work.
Normal `readiness()` cannot admit partial XML: add a recovery-specific pure
snapshot/validator that permits only the selected operation's missing devices
and validates every unrelated saved device/address and every conflict.
The current adapter rejects every controller detach. Persistent-only unused-
controller compensation therefore needs a narrow recovery-only config effect
and sealed precondition, never a general relaxation permitting live unplug.

## Resume hydration and durable outputs

Hydrate original flow/version, immutable plan, UUIDs, aliases, names, addresses,
connector authorization and hashes. Preserve all existing seals exactly.
For an unsealed NOT_SENT phase, derive arguments only from sealed dependencies
and durable verified results; validate them against fresh native observations.
Do not re-run initial planner, pick a new attachment, or reinterpret mutable
image metadata/current arbitrary connection information as original intent.

Two specific gaps prevent a blanket promise for every prefix today:

- `attachment_update` confirms after comparing returned and fresh Cinder CI,
  but persists CI to BDM only in the next `bdm_prepare` phase. A crash at that
  boundary lacks a durable hash/result of the confirmed CI.
- `connect` confirms after deriving CI/device path and first WWID in local
  variables; atomic CI+WWID persistence occurs in `bdm_connected` afterward.
  A crash at that boundary loses the confirmed phase output.

Controller-selected narrow addition: protected append-only `phase_results` keyed by
phase/seal/dispatch owner, committed atomically with confirmation and immutable
afterward. Receipt must bind flow version, phase/seal hash, acknowledged dispatch
revision, owner generation and output hash; no caller may substitute a result
for another grant. Store only outputs actually needed by later phases (protected
CI, verified identity and any native completion reference). Update fail handling
so it cannot erase them. This is not a general workflow event store. Existing
seals and current operation history are not backfilled with guessed receipts.
Old plans lacking necessary results explicitly refuse that resume boundary;
object/flow version compatibility must reject loss of required receipts.
Read-only reconstruction is not the selected substitute for a lost protected
result; never allow a generic "reread current CI" shortcut. Cases after
`bdm_connected` already have durable CI/WWID and are the first minimal positives.

## Narrow host-boot evidence candidate

This is an optional bounded extension, not deployed evidence or a new fencing
service. Capture a native HOST kernel boot identity before any effects, bind
it to the enrolled compute/node identity and owner generation, and store it
protected. Later an authenticated read-only source-host verifier independently
reads the same real host's current kernel boot identity after OPERATOR
maintenance. Caller-supplied boot IDs or cached service data are not accepted.
Candidate Linux source is `/proc/sys/kernel/random/boot_id`, only if access is
proved to refer to the host kernel rather than a supplied/container-masked
file. Host/node binding must survive reboot and must not be inferred only from
a reusable hostname or configured host string. Native identity/provenance,
container mount qualification and the read-only transport remain implementation
and environment qualification work.

A changed, verified host epoch proves retirement of the old host-local
processes/QEMU. For a local libvirt live/config request it can also exclude
that old local execution finishing later, PROVIDED the libvirt endpoint is
actually on that host, old requests are not replayed by a remote queue, and
startup/import/autostart cannot restart an old executor/domain behind the
guard. Fresh strict native XML then answers whether a persistent write applied;
epoch alone never answers that. Preserve startup/lifecycle guard behavior and
qualify native libvirt autostart separately from Nova startup checks. A
container or compute/libvirt process restart is not host reboot/fencing.

This composite can resolve an UNKNOWN old local disk/controller effect without
resending it: retain its UNKNOWN history, observe outcome and create a linked
plan for currently missing/compensating work. If the VM is stopped after
maintenance, recovery must not start it to make the normal adapter succeed.
A scoped stopped-domain reader and detached recovery validator are needed:
prove no old QEMU I/O by the accepted exclusion evidence, read persistent
configuration exactly, inspect host transport, and clean only independently
settled resources. Record complete detached resource/topology invariant before
Task5's separately authorized lifecycle/HA can start a domain. A RUNNING-domain
attached invariant cannot be claimed for a stopped VM.

No boot change settles remote Cinder create/update/complete/delete, backend
export/mapping work, API workers on other hosts, or generic os-brick/initiator
daemon effects. Host boot must not be used as a blanket transport-settlement
certificate; persistent/autologin work and remote protocol effects require
their own exact contract. An unavailable powered-off host needs an independent
qualified current native exclusion provider; this boot-read mechanism cannot
pretend to observe a source it cannot contact.

Existing Masakari `powerops/ironic.py:55-82,133-182` maps exact node name and
polls Ironic power state; TaskFlow `powerops.py:48-71,142-155` uses it before
evacuation and explicitly treats its stored result as historical. `_result`
has no correlated operation/generation/hardware observation receipt. Fresh
HTTP GET can still contain cached Ironic state. Therefore these inputs do not
currently supply the missing cross-host UNKNOWN takeover proof. Do not call
`fence()` from hotplug/recovery or change existing completed-topology HA power
policy. Genuine missing evidence must be raised, not replaced by `forced_down`.

## Remote Cinder and ordinary-device boundaries

Read archive members directly from `cinder-pvs.zip` without extracting or
modifying them. Relevant orderings match Task6 brief:

- `cinder/volume/api.py:2421-2482,2503-2531`: reserve volume, create attachment,
  then save attach mode/CI; same-instance reservation override permits another
  row. Unique current volume/instance match is attribution, not a request token.
- `:2587-2594` and `volume/manager.py:4895-4996`: backend export/initialize,
  attaching/connector row, later volume-attached work, then API CI save. An
  attaching row cannot certify final request completion.
- `api/v3/attachments.py:288-304`: attachment ATTACHED and volume in-use are
  separate saves. Verify both, but matching rows are not by themselves an
  operation-correlated final receipt or proof no duplicate/late work remains.
- `volume/api.py:2682-2702`, `volume/manager.py:5063-5076`: backend termination
  precedes finish_detach; remove_export failure can be suppressed. Attachment
  absence is not direct SAN export-removal proof. Host-device absence and no
  QEMU access remain separate requirements.

Nova `attachment_*_once` sends a single API attempt but adds no native durable
operation ID/settlement lookup. Cinder GET/list exposes resources, not that
missing contract. Lost result with no identity, lost update, or incomplete
complete/delete may therefore remain specifically blocked. Do not invent a
correlated receipt from an HTTP request ID, timestamps, log text or matching
rows unless the actual deployed native contract proves completion and excludes
late resource writes/backend effects. No such reader is currently identified.

Task5 must journal separate ordinary dispatch boundaries (reservation RPC,
API-side Cinder create, compute action; Neutron stages where applicable) with
exact token/owner handoff. Its API-side worker needs positive exclusion for its
own execution authority. The bounded positive cooperative case is
`no_inflight_revocation`, not a new API process-fencing platform. Source compute's
UUID lock/boot epoch says nothing about a still-running nova-api worker elsewhere.
After native dispatch, cancellation/revision revocation alone cannot close the
pre-send-check/physical-call gap. Keep uncertainty and reject first LUN admission
until the named remote effect is resolved. Cancellation and durable final
receipts provide concrete no-SQL ordinary disposal paths now; remote UNKNOWN
requires the same missing evidence as LUN recovery, not a second weaker policy.

Logical revocation has exact prerequisites and interleavings:

1. Every potentially effectful API/receiver/cleanup branch uses the token's
   durable dispatch CAS before its call, validates exact owner/generation and
   consumes the single grant once. BDM deletion in exception cleanup is also
   an effect; current ordinary `_attach_volume` unconditional cleanup cannot
   bypass this contract. Reads alone may remain outside dispatch journaling.
2. Retirement locks the common instance/admission row and record, checks all
   prior phases genuinely CONFIRMED and the rest NOT_SENT/unclaimed, then
   atomically advances owner generation or closes the token. The no-inflight
   check and revocation cannot be separate transactions.
3. Sender dispatch wins first: durable DISPATCHED exists, so retirement refuses
   even if the sender has not physically sent yet. Retirement wins first:
   sender's old-generation dispatch CAS fails before effects. Sender paused
   before dispatch is harmless; sender paused after dispatch remains unknown.
4. Native call returned but confirmation not committed still means DISPATCHED:
   no retirement shortcut. Confirmation committed first permits retirement
   only if the confirmation covers the entire single attempt and its strict
   outcome, including all needed result receipts.
5. Old callbacks/finalizers/duplicate RPCs cannot mutate after revocation; their
   DB writes use the same owner/revision, and every later external effect needs
   a new grant. Cancellation does not silently delete already-created resources.

Audit confirms a hidden-attempt problem in the ordinary Cinder helpers:
`nova/volume/cinder.py:967-970,1018-1021` retries `attachment_update` and
`attachment_delete` up to five times for HTTP500/504. Delete also swallows404
at1027-1030. Ordinary create/update/delete/complete construct the default
`cinderclient` at893/1003/1024/1053; `cinderclient:290-303` uses configured
connect retries and shared-session defaults unless `single_attempt=True`.
Only `_SingleAttemptSession:224-234` explicitly disables connect/status retries,
reauthentication and redirects; the LUN `*_once` methods use it. A successful
later retry cannot certify an earlier timed-out request settled. Exact automatic
client/session behavior depends on deployed versions, but the explicit update/
delete decorator already disproves a one-helper-call/one-native-attempt assumption.

Therefore token-aware ordinary mutations must use equivalent scoped single-
attempt boundaries (reuse reviewed `*_once` attachment methods where their
ordinary semantics fit), while preserving ordinary payload/API behavior.
Audit nested driver/client retry and implicit cleanup paths too. If an actual
retry cannot be eliminated or individually proven settled, keep that phase
uncertain even after a later success; do not commit a misleading CONFIRMED
receipt. Do not change shared session retry policy for unrelated callers.
Task5 must specifically remove the automatic legacy exception cleanup escape
from the journaled route, not merely wrap the existing helper with a receipt.

## Proposed service APIs and atomic boundaries

Names below are proposals, not existing contracts:

```text
admin_action(instance, operation_id, action, expected_revision, key, target?)
inspect_recovery(operation, trusted_native_readers) -> assessment
record_reconciliation(operation_id, expected_revision, action_receipt,
                      trusted_assessment)
claim_resume(operation_id, expected_revision, action_receipt,
             verified_exclusion, expected_owner, new_owner)
create_recovery(operation_id, expected_revision, action_receipt,
                verified_exclusion, settled_effects, immutable_plan, new_owner)
finish_recovery(recovery_id, expected_revision, verified_invariant)
```

Administrator schema rejects arbitrary properties and non-integer/bool
revisions. Separate admin policy for each action; policy/scoped binding before
replay lookup. Action receipt key is scoped to project/instance/original
operation with canonical action/target/expected_revision hash: exact retry
returns its original result even after revision advances, changed payload
conflicts. Atomic receipt reservation chooses one concurrent action winner.
Do not overwrite the original attach/detach idempotency request.

Read-only native assessment produces a protected snapshot with owner/revision
and evidence identity. CAS persistence rejects any intervening revision or
ownership change. An action receipt can be pending without granting dispatch;
a lost action RPC is resolved from the receipt, never by a blind repeat of the
physical coordinator. Reconcile may persist observations while uncertainty
remains, but cannot mark settlement or release ownership from a snapshot alone.

New repository transactions lock instance, topology and operation(s) in one
consistent order. `claim_resume` appends old owner identity, increments
generation/revision, retains original immutable request/phases/seals and active
pointer. `create_recovery` verifies no existing child, creates new ID and plan,
records both link directions/resolution-pending history, and transfers the
active topology pointer atomically. Old calls fail current generation/active
pointer/revision guards. It never clears task_state between owners. Keep old
operation needs_reconciliation while child runs. Completion atomically records
original resolution + child result and releases only the child's guard.

Recovery to detached after failed attach records original failed with confirmed
compensation; recovery attached after failed detach needs an explicit safe
resolution reason, not a successful-detach lie. Old phases remain unchanged,
so current `finish()` (which forbids any old UNKNOWN phase) cannot be reused to
resolve the original by force. Add a recovery-specific finalizer checking the
linked successful child, all old settlement/exclusion evidence and target
invariant. Never add a `force_finish` boolean.

A recovery-only validator may handle a proved stopped/fenced source; normal
`_locked`, executor `check_guard` and normal `finish` stay strict. Exact permitted
offline DB state/task/host transitions must be agreed with Task5 and tested.
Cross-host handoff must validate target capabilities and source exclusion before
changing authoritative host; it is not implemented by simply setting op.host.
All changes use remotable OVO/conductor and explicit version compatibility.
Protected native receipts/plans never enter Task4 tenant view or raw audit logs.

## Required tests after source ownership release

- Positive partial live/config cases above in both directions with actual
  stateful adapter/Cinder peers and real repository/conductor serialization;
  assert exact effect order/count, full invariant and unchanged old seals.
- Reconcile calls no connect/disconnect/rescan/device mutation/Cinder mutation/
  power method, including partial controller, native read-error and missing
  domain cases. All-confirmed finish and terminal replay are real positives.
- Resume hydrate without planner/new UUIDs, every needed result present or
  explicitly rejected; phase outputs survive lost confirmation/worker restart.
- Same lock exclusion with actual independent processes sharing an inode;
  different lock mount is not proof. Late old worker/duplicate object action,
  stale revision, action replay/conflicting key and competing recover requests.
- Local DB phase barrier before/after actual queued writer transaction; old
  writer cannot commit afterward. Uncommitted old UNKNOWN is never reset.
- Boot proof: same epoch, missing pre-effect epoch, container PID/restart,
  foreign host/reused hostname, remote libvirt, old cached Ironic result and
  unguarded autostart reject. Changed qualified host epoch plus exact read
  resolves local effect only; pending Cinder/transport remains guarded.
- Unknown remote create with zero/one/multiple candidates, missing attachment
  identity, attaching row before final CI save, only one completion row saved,
  absent attachment with unsafe host device: no guessed settlement or cleanup.
- Task5 ordinary API sender versus compute sender, queued-unclaimed token
  cancellation, committed receipt/lost reply, native DISPATCHED/no receipt and
  both first-LUN admission races. Exercise each logical-revocation interleaving
  above, including old sender paused immediately before and after dispatch;
  automatic Cinder retry after504 must not produce a falsely settled receipt.
  No arbitrary SQL disposal path.
- Separate admin authorization/cross-project/cross-instance/cell-error cases;
  status/reason/audit serialization contains no CI, CHAP, connector, raw native
  exception, boot identifiers or protected plan data.

## Controller decisions / genuine missing evidence

1. Controller selected protected append-only phase results atomically committed
   with confirmation, strict hydration/old-plan refusal and focused lost-result
   tests. Preserve existing phase order and no replay; implement only after
   source release. Minimal after-bdm_connected partial cases need no guessing.
2. Agree the host-native boot reader/binding and startup/autostart qualification
   if shipping the maintenance composite. This closes local execution gaps
   only; no runtime/hardware claim follows from a unit test.
3. No source currently provides correlated final Cinder/native backend
   settlement or independently verified unavailable-host fencing evidence.
   Ship explicit blocked reasons and the concrete positive cases; ask for the
   actual supported native provider/contract for these remaining scenarios.
   Do not silently build a new fencing platform or claim full UNKNOWN recovery.
4. Task5 sparse ordinary API ownership and non-SQL disposition must ship with
   its admission feature, including honest remote UNKNOWN behavior. Agree its
   single-attempt dispatch/confirmation and logical-revocation contract, plus
   the stopped-source recovery/lifecycle handoff together; neither task may
   assume the other already supplies it.

These are preparation decisions, not permission to drop required lifecycle or
recovery scope. Completed-topology same-cell HA retains existing operational
fencing prerequisites; unresolved storage outcome may block a particular HA
attempt as the accepted design explicitly allows. Implementation, independent
review, failure-injection evidence and actual native qualification remain.


## User-confirmed target fencing integration

On2026-11-12 the user answered the pending context question with **Masakari →
Ironic**. Use the supplied Masakari/Ironic sources as the target HA integration;
do not ask this mechanism question again. The answer does not establish an
actual correlated fence operation/result or qualify cached node power_state,
and does not authorize any power or remote service action. Existing completed-
topology HA keeps its operational fencing prerequisite. For UNKNOWN ownership
transfer, determine what the real integration can prove about source executor/
I/O exclusion, independently from pending Cinder/backend settlement. No generic
fenced=True or TaskFlow dictionary may waive those proofs.

User additionally confirmed **etcd as coordinator**. The supplied Masakari
PowerOps implementation has `masakari/powerops/coordination.py` with Tooz
etcd3gw, distributed+linearizable characteristic requirements and a lock-owner
comparison. Use that concrete ecosystem when designing HA coordination; it
cannot replace durable Nova admission/receipts or prove settlement of an
already dispatched Cinder/libvirt request. Coordination ownership, source-host
I/O fencing and remote storage outcome remain separate. No further mechanism
question is pending. Existing source code is read-only input, not deployed
version/endpoint/runtime evidence.

## Packaged administrator client handoff

Task4b supplies `tools/lun-hotplug-client` with normal Keystone authentication,
stable idempotency keys, strict endpoint/operation-header validation and safe
operation polling. Task6 should expose its accepted reconcile/resume/recover
actions through that existing packaged client, including expected_revision and
explicit recovery target, rather than leaving the operator with SQL edits or a
second ad-hoc authentication script. Preserve unknown accepted-outcome reporting,
single logical request identity and admin API authorization; do not add client
force/fenced booleans or expose protected CI/plans/evidence. Repeated action and
linked child-operation response handling need focused HTTP-double tests against
the final server contract. Rebuild the final wheel/source package in Task7;
the intermediate Task4b wheel is not the final recovery client.
