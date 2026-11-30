# Task5c preparation — target contract and physical identity

PREPARATION ONLY, 2026-11-12; no implementation release. Accepted HEAD observed
as `e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`, with5a2s dirty source owned by its
single implementer. Named methods below are the durable references; line numbers
are navigation hints from this moving workspace, not an accepted storage API.
Only task-5c-brief.md and this file were written. No suites or native actions ran.

Approved [plan](../../../docs/superpowers/plans/2026-11-10-nova-lun-hotplug.md)
and [spec](../../../../../docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md)
remain authoritative. Read task-5-brief.md, task-5-preparation.md and the root
task-5c-storage-identity-notes.md first. Existing topology/coordinator contracts
are implemented; this preparation maps consumers, not a second core audit.

## Source-backed target seams

| Current seam | Required bounded change |
| --- | --- |
| `nova/virt/libvirt/driver.py` capability `supports_lun_hotplug` (~445) | Present predicate is KVM alone and independent of new-attach enable. Preserve independence, add complete contract qualification rather than advertising merely from this flag. |
| `nova/virt/driver.py:capabilities_as_traits` (~1279) | Maps only known standard capability traits. The custom contract trait needs an explicit owned reporting path; do not assume the existing boolean publishes it. |
| `nova/compute/resource_tracker.py:_get_traits` (~1217), `_update_to_placement` (~1268) | Add/remove the exact owned trait on the compute root provider, including stale externally installed copies of that exact name. Preserve all unrelated externally managed custom traits. Wrong child/sibling placement must not satisfy a root requirement. |
| `nova/scheduler/request_filter.py:ALL_REQUEST_FILTERS`, `process_reqspec` (~447); `nova/scheduler/manager.py:select_destinations` (~200) | Filters run before `resources_from_request_spec`, allocation candidates and claims. Add the trusted requirement to `root_required`; scheduler rebuild requests skip this filter path, so rebuilding/direct paths still need explicit consumer guards. |
| `nova/objects/request_spec.py:root_required`, RequestLevelParams | Use the existing request-level set and serialization. Cold/live/offloaded-unshelve producers replace request_level_params from networking: derive/reapply trusted requirements after replacement. Do not store policy in shared flavor extra_specs. |
| `nova/conductor/manager.py:targets_cell`, `_restrict_request_spec_to_cell` (~950) | Resolve InstanceMapping in API context, then fresh topology/admitted intent in the source cell via OVO/conductor. Global scheduler context is not source-cell authority. Named topology absence alone permits unmanaged classification. |
| `nova/conductor/tasks/migrate.py:_execute`, `_set_requested_destination_cell`, `_schedule`, `_reschedule` | Explicit foreign-cell target must reject before `_preallocate_migration`. Managed moves override cross-cell allowance with source-cell restriction. Validate each returned selection and each alternate before `claim_resources`/`prep_resize`; no-allocation-request fallback is not qualification. Guard CrossCellMigrationTask entry independently. |
| `nova/conductor/tasks/live_migrate.py:_execute`, `_check_requested_destination`, `_find_destination`, `_call_livem_checks_on_host` | Current `_execute` moves source allocations before forced target checks; forced path claims destination before checks, whose cell test follows live checks. Qualify explicit destination and cell before these effects. Scheduled candidates and every retry need the same predicate, before bindings/native checks that mutate. |
| `nova/conductor/manager.py:rebuild_instance`, `_allocate_for_evacuate_dest_host` (~1161), `unshelve_instance` (~1004) | Forced evacuation bypasses scheduler and claims directly. Offloaded unshelve restricts cell but still needs complete target qualification; shelved-on-host branch sends start directly and needs current-host compatibility/authority through5e. |
| `nova/compute/rpcapi.py`, `nova/compute/manager.py`, `nova/objects/service.py` | Receiving service/RPC must carry exact authority and preflight contract, with hard old-version refusal; current LUN6.6 source preflight is not destination readiness. Freeze actual numbers only after final5a2 closure. |

For an already known target, compare InstanceMapping/HostMapping cell UUIDs,
target host+node+root provider association and authoritative service before any
allocation rewrite, storage or port operation. A root trait on another node,
a child provider, stale report or manually added trait cannot qualify this host.
Revalidate at receiver against fresh owner/generation/topology revision and exact
destination, under existing lifecycle admission/lock semantics. Sender checks
alone leave a stale-message race. Do not trust use_slave snapshots as authority.

