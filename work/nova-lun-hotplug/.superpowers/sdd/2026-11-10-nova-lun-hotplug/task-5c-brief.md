# Task5c — target qualification and regenerated LUN identity

## Current source release (2026-11-13)

Task5b is independently accepted in its bounded source scope through
`db5289075e6009fe8449e74a6999f0adadfc8c1e`, after full review and the I1/M1 fix
re-review. This is the exact5c implementation base. Source5b was3907da9..db52890;
service71/RPC6.7 remain, InstanceDeviceMutation VERSION/MIN_VERSION1.8. Four
independent-row-writer backend tests remain explicit runtime qualification gates;
their skips are not passes. All later implementation work remains mandatory.

The newly dispatched5c implementer is now the sole source/test writer for this
entire bounded task. The previous read-only preparation agent was lost in a
server restart; its completed notes are preserved. Consume the saved
`task-5c-interface-notes.md`, `task-5c-preparation.md`,
`task-5c-storage-identity-notes.md` and `task-5c-startup-handoff.md`, plus accepted
`task-5b-report.md` and `task-5b-rereview.md` for the concrete seams. Do not repeat
the broad preparation audit or reopen the approved staged destination decision.
No new user mechanism question is needed.

First prepared RED is the actual `_get_guest_config` consumer accepting a managed
allocation with missing saved WWID before connect/backend/CI save. Rebase that
fixture on accepted5b, including actual Service anchors where admission requires
them. Complete the full trait/request/target/regeneration contract and its
positive consumers, not only refusal guards. Missing-domain startup, mixed
ordinary-volume restoration and same-WWID/new-host-path positives are mandatory
here; actual full lifecycle/migration producer workflows remain5e/f/g/h.

Use actual winning startup/native/CI receipt interfaces. A target lifecycle
scope must come from its real fixed owner/delegation, not a fake ordinary token,
a substituted host or reconstructed DISPATCHED/UNKNOWN phase. Keep one whole-
guest build and strict frontend preservation. Report precise producer handoffs
and the boundary between shared target contracts and later actual source flows.
Capture producers must respect Service -> instance -> journal publication order
and invoke the owning OVO/DB boundary before host/BDM transfer, without an outer
inverted lock. The Service anchor is serialization, not fencing or authority.

Focused RED/GREEN, selected affected scheduler/conductor/libvirt/DB/OVO/RPC
regressions, current cached E/F/W baseline classification, compile/diff checks,
self-review and local commits are authorized. No children, installs/dependency
changes, native/cloud/power/deployment/push/merge, global coordinator or default
activation. Keep reports/logs ignored; no force-tracked internal artifacts.
Write full `task-5c-report.md` with exact commands/results, current versions,
route/interface matrix, downstream obligations and qualification limits. Save
short IN PROGRESS checkpoints to `task-5c-work.md` to survive daemon interruption.
Independent full task review is required before acceptance.

Read the companion preparation, task-5-brief.md, task-5-preparation.md (5c),
task-5c-storage-identity-notes.md and the reviewed final5a2 closure before coding.

**Approved plan:** [Nova LUN hotplug plan](../../../docs/superpowers/plans/2026-11-10-nova-lun-hotplug.md).
**Approved spec:** [LUN hotplug design](../../../../../docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md).

## Deliverable

Qualify each managed guest destination before source effects, and verify each
new managed LUN connection against current authoritative binding, authorized
transport and saved whole-device WWID before domain use. Implement the shared
contracts and their actual target/regeneration consumers; migration/lifecycle
producers in5e–h remain explicit integration dependencies. Do not duplicate
the existing topology planner, coordinator,5a admission or5a2 scoped adapters.

1. Define one exact Nova-owned custom Placement trait for the complete receiving
   contract. Explicitly publish AND remove it on the compute root provider.
   Keep unrelated custom traits. `supports_lun_hotplug` is only a KVM baseline;
   neither it nor the new-attach flag is full contract qualification. Flag-off
   retains restore/detach support and the trait on genuinely qualified hosts.
