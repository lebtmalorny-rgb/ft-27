# Task5c bounded interface readiness — 2026-11-13

READ-ONLY READINESS COMPLETE; no Task5c source release. Observed accepted HEAD
`3907da947711f514b7fd375f9e8aba90bad868f7`. Task5b `lun_startup_executor` remains
sole source/test writer. Its new startup source/tests are provisional and are
not treated as accepted interfaces here. Full5c implementation requires root
release after independent5b acceptance.

Read current5c brief FIRST, then existing preparation/storage-identity notes,
5b wire handoff, bounded5b interface/brief and final5a2z report/PVS handoff.
Rebased only named qualification, regeneration and staged-selection seams.
This report is the only file written; it is ignored by Git. No tests, source
edits, index/HEAD/branch/dependency changes, children, native/cloud/power actions,
push or merge. Proposed RED cases below were NOT executed. A generic memory
search yielded no current interface evidence and was not used for decisions.

## Accepted predecessor, with exact corrections to older preparation

- Service71, compute RPC6.7 and InstanceDeviceMutation VERSION/MIN_VERSION1.7,
  fingerprint `1.7-e8998af42a94d2b610ae95e55b40d105`, are accepted final5a2z.
  Independent storage1/2/3, network1, PVS1 remain the concrete families.
- Actual production facade signature is
  `device_mutation_wire.selected(service, attribute)`, not the abbreviated
  one-argument form in the handoff. Its `qualify(compute, context, family,
  version)` checks the persistent gate, exact libvirt driver and installed
  adapters. This is ordinary-family qualification, not the new destination
  layout contract or proof of fencing. `enable_lun_hotplug=False` must retain
  completed-topology restore/detach and qualified-trait reporting.
- `NativeControl()` has only finite native lifetime/worker/uncertainty control.
  `_ConnectionInvocation(execution)` is constructed from a winning actual LUN
  dispatch and captures its immutable owner/native intent; it cannot be built
  from saved topology or borrowed for a lifecycle caller. The scope-consuming
  `storage_adapters.volume_driver(host, scope, connection_info)` is reusable
  after the lifecycle producer supplies its genuine winning scope.
- `Executor.bdm`, `attachment`, `prepared_ci` in compute/lun_hotplug.py now sit
  at417/432/442; their binding predicates are reusable narrowly. They depend
  on attach-operation fields and are not themselves lifecycle admission.
  Preserve the existing atomic descriptor completion, not a second finish.

## Current source seams and required consumer boundary

| Seam at3907da9 | Bounded5c obligation |
|---|---|
| LibvirtDriver capability line445; ComputeDriver.capabilities_as_traits1279 | Current `supports_lun_hotplug` remains only KVM baseline; existing trait map only publishes known capability entries. Introduce one exact Nova-owned complete-contract custom trait, with full qualification rather than treating a boolean or new-attach flag as proof. |
| ResourceTracker._get_traits1217; _update_to_placement1268 | Existing add/remove loop and root-provider update are the owned-trait seam. Explicitly remove a stale owned custom trait on capability loss while preserving unrelated custom traits. Root host/node/provider mapping matters, not a child/sibling's trait. |
| SchedulerManager.select_destinations160 and request_filter.process_reqspec | Filter precedes resources_from_request_spec and Placement candidates. Derive root_required from fresh source-cell topology plus admitted action/revision; map API InstanceMapping first. Named topology absence differs from mapping/DB failure. |
| live_migrate._find_destination request_level_params498; migrate._execute260; conductor.manager1067/1303 | Networking replaces request-level parameters. Reapply trusted root requirement after replacement and preserve through RequestSpec serialization/retry/alternates; no tenant hint or flavor/image mutation. |
| LibvirtDriver._get_guest_config7922, managed loop8110+ | Actual one-ManagedGuest/deferred-placeholder flow validates complete frontend before connect, then calls _connect_volume, _get_volume_config, replacement and unrestricted vol.save. Add authority/binding before connect, physical identity before backend replacement, and exact lifecycle CI receipt instead of unguarded save. Preserve final validation and placeholder exclusion. |
| LibvirtDriver.pre_live_migration12032, direct connect loop12103+ | This direct loop bypasses regeneration. Destination-native preflight must precede directory/disk/console effects, and the shared per-LUN identity check must precede subsequent VIF/migration/domain use. Actual lifecycle producer wiring remains5g. |
| LibvirtDriver._connect_volume2126 | Existing storage scope marks encryption failures incomplete; absent scope uses legacy rollback. A managed lifecycle caller must supply accepted scoped authority, never reach untracked fallback or compensate UNKNOWN. |
| NativeAdapter.preflight594 | Existing method reads a real source domain and plans hotplug. New destination preflight must use saved canonical machine/layout and proposed image/flavor, KVM x86_64 and native controller/device capabilities without _guest(), RUNNING, connect, full effectful guest construction or console allocation. |
| NativeAdapter.observe_connected554, disk_config622; privsep.inspect_device246 | Strict normalization/whole-device primitives exist. Completed allocations must require a nonempty saved WWID explicitly: these primitives intentionally allow discovery for initial attach. Compare complete sealed authorized protocol/target-LUN set before connect, then inspect resulting whole device and CI multipath_id. Avoid recursion through disk_config -> _get_volume_config. |