For scheduler-selected targets, the root trait requirement must exist BEFORE
Placement claims. Scheduler's normal select_destinations also claims resources
(`scheduler/manager.py` around461), while cold/live conductors move source
allocations before calling it. The existing selected-target insertion points are
live `_find_destination` immediately after retrieving Selection and BEFORE
`fill_provider_mapping`, PCI request updates and `_call_livem_checks_on_host`
(which binds Neutron ports); cold `_schedule`/`_execute` before `prep_resize`;
and conductor evacuation/unshelve immediately after selection before ARQ or
compute dispatch. These locations can prevent subsequent source/native effects,
but permit a provisional target Placement claim. Live `_find_destination`
already explicitly removes such allocations on failed native checks. They do
NOT prove zero source-allocation effects: transfer happened earlier.

**Controller decision before5c release:** strict zero-source-effects on target
mismatch needs bounded selection staging. The smallest prospective option is a
managed-move candidate-only mode using existing scheduler filtering/weighing
and Selection construction, retaining `allocation_request` and its version but
skipping the claim. Conductor then checks exact cell/provider/service/native
compatibility, transfers source allocation and claims with normal generation
checks; conflicts require fresh qualified selection, not blind effect replay.
This is an integration proposal, not an existing public API. The legacy
`instance_uuids=None` branch (`_schedule` around389, `_legacy_find_hosts` around556)
is not an equivalent ready-made seam: it drops candidate allocation requests
and consumes HostState/group state in memory. Do not silently use that fallback.
Alternatively the controller may explicitly accept provisional destination
claims at the existing insertion point, but it must still resolve the earlier
source transfer if zero source allocation mutations remains the requirement.

Known explicit/forced targets can be checked before allocation transfer without
changing selection. Cross-cell rejection is stricter: derive source-cell
restriction before candidate query and validate known target/mapping or each
candidate before any source/destination allocation mutation, bindings or native
work. Merely rejecting a foreign Selection returned after claim is too late.
No broad scheduler engine is proposed. Tests count source allocation PUTs as
effects, not excuse them because rollback later restored the same values;
record provisional destination claims separately. Alternate host validity must
be checked anew, including targets without allocation_request.

## Destination-native preflight is separate

`NativeAdapter.preflight` (`nova/virt/libvirt/lun_hotplug.py` around592) reads an
existing guest's live/inactive XML, plans hotplug and checks machine support.
Source execution requires the real RUNNING guest. Neither contract works on a
new destination or an offloaded guest, and neither should be weakened.

The new read-only destination entry accepts a protected admitted intent reference
and proposed image/flavor, resolves authoritative topology, verifies current
receiver destination identity and validates native capabilities for saved
canonical machine/controller/device layout. Reuse `pin_image_meta`, strict
topology validation and host native machine capabilities. Validate all preserved
devices, not just managed allocations; empty retained controllers also matter.
Unsupported explicit machine/image/flavor changes must fail before source effects.
No target `_guest()` lookup, no RUNNING requirement, no `_get_guest_config` used
as an effectful readiness probe, early connector call, domain define/start, serial
port allocation or disk preparation. Qualification is rechecked before effects;
a previous response is not a permanent capability ticket. Return safe bounded
compatibility reasons, not connection secrets or arbitrary caller XML acceptance.

## Actual connection and identity seams

| Seam | Evidence and obligation |
| --- | --- |
| `driver._get_guest_config` (~7661), managed loop (~7852) | Loads topology, pins metadata, builds one ManagedGuest with DeferredVolume placeholders. `guest.to_xml()` validates complete frontend before first connect. Then connects, calls `_get_volume_config`, substitutes backend, saves CI. This currently lacks authoritative binding/saved-WWID verification. Add shared validation before backend enters domain config and before unguarded CI save can escape. |
| `driver._get_volume_config` (~2228) | Backend get_config/cache/IOMMU is not physical validation. Avoid recursive calls from a factored identity helper back through whole guest construction. Calling NativeAdapter.disk_config from here would recurse unless explicitly refactored. |
| `driver.pre_live_migration` (~11771, connect loop~11843) | Direct `_connect_volume` loop bypasses regeneration. It also performs instance-directory/disk setup before that loop and plugs VIFs afterwards. Read-only destination preflight belongs before initial destination effects; per-LUN physical verification immediately follows each retained connect and must precede VIF continuation/domain/migration use. |
| `driver._connect_volume` (~2124) | Shared connector/encryptor call with historical rollback.5a2 owns scoped native adapters and final closure into real LUN calls; lifecycle producers must supply their authority. Do not add another connector implementation or call legacy rollback after uncertainty. |
| `lun_hotplug.connection_identity`, `NativeAdapter.disk_config` (~620), `observe_connected` (~553); `nova/privsep/lun_hotplug.py:inspect_device` (~246) | Reusable strict transport normalization, whole-device/partition/dm checks, WWID normalization, authorized paths and backend config checks. Existing saved_wwid is optional for initial attach; regeneration of completed allocations must explicitly require it. |
| `nova/compute/lun_hotplug.py:bdm`, `attachment`, `prepared_ci` (~331–365) | Existing coordinator verifies unique current BDM, volume/instance/attachment and CI identity. Factor narrowly reusable validation if needed; do not instantiate attach coordinator or derive destination authority from a historic operation. |