2. In correct source-cell context, load authoritative topology and admitted
   lifecycle intent through OVO/conductor. Require the trait with
   `request_spec.root_required` before Placement candidates/claims. Preserve it
   after network `request_level_params` replacement and across serialization,
   retries and alternates; never mutate flavor/image or trust a tenant hint.
3. Check exact target cell, root-provider identity/trait, receiving service/RPC
   support and read-only destination-native compatibility for scheduler-selected,
   forced/direct and alternate targets. Move cross-cell refusal before allocation
   transfer, port binding or other effects; guard cross-cell task entry too.
   Do not freeze a new service number before reviewed5a2 closure establishes
   the current wire/object contract. Never downgrade by dropping authority.
4. Add destination-native preflight distinct from source RUNNING/domain checks.
   Validate canonical saved machine, KVM x86_64, controller/device capabilities,
   complete saved layout and proposed image/flavor without requiring a target
   domain, connecting storage, defining a domain or allocating console resources.
   A matching trait/service number does not substitute for this preflight.
5. Reuse focused binding/identity primitives at the real managed regeneration
   loop and direct `pre_live_migration` connect loop. Before connect, current
   protected BDM/attachment/Cinder mapping must match lifecycle authority; after
   connect, inspect the resulting whole device with the saved WWID and complete
   authorized target/LUN set. New host path with same WWID succeeds; path equality
   alone proves nothing. No missing-WWID discovery fallback for completed LUNs.
6. Retain one whole-guest build, deferred placeholders, frontend validation
   before connections, boot/address/IOMMU preservation, exact CI-save authority
   and no escaping placeholder. Keep actual connect/disconnect and workers under
   the reviewed5a2 grant/settlement contract. No implicit cleanup/retry on unknown.

## Boundaries and acceptance

No generic power action, recovery shutdown, new coordinator, fence boolean or
lease inference. Confirmed HA target is Masakari→Ironic with etcd.5h/Task6 provide
generation-bound verified exclusion; destination compatibility does not prove
fencing or settle a native/Cinder request. Completed same-cell HA remains in
scope. Unactivated unmanaged routes retain existing behavior; managed restore
continues with new attach disabled.

- [ ] Trait tests: qualified add; capability loss removes stale owned trait;
  unrelated custom traits survive; flag-off support retained; child/sibling-only
  trait or wrong provider/service mapping never qualifies the target.
- [ ] Request tests: real source-cell lookup, admitted intent/revision binding,
  network parameter overwrite, roundtrip/retry/alternate preservation, no flavor
  mutation; missing mapping/DB failure is not unmanaged absence.
- [ ] Target tests: supported same-cell direct/scheduled/alternate success for
  cold/live/evacuation/unshelve; incompatible/stale trait, old RPC/service, wrong
  cell, machine or owner fails before source migration/shutdown, connection,
  port mutation and allocation transfer. Assert actual call ordering/counters.
- [ ] Identity tests: actual `_get_guest_config` and `pre_live_migration` paths,
  same-WWID changed path success; wrong/missing WWID, BDM/attachment/volume or
  unauthorized protocol/target/LUN fails with zero domain launch/migration use.
  Unknown connect stays retained with zero compensating disconnect/retry.
- [ ] Cover completed topology with empty retained controller, flag-off restore,
  unmanaged regression, one build, deferred replacement and source-independent
  canonical addresses; no source RUNNING check on a domainless destination.
- [ ] After source release only: focused RED/GREEN via existing runner, selected
  scheduler/conductor/libvirt/OVO/service/RPC regressions and independent review.
  Report actual lifecycle producers still missing; unit mocks are not SAN/HA
  acceptance or permission to activate.

Preparation performed no source/test/index/HEAD changes, suites, dependencies,
commits, native/cloud/power actions or child-agent work. Only this brief and its
companion preparation are authored by this task.