The same authorized WWID on a changed host path succeeds. Equal path is not
identity. Destination attachment/CI may differ from source only when an admitted
migration explicitly seals those differences. Do not require globally unique
same-VM attachment across intended migration overlap. Cinder reads remain
outside DB transactions; compute uses OVO/conductor, never direct SQL fallback.
Post-connect mismatch retains an actual destination effect while forbidding
domain/migration use. It does not have the zero-storage-effects property of
read-only destination qualification, and cannot trigger blind cleanup/retry.

## Approved candidate-only scheduler route remains the decision

No mechanism question is reopened. The source still has scheduler RPC target4.5;
its select_destinations client falls back4.4/4.3/4.0. The new internal route must
have an explicit capability hard refusal before send; old downgrade behavior
cannot strip candidate-only meaning or relabel an already claimed response.

SchedulerManager._schedule311 attaches allocation_candidates to HostState,
filters/weighs, calls utils.claim_resources around461, updates request-group
provider mappings and calls _consume_selected_host around488. The approved
single-admitted-instance candidate route reuses candidate queries/filtering/
weighing/Selection but branches before claim AND resource/group consumption.
Do not use instance_uuids=None or allocation-candidate failure/rebuild fallback.
Preserve allocation_request, allocation_request_version, mappings and bounded
same-cell alternatives. Ensure transient candidate/filter changes do not leak
into shared HostState/group state; an unclaimed selection is advisory.

_get_alternate_hosts621 can already construct Selection from unclaimed
allocation candidates with the first selected allocation supplied explicitly.
Its naming/docs do not authorize _consume_selected_host. Use single-instance
semantics; do not extend multi-create semantics. The relevant existing fixtures
are SchedulerManagerTestCase.test_selection_alloc_requests_for_alts and
SchedulerManagerAllocationCandidateTestCase's filtered-candidate and
_get_alternate_hosts main-selection allocation tests.

LiveMigrationTask._execute81 transfers source allocations before selection or
forced-host checks. MigrationTask._preallocate_migration136 transfers source
allocations and is called by _execute before _schedule. These remain the real
producer-order boundaries: qualify staged or known direct target before source
transfer and normal destination claim, and recheck every alternate. Missing
allocation_request cannot bypass managed qualification. Require exact cell,
root-provider host/node mapping, receiving support and read-only native layout.
Cross-cell task entry needs its own guard.5f/5g own actual producer ordering and
rollback integration; claim conflicts/capability drift use the admitted action,
not blind replay. Rejected initial target tests count zero allocation writes
on BOTH sides, source shutdown/migration, storage connections and port binding.

## First concrete RED after explicit source release

Start with actual `LibvirtConnTestCase._managed_guest_fixture` and
`_check_managed_guest_volume` in nova/tests/unit/virt/libvirt/test_driver.py,
not a test of a nonexistent proposed helper.