Required per-managed-LUN sequence:

1. Under admitted lifecycle/migration authority and the same `nova-` external
   UUID-lock ordering, fresh primary-cell BDM/topology and current protected
   Cinder attachment must match instance, volume, BDM UUID, exact attachment,
   device semantics and saved allocation. Validate current connection_info
   identifiers and destination connector mapping against sealed authorized
   protocol/complete target-LUN set. Transport data may differ between hosts;
   authority must explicitly bind the destination mapping, not broaden old
   source authorization opportunistically. Cinder reads stay outside DB txns.
2. Connect once under the reviewed scope with retained worker settlement and
   request identity. Destination attachment differences are permitted only by
   the owning migration producer's explicit source/destination binding. Never
   use a source attachment as target or require global attachment uniqueness
   that incorrectly bans intended migration overlap for the same VM.
3. Inspect the resulting device_path read-only with saved nonempty allocation
   WWID and complete authorized target/LUN set. Cross-check any CI multipath_id;
   disagreement rejects. Reject protocol/target/LUN/volume/attachment drift,
   partitions, LVM/dm-crypt/loop/file and unknown identity. Different target host
   path or subset of currently available authorized multipath paths is allowed
   only when strict existing inspector proves the same whole-device WWID; keep
   the complete authorization for paths which may recover later.
4. Build/substitute backend config once, preserving alias, SCSI tuple, boot
   order, existing PCI/controller addresses and IOMMU. Save actual CI using the
   purpose-specific lifecycle local receipt, not ordinary unrestricted vol.save.
   Final full frontend validation remains; no DeferredVolume enters real XML.
5. Failure after a connect is not no-effect: retain scope/evidence and prohibit
   domain launch/source migration use. UNKNOWN never triggers disconnect,
   attachment delete, power action or retry. Cleanup after a definite mismatch
   belongs to its explicit lifecycle authority and proven loss/absence of domain
   I/O;5c must not fabricate settlement from XML/path absence.

Physical WWID cannot be known on a new host before its authorized connection.
Thus target preflight has zero storage effects; a post-connect identity failure
can have a retained destination connection, but still has zero domain launch and
zero source migration/shutdown. Do not claim the two failure classes have the
same effect boundary. Cold lifecycle orchestration must account for this order
explicitly in5f instead of moving an identity check after stopping the source.

## Minimal dependencies, not another coordinator

| Owner | Required interface consumed by5c |
| --- | --- |
| Reviewed final5a2 | Frozen service/RPC/OVO qualification plus invocation-owned native scopes for actual LUN connect/disconnect; immutable binding/grant, one-use dispatch, sticky unknown, worker settlement, purpose-specific CI receipt. Current storage1.2 work is not final public receiver/rollout closure. No optional-token fallback or unsupported native seam fallback. |
| 5b | Fresh startup ownership decision and authoritative completed topology revision before regeneration; descriptor completion already supplied by5a2. Do not invent a second finish or authorize regeneration from cached absence. |
| 5e local lifecycle | Typed admitted action, image/flavor, current-host binding, task/generation and exact BDM/attachment CI-save authority for start/reboot/rebuild/rescue/unshelve. Existing explicit lifecycle power semantics remain in5e. |
| 5f/5g migration | Exact source+destination host/node/cell, migration/action identity, topology revision, source and destination attachments/authorized mappings, immutable source cleanup references, receiver authority and rollback ownership. Candidate qualification before effects; direct pre_live_migration consumes shared identity check. |
| 5h/Task6 | Masakari→Ironic with etcd generation-bound verified exclusion and existing source-down prerequisites. No lease expiration or boolean supplies fencing/native settlement.5c checks destination compatibility only. |

The call shape and exact version/name remain review decisions, but required
evidence is concrete. Missing producer authority is an integration gap to close,
not permission to permanently reject supported lifecycle or to activate partial
support. Unactivated unmanaged guests retain old paths; once managed, flag-off
must still retain trait, guard, restore, detach and reconciliation behavior.