## Controller resolution — staged managed destination selection

The approved zero-source-effects boundary is retained. For managed moves with
an automatically selected destination, add a bounded candidate-only internal
scheduler route for ONE admitted instance, reusing existing request filters,
Placement candidate queries, host filtering/weighing and Selection construction.
Return the allocation request/version and bounded same-cell alternatives without
claiming, consuming shared HostState/group state, or transferring source
allocations. Do not use the legacy instance_uuids=None/rebuild fallback. The
normal unmanaged select_destinations contract remains unchanged. An explicit
internal RPC capability check must reject old schedulers rather than stripping
this distinction or interpreting an already claimed response as unclaimed.

Conductor qualifies the candidate cell/root provider/service/native layout before
source allocation transfer and normal destination claim. Known forced/direct
targets qualify before transfer without invoking candidate-only scheduling.
Preserve allocation request/provider mappings and ordinary consumer-generation
checks. A selection is advisory: claim conflict or intervening capability/owner
drift requires the existing admitted lifecycle decision, fresh qualified
selection where no uncertain effect exists, and explicit retained state after
any uncertain mutation. No blind transfer/claim replay or unjournalled cleanup.

The minimal insertion was verified in current SchedulerManager._schedule,
_get_alternate_hosts and select_destinations, LiveMigrationTask._execute and
MigrationTask._preallocate_migration. _get_alternate_hosts can construct Selection
for an unclaimed candidate, but its claimed-host naming does not authorize any
implicit state consumption. Single-instance staging avoids extending multi-create
semantics. Tests must prove zero source and target allocation writes on rejected
initial candidates, preserved group/HostState state, exact mappings/serialization,
old-scheduler rejection, and normal unmanaged scheduling regressions.

5f/5g integrate the actual producer ordering and rollback. A post-connect physical
WWID mismatch can retain a destination connection, but must still precede source
shutdown/migration use; this is distinct from read-only target compatibility.
No source release or activation is implied by this design resolution.

## PVS share qualification handoff to consume

Task5a2p must supply a concrete default-unqualified, administrator-controlled
construction path for the exclusive-host NFS access-principal scope, bound to
authoritative cell/compute identity and configured storage IP. Consume its final
accepted report and exact setting/provenance; do not infer this scope from the
general native capability/Placement trait or from cell-local reference counts.
The setting states a deployment ownership prerequisite, not completion evidence
for any pending Manila or mount effect. Keep pending/UNKNOWN exclusions and exact
acknowledgement checks intact. General cross-cell cephx nova final-deny remains
unqualified without its stronger scope contract. This is a handoff for the
qualification matrix and production construction, not permission for live
deployment or a generic qualification engine.

Accepted PVS4a47365 also holds managed `device=lun` capacity extension before
native observation/dispatch as `needs_reconciliation/pvs_event_unsupported`,
with phases empty and the existing no-effect revoke disposition. Record this
as an explicit v1 qualification limit. Do not infer support from the general
LUN trait or from positive ordinary `device=disk` extension on completed
topology. Nova's event refusal cannot undo a preceding Cinder external resize;
final operator guidance must retain that boundary, without adding an
unauthorized Cinder policy patch or claiming universal QEMU impossibility.

Native qualification evidence from final5a2z: the deliberately injected custom
BaseException inside an installed FC nested callback did not complete within
the60s test bound. Sticky scope uncertainty was observed, but callback liveness
is inconclusive. Completed enclosing-helper cancellation and real subprocess
death tests are distinct and cannot qualify that case. Retain this named
runtime qualification risk; never infer remote-effect retirement from local
worker bookkeeping, lease loss or an enclosing cancellation test.

## Root clarification — ordinary startup/regeneration receipt