Proposed case: `test_managed_guest_missing_saved_wwid_refuses_before_connect`.
The existing positive fixture constructs a real complete frontend/controller
and LUN allocation with NO wwid, mocks only topology/connector/backend peers,
and actual _get_guest_config returns a usable ManagedGuest and calls vol.save.
Make this absence intentional, invoke that same real path, require
LunHotplugConflict with zero connect, backend construction and CI save. Current
source explicitly goes through connect/backend/save without a WWID predicate,
so this is a concrete behavioral RED, not an absent-symbol RED. Do not treat
this old synthetic Volume fixture as proof of DB/Cinder authority.

Once accepted5b constructor is available, extend with a real admitted
completed-topology startup record, fresh BDM and Cinder attachment peer, saved
nonempty WWID and a sealed complete authorized target/LUN set. Use the actual
_get_guest_config path, accepted winning lifecycle connection scope and native
inspection syscall peer. Wrong device WWID must prevent backend replacement /
CI receipt / domain use; same WWID at a new path must complete one guest build,
one connect and one purpose-specific CI receipt with saved boot/address/IOMMU.
Prove mismatch/UNKNOWN retains scope and has zero disconnect/retry. Missing or
changed binding/authorized mapping fails before connect. Add direct
pre_live_migration consumer proof separately; guest-build coverage alone misses
it. Keep empty retained controller, flag-off and unmanaged controls.

Follow with candidate-only tests on the real scheduler path: assert zero
claim_resources and _consume_selected_host calls, unchanged shared host/group
state, retained mappings/version/alternates and old-RPC refusal. Conductor
known/selected/alternate rejection tests assert the real allocation transfer
and port/source counters before invoking later producer integration.

## Exact root/predecessor handoffs needed before implementation

1. Accepted5b report/commit: name the coherent classify/admit callable and its
   returned token/kind/owner/generation/revision/topology binding, including
   source-cell context, fresh instance host/node and completed topology revision.
   Provide the same-owner completed startup positive fixture and retained-work
   refusal fixture. Do not authorize regeneration from independent list_open
   plus topology reads or cached absence.
2. Accepted5b native/local writer: name the actual startup winning dispatch
   factory passed to the scoped connector, allowed action/phase schema,
   confirmation/UNKNOWN paths and exact purpose-specific CI-save method. Bind
   instance/project/host/node, BDM UUID, volume/attachment, connector/protocol/
   target-LUN authorization and expected old CI/topology revision. A generic
   NativeControl or fixed ordinary execute_device_mutation step is insufficient.
3. Accepted5b source-reference envelope: provide the immutable protected source
   cleanup read/claim/confirm interface and fields before future destination
   ownership changes.5e/f/g/h must produce it and provide source/destination
   bindings, migration/action identity and permitted target mapping differences;
   this remains a later producer dependency, not new cleanup orchestration in5c.
4. Root release must identify final post5b wire/object versions and reserve the
   bounded scheduler candidate-only and receiving-native-preflight version
   changes.71/6.7/1.7 are the accepted base, not a promised version for unfinished
   new startup or target APIs. No arbitrary new version is frozen here.

These are predecessor implementation handoffs, not questions to the user about
mechanisms. Their concrete names are not yet accepted; newly appearing5b files
remain provisional and must be consumed through its final reviewed report.

## Qualification limits carried forward

- Exact accepted setting: `[manila] share_access_nfs_scope=exclusive-host`,
  default `unqualified`, in nova/conf/manila.py. Its declaration binds configured
  my_shared_fs_storage_ip to authoritative cell/compute/host, exclusive principal
  use, serialized mutations and backend terminal acknowledged deny plus exact
  rule disappearance. It is deployment qualification, not a pending request's
  completion or a property inferred from the LUN trait. General shared CephX
  nova final deny remains unqualified; preserve CURRENT/pending exclusions.
- Managed device=lun capacity extension remains held as
  needs_reconciliation/pvs_event_unsupported before native observation/dispatch,
  phases empty. Ordinary disk extension support does not qualify LUN extension;
  Nova refusal cannot undo an external Cinder resize.
- Nested installed FC callback custom BaseException exceeded60s in final5a2z;
  liveness remains inconclusive. Enclosing cancellation, worker counters and
  process-death tests do not prove remote request retirement.
- Masakari -> Ironic with etcd is fixed. Lease/trait/service/version is neither
  fencing nor native/remote settlement.5h/Task6 supply generation-bound verified
  exclusion. No activation or Linux/SAN/HA acceptance follows from these notes.