## Focused success and failure test map after source release

| Test location / proposed case | Observable proof |
| --- | --- |
| `compute/test_resource_tracker.py:TestUpdateComputeNode`, existing `test_existing_node_capabilities_as_traits`; new owned-trait tests | Add qualified root trait; remove only stale owned trait on lost qualification; flag off leaves qualified trait; unrelated CUSTOM traits preserved. Wrong child/sibling/root association is not accepted. |
| `scheduler/test_request_filter.py:TestRequestFilter`; scheduler manager/request-spec tests | Real cell mapping + trusted OVO/intent fixture produces root_required before candidate query/claim. Empty retained-controller topology still requires contract. Two-cell/missing-mapping/DB-error/stale-revision cases fail without fallback. Network parameter replacement and OVO roundtrip preserve requirement; flavor/image unchanged. |
| `conductor/tasks/test_migrate.py:MigrationTaskTestCase`, `test_live_migrate.py:LiveMigrationTaskTestCase`; `conductor/test_conductor.py` rebuild/unshelve cases | Parameterize scheduled/direct/forced/alternate paths and same-cell success. Wrong cell counts zero allocation mutations on either side, source shutdown/migrate, destination connect and port binding. Other target mismatch counts zero source allocation transfer/power/migrate/native/storage effects under the agreed staging contract; count provisional target claims separately and do not claim existing selector avoids them. Rejected alternates are skipped only before effects; no-RP fallback cannot bypass. Cross-cell task direct entry refuses. |
| `compute/test_rpcapi.py`, manager target tests, object service/serialization tests | Compatible receiver receives exact invocation/destination/revision. Old cap hard-refuses before send; no stripped authority; stale delayed message rejected before effect. Domainless destination succeeds with compatible native caps; source preflight still enforces RUNNING/domain rules. |
| `virt/libvirt/test_driver.py` existing `test_managed_guest_*` (~2841–3030) | Extend actual regeneration path: same saved WWID on new path succeeds; wrong/missing WWID/current BDM/attachment/target/LUN rejects before domain creation. One builder call; frontend mismatch has zero connect; valid backend replaces placeholder preserving boot/address/IOMMU; empty controller and flag-off work. |
| `virt/libvirt/test_driver.py` actual pre_live_migration tests plus lifecycle manager peer | Direct connect route runs same validation without relying on later guest build. Wrong identity leaves zero `_live_migration`/domain use and zero source power; compatible new path succeeds. Unknown connector/worker causes no automatic disconnect or later VIF/storage mutation. |
| `virt/libvirt/test_lun_hotplug.py`, `privsep/test_lun_hotplug.py` | Reuse strict transport/WWID fixtures and normalization; complete authorized multipath set vs available subset, mismatched CI multipath_id, protocol/target/LUN and non-whole devices. Caller-supplied path/WWID or broadening connection data never establishes authorization. |
| Existing5a2 DB/scope tests plus lifecycle producer integration | Fresh owner/revision and CI-save receipt; delayed stale source cannot alter target binding; admitted operation retains exclusion across physical validation. No DB transaction at native/Cinder entry. Ordinary unactivated regression succeeds without managed identity policy. |

Run only focused RED/GREEN and affected regressions using the existing
validation/run-unit.py environment after source release, then independent review.
No tests were executed by this preparation. Passing local tests does not prove
Linux/QEMU/os-brick/SAN qualification or deployed Masakari/Ironic HA.

## Genuine unresolved contracts for controller review

1. Final5a2 wire/service/native qualification and local CI-write interface are
   not frozen while storage/native packages and final closure are incomplete.
   Pick no arbitrary new service number or second scope here.
2. Scheduler candidate qualification versus current source-allocation pretransfer
   ordering needs a controller decision with5f/5g: candidate-only mode retaining
   allocation_request, versus explicitly allowed provisional target claims plus
   a solution for earlier source transfer. Current selected-target checks cannot
   promise no claims. Cross-cell rejection remains before all allocations; other
   target mismatch must meet the agreed zero-source-effects boundary, not merely
   eventual rollback.
3.5e–h must supply exact admitted lifecycle/migration bindings and destination
   Cinder mapping/attachment authority. Completed-identity reuse cannot infer it
   from saved frontend topology or a historic attach journal alone.
4. Deployed native capability qualification and generation-bound HA/exclusion
   evidence remain operational acceptance dependencies.5c creates no fencing
   platform and does not reinterpret etcd lease loss as request settlement.