The accepted5b startup receipt is deliberately LUN-only: connection_identity /
whole-device WWID and restricted path/multipath CI changes cannot represent all
ordinary encrypted disk paths. There is no further saved ordinary startup writer
waiting in a predecessor.5c owns the bounded fixed ordinary-connect/CI contract
needed for generalized restoration; actual later lifecycle producers consume it.
This is not grounds to postpone ordinary support or narrow it silently.

Reuse accepted5a2s driver_for_attach and _connect_volume/encryption/config helpers
under the genuine winning lifecycle/startup scope. Do not invoke the live disk-
attach body merely to obtain connection info. Keep managed-LUN inspection strict
and separate; no generic vol.save, arbitrary fields or weakening of its validator.
Bind ordinary connection/encryption/local-secret effects and exact atomic CI
writers to current BDM/volume/attachment/owner/generation and sealed purpose.
UNKNOWN retains actual effects without implicit retry/compensation; protected
secret data never enters API/status/errors. Keep complete frontend and one guest
build, including flag-off restore.

The report/TDD matrix must cover the already qualified ordinary disk/CD-ROM,
native LUKS1 and external LUKS2 restoration paths where5a2s supports them. This
does not add unsupported native-LUKS1 swap support. Pin exact new typed fields,
versions and methods in contract tests and report concrete shared-helper gaps to
root rather than inventing a later-producer exemption. No additional user
mechanism decision or approval is required for this bounded integration.

Target-versus-startup CI boundary: same-owner startup may use its exact atomic
current-BDM CI writer. Preparing a destination before handoff must instead keep
destination CI/attachment in its fixed target receipt/plan, leaving the running
source's BDM and original attachment/CI unchanged. Do not substitute instance.host
to reuse startup_confirm for target. Actual target attachment creation and
transfer/BDM rewrite belong to5f/g/h producers, which must consume the real target
receipt. Add explicit before/after source-BDM assertions to target preparation
consumer tests. This preserves staged zero-source-effects and retained original
source cleanup references; it is not a new generic attachment workflow.

## Root continuation decisions recovered after interruption

The actual staged target qualification/connect/config preparation belongs to5c;
the complete image/VIF/console/CPU/live-migration continuation belongs to5g.
Partial preparation must never return as successful full legacy
pre_live_migration and thereby authorize source guest.migrate. Use an explicit
typed stage/result/continuation boundary and hold before the first uncontrolled
legacy effect. A direct managed legacy call without its genuine owner is blocked.
Keep the positive actual connection consumer and record exact continuation
arguments/receipts for5g (and5f/h when shared). No generic ignore_guard or fake
invocation. A bounded ownership-preserving existing network helper is permitted
when needed to complete the5c stage; do not absorb the entire live workflow.

For offloaded unshelve, a narrow source admission is authorized only for
action=unshelve, authoritative vm_state=SHELVED_OFFLOADED, host=None and node=None.
The owner is a genuine conductor; no native effects execute on conductor. Bind
source cell, instance/project, topology and expected task/owner/generation
atomically. None is not unmanaged absence. Do not manufacture hostless compute
authority or substitute the destination host into the source Instance. Target
authority is obtained only through the fixed delegate/claim contract. A source
volume may legitimately have no old attachment; a new target attachment must
come from a protected producer receipt, not arbitrary caller input. Actual
unshelve API/task-state/image/attachment producer integration remains5e, with an
exact handoff. Tests cover positive same-cell offloaded admission and wrong
state/node/role/old-contract/cross-cell refusal. Existing task_state set by an
older producer is not waived: record the required atomic producer transition
for5e. This is the already authorized bounded integration, not a new user choice.

Daemon recovery: latest accepted HEAD remains db52890; substantial uncommitted
5c source/test changes and raw logs survive. Resume these edits, inspect recent
logs newer than task-5c-work.md, and update that checkpoint. Do not redo completed
RED/GREEN or broad preparation. No5c review/acceptance exists yet; full final
affected checks, report, local commit and independent review are still required.
