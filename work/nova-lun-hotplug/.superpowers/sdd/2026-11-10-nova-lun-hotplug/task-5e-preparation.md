# Task5e preparation — exact local lifecycle and delete ownership

PREPARATION ONLY, 2026-11-12. Source anchor is accepted HEAD
`e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`; storage5a2s remains sole source
writer. Function/line references below were checked against `git show HEAD:...`
for lifecycle bodies, avoiding attribution of concurrent storage edits to HEAD.
Initial working-tree storage reads informed dependencies only. No source/tests,
index/HEAD/dependencies changed; no suites, commits or native/cloud/power work.
Only this preparation and task-5e-brief.md are delivered in the ignored SDD dir.

Read task-5-brief/preparation first,5b startup notes and5c brief/preparation.
Approved design lifecycle matrix requires support, not guard-only completion.
This is an implementation preparation, not a repeat of5a admission/native audit.

## Existing mechanism and limits that5e must actually close

Accepted `nova/compute/device_mutation_contract.py` has volume_attach and the
foundation `lifecycle_stop`; current storage writer adds detach separately.
`lifecycle_stop` seals clean_shutdown and a power_off result, but is not wired
into the ordinary API.stop/manager.stop path. At the accepted base:

- `db/main/device_mutation.py:begin` requires nonempty admitted_host, task=None,
  active/stopped states (active for stop); stop writes task='stopping'. `_state`
  recognizes only those narrow states. These are foundation constraints, not
  ready APIs for rebuild/rescue/offloaded guests or arbitrary-state delete.
- `finish` (~712) atomically closes attach/stop; `_locked` (~188) requires live
  instance and exact owner/revision. There is no existing complete managed
  delete/topology-retirement or post-instance-deletion authority method.
- Repository/OVO already provide `begin`, `handoff`, `claim`, `seal`, `dispatch`,
  `confirm`, `mark_unknown`, `apply_local`, `revoke_no_inflight`, `finish`.
  Purpose-specific volume state/metadata local receipts demonstrate the pattern.
  Reuse that pattern, not a public generic Instance.save bypass or raw DB access.
- `guard_instance_write` (~110) uses instance admission barrier and invalidates
  stale unmanaged tokens on actual protected state transitions (including ABA).
  Preserve that compatibility boundary: no fleet-wide new lifecycle prohibition.
- `DeviceMutationScope` supplies native_call/check_native, sticky uncertainty,
  worker accounting and creator-thread receipt handling. Final5a2 must expose
  lifecycle-appropriate finite scope bindings; current attach-specific scope
  cannot simply be instantiated with arbitrary lifecycle grant dictionaries.

New fixed local lifecycle kinds and state validators must implement the existing
Nova task transitions in the same atomic admission transaction. Preserve current
user-visible task semantics; reconcile the foundation stop placeholder with
POWERING_OFF rather than inventing a second parallel state machine. No generic
allow-any-state or values dictionary. Arbitrary task-state delete/hard reboot
can displace only explicitly settled, unowned eligible old tasks; never active
LUN, open managed mutation, unresolved handoff/grant or trusted waiting event.

## Actual producer → receiver → native/write routes

All paths below need admission at the producer and fresh token claim at receiver.
Cited ranges locate accepted source; use symbols after final5a2 shifts lines.

| Lifecycle | Producer and wire | Manager/native work and protected writes |
| --- | --- | --- |
| SOFT reboot | `compute/api.py:3599`, `_soft_reboot:3608` CAS None→REBOOTING; `compute/rpcapi.py:reboot_instance` | `manager.py:4368`, `_reboot_instance:4377`: deletes dangling BDMs before its first save, fetches BDI, pending→started task, driver.reboot, broad catch may suppress failure if VM RUNNING, final unrestricted state/task save. `libvirt/driver.py:4094` calls `_soft_reboot:4120`, which shuts down and launches existing guest; false/exception falls back to `_hard_reboot`. The fallback is an explicit nested effect to account for, not proof the soft attempt settled. |
| HARD reboot | API `_hard_reboot:3621` permits `task_states.ALLOW_REBOOT`, then same RPC | Manager same body plus mount shares. Driver `_hard_reboot:4166` calls destroy(destroy_disks=False), regenerates XML, connects volumes, creates images if needed, `_create_guest_with_network`, builds device_metadata. `bad_volumes_callback` can remove BDMs: a managed LUN mismatch cannot silently become successful boot with the LUN omitted. |
| Stop / force_stop | API `stop:2828`→`force_stop:2813`, POWERING_OFF CAS; RPC.stop_instance (cast or call) | `manager.py:3411`→`_power_off_instance:3123`→driver.power_off:4397→clean shutdown/`_destroy`; then share deactivation/unmount, STOPPED/task=None. Already-off branch admits expected task=None too; cached power is not receiver authority. Do not disconnect/delete the retained LUN merely to stop. |
| Start | API.start:2835, POWERING_ON; RPC.start_instance | Manager.start:3499→`_power_on:3463` obtains network/BDI, mounts shares, driver.power_on:4403→hard reboot. Then ACTIVE/task=None, deletes shelved snapshot/removes metadata, saves. Compatibility must precede mount/destroy; connected identity must precede actual domain use. |
| Local rebuild | API.rebuild:3644 obtains proposed image/flavor, mutates image/instance fields and saves at3809, separately rewrites system_metadata; compute_task→conductor.rebuild_instance:1204→compute RPC.rebuild_instance | Manager.rebuild:3812→claim→`_do_rebuild_instance:4025`→driver.rebuild fallback `_rebuild_default_impl:3714`. Before destroy/spawn, local branch powers off then `detach_block_devices` creates replacement Cinder attachments, detaches old attachment and saves new BDM binding. `_prep_block_device` reconnects; spawn restores frontend. Task transitions REBUILDING→REBUILD_BLOCK_DEVICE_MAPPING→REBUILD_SPAWNING; finish then nested stop restores originally STOPPED state. `evacuate=True` belongs5h and cannot borrow local authority. |
| Rescue | API.rescue:4808 validates rescue image, RESCUING save, RPC.rescue_instance | Manager.rescue:5156 loads rescue image/BDI, powers off, mounts shares, driver.rescue:4573 writes unrescue.xml, creates rescue image, builds XML, destroys/creates guest; finish RESCUED/task=None. Legacy driver rescue sets BDI=None; stable-device rescue preserves original devices and appends rescue disk. Current strict topology alone cannot authorize new rescue device/boot order. |
| Unrescue | API.unrescue:4872, UNRESCUING; RPC.unrescue_instance | Manager.unrescue:5221→driver.unrescue:4704 loads unrescue.xml then destroys current guest and creates directly from saved XML; removes rescue files/LVM/RBD resources; finish ACTIVE/task=None. This bypasses `_get_guest_config` physical checks entirely unless explicitly integrated. |
| Shelve retained on host | API.shelve:4469 saves SHELVING/system_metadata, then creates Glance image for image-backed guests, RPC.shelve_instance | Manager.shelve:7474→`_shelve_instance:7495`: power off, driver.snapshot with task-state callback, records shelved_at/image/host, SHELVED; optionally chains offload immediately. Snapshot and callback need same authority and no release gap before automatic offload. |
| Offload | API.shelve_offload:4508; volume-backed API.shelve dispatches offload directly; configured/periodic paths also enter | Manager.shelve_offload:7559→`_shelve_offload_instance:7580`: power off, Neutron unbind, driver.destroy(destroy_disks=False), `_terminate_volume_connections:6696` creates replacement attachment before deleting old and saves BDM, releases allocations/ARQs, SHELVED_OFFLOADED, then clears host/node via unrestricted save. Persist offload source domain/storage snapshot before any rewrite. |
| Unshelve retained | API.unshelve:4629 writes RequestSpec/UNSHELVING; conductor.unshelve:1004 | SHELVED branch changes task→POWERING_ON and RPC.start_instance. Carries same admitted invocation, original shelved state/image and existing host; not independent start admission while another token owns the VM. |
| Unshelve offloaded | Same API/conductor, source-cell restriction and destination scheduling→RPC.unshelve_instance | Manager.unshelve:7654→`_unshelve_instance:7691`: task=SPAWNING save, `_prep_block_device`, scrub metadata, host claim/network setup, driver.spawn; failure terminates connections, clears host/node and allocations; success removes snapshot, restores metadata, ACTIVE/save. Must qualify domainless target before early prep effects; consumes5c trait/service/native/WWID contract and actual destination authority. |
| VM delete / force-delete | API.delete:2769/force_delete:2808→`_delete:2429`→_do_delete→RPC.terminate_instance | API._delete removes shelved snapshot before unrestricted task save, may confirm resize, decides local deletion from service-up status. Manager.terminate:3369→_delete_instance:3307→_shutdown_instance:3132→driver.destroy:1678 (`_destroy` then `_cleanup`), then Cinder detach/delete attachments, cleanup volumes, DELETED/task=None save, _complete_deletion, instance.destroy. Managed deletion must not inherit cleanup suppression. |
| Soft-delete / restore / reclaim | API.soft_delete:2753→same _delete route; API.restore:2776; RPC.soft_delete/restore; manager periodic reclaim calls _delete_instance | Manager.soft_delete:3554 uses driver.soft_delete or fallback power_off, keeps BDM/topology; restore:3576 uses driver.restore or power_on. Reclaim must acquire real delete authority through5b, not bypass it because queued_for_delete=true. Include positive soft-delete/restore to prevent an alternative delete route dropping managed state. |

Manager wrappers `reverts_task_state`, `_error_out_instance_on_exception`,
`_set_instance_obj_error_state`, conductor error resets and libvirt cleanup
writers can run after exceptions. They cannot clear a managed owner or mark
success from power observation. Guard inside these helpers as well as entry
points; ordinary unrelated observational writes stay possible. Nova task save
without expected_task_state is not a token-aware transition.

## Bounded admission, immutable intent, receipt and finish

1. Perform policy/read-only eligibility as today; resolve fresh authoritative
   managed state in the correct cell. Under `instance_barrier`, atomically
   admit the exact fixed lifecycle kind, normal initial task transition and
   immutable request. Include instance/project, source host/node/cell and
   generation, original VM/task state, requested terminal state, topology
   revision/hash, image/flavor input/digest and exact branch (SOFT/HARD,
   clean_shutdown, reimage_boot_volume, preserve_ephemeral, rescue mode,
   retained/offloaded, normal/force/soft delete). Do not accept arbitrary tenant
   phases/XML/evidence. No external call under DB transaction.
2. Seal only authoritative resource identities: original BDM UUID/volume/
   attachment/CI hash and protected CI, canonical topology including empty
   controllers, effective boot order, original image/system metadata relevant
   to restore, exact Glance snapshot/rescue resources when allocated. New IDs
   become protected confirmed outputs before subsequent binding changes.
   Never serialize secrets/CI/passwords in safe status/errors. Rescue passwords
   retain existing secret handling and do not become public request projections.
3. Read-only5c compatibility checks run under this reservation before first
   effect, including proposed metadata saves, Glance image creation, mounts,
   stop/destroy or Cinder changes. Receiver revalidates exact owner, destination,
   generation/revision, task and topology after claim, with host-shared external
   UUID lock and existing lock order. Existing-domain source hotplug preflight
   is not valid for stopped or offloaded start.
4. Use the existing handoff/claim for API→conductor→compute fixed roles/steps;
   extend the finite role allowlist if final5a2 has not done so. Pass token and
   handoff generation across actual compute_task/conductor/compute RPC. Preserve
   API synchronous/asynchronous behavior. Duplicate claim observes receipt and
   never invokes the native helper again; untracked direct managed calls fail
   before writes. Old-version downgrade that removes authority is forbidden.
5. Seal/dispatch each necessary finite helper once. Prefer one retained helper
   across existing successful nested operations when scoped adapters prove all
   subcalls settled; no broad workflow rewrite. Separate domain-stop receipt
   from storage cleanup when ordering/recovery needs its durable result. Any
   resource creation needed by later phases gets a confirmed protected output.
   Nested callbacks/local writes use purpose-specific receipt methods, sharing
   immutable grant with monotonic local-receipt revision chain, as in5a2.
6. Confirm only after native worker settlement, exact output/source/layout
   verification and committed local receipts. Finish atomically validates final
   receipts, current owner/task, expected topology/bindings and permitted final
   metadata/state; publishes completion and clears only this invocation's task.
   Rebuild's stopped-state restoration and shelve's automatic offload stay inside
   the parent action until final result. No nested independent stop token.
7. DISPATCHED/UNKNOWN or scope poison survives caught errors, RPC loss, timeout,
   restart, force-delete and apparent later success. Retain owner, resources,
   topology and protected refs. A running VM is not proof reboot succeeded; a
   missing domain is not proof a prior remote request settled. Never rebuild a
   runnable scope from a stored grant. Status/receipt recovery and Task6 handle
   disposition; no automatic retry, compensation, disconnect or power action.
   Never-effectful cancellation uses existing revoke_no_inflight CAS; partial
   confirmed work is not cancelled as empty failure.

## Layout and physical identity by operation

All generated domains use saved canonical machine, controller PCI addresses,
managed SCSI tuples/aliases and preserved ordinary device descriptors. The
full prospective frontend is validated before connect. Every new connection
uses5c binding + complete authorized target/LUN set + required saved WWID;
new path/same WWID is valid, wrong WWID is no-domain-use failure. A connection
can already exist after such failure; retain it unless separate settled cleanup
is authorized. Normal current attachment ownership must match, not historical
initial-attach IDs. Local rebuild/offload may legitimately replace attachments
under confirmed lifecycle receipts without changing physical LUN allocation.

- SOFT success verifies all retained live/persistent descriptors. HARD fallback
  and start regenerate the same layout, including empty retained controller and
  ordinary boot-order updates from5a2p. Preserve ordinary sibling disk/encryption
  behavior via scoped adapters; do not apply managed-LUN policy to every disk.
- Rebuild rejects machine, controller, bus or required layout incompatibility
  before image/system_metadata mutation or power. Proposed root/image changes
  are explicitly authorized finite replacement semantics; unchanged LUN/NIC/
  ordinary addresses stay fixed. Root reimage applies only to the existing boot
  volume branch, never imported non-root LUNs. New image acceptance must not
  overwrite saved canonical machine with current defaults.
- Rescue requires a bounded temporary overlay of original complete topology plus
  exact rescue disk/boot choice. Prefer existing stable-device machinery; add
  an internal compatible managed stable mode if image defaults choose legacy
  rescue. Preflight explicit incompatible rescue bus/device/machine before any
  power or rescue-file/image creation. Preserve addresses of original devices;
  reserve a nonconflicting temporary frontend address and preserve original boot
  order for unrescue. Explicit rescue boot change is scoped, not permission to
  weaken generic unchanged-device matching. Retain original digest and overlay
  independently of mutable local unrescue.xml.
- Unrescue must verify protected original layout, current BDM/attachment/WWID and
  source paths before destroy/launch. A local XML file is an input to verify,
  not authority to launch a stale host path. Rebuild backend sources from fresh
  authoritative bindings under the saved original frontend when necessary;
  validate the no-reconnect branch physically too. Remove only this action's
  confirmed rescue resources after successful restoration; UNKNOWN preserves
  them and does not start another restore.
- Shelved topology survives image snapshot/offload. Snapshot covers ordinary
  root semantics, not a new snapshot of imported LUN contents. Offload keeps
  saved source resources and a completed domain-I/O/cleanup receipt before
  clearing host/node; offloaded state is not an absent-topology classification.
  Unshelve may need another same-cell host:5c target checks and source-independent
  layout are mandatory. New host assignment and Cinder destination mapping are
  explicitly admitted; no borrowing stale source cleanup authority.

## Completed-attachment deletion: required order and bypasses

`API._local_delete` currently deallocates network, calls
`_local_cleanup_bdm_volumes` (attachment deletion or legacy terminate/detach,
DOT deletion, exception suppression, BDM.destroy), deletes ARQs/allocations and
instance.destroy based on service-down/offloaded status. This cannot remain the
managed fallback. Hostless/offloaded deletes require retained completed offload
I/O-cessation evidence and no unresolved current/old owner. Down-host delete
requires existing verified exclusion of exact source generation via5h/Task6;
heartbeat or servicegroup-down alone cannot authorize cleanup. If unavailable,
retain pending deletion and safe reason; positively support deletion when
required evidence exists, without invoking recovery fencing/power.

For normal current-host completed topology:

1. Admit before shelved-image deletion, resize confirmation, event clearing,
   task overwrite, network release or domain destruction. Reject active/unknown
   LUN or ordinary mutation even through force-delete and direct destroy. A
   RESIZED instance needs5f's accounted confirm/source-cleanup handoff before
   delete, not the old unrelated confirm RPC bypass.
2. Persist exact current-domain identity/run generation, source bindings and
   protected cleanup snapshot before native removal or BDM changes. Completed
   LUN allocations must still have DOT=false; drift is a conflict before native
   cleanup. No Cinder volume-delete call for these LUNs. Ordinary sibling DOT
   policy stays unchanged but its effects also require accounted cleanup.
3. Under explicit delete authority, stop the exact current domain and confirm
   I/O cessation with correlated native result, actual domain identity/state and
   no unresolved destroy/start worker. Guard against late start/autostart or a
   replaced domain generation; do not recursively destroy a different run merely
   because baseline `_destroy` would retry. Paused/suspended/cached SHUTDOWN,
   XML absence and DB DELETED do not prove cessation. Native exclusion must
   cover the interval through cleanup, not a single earlier observation.
4. Only then clean exact source resources: scoped host disconnect, exact Cinder
   attachment cleanup (no implicit replay), network/share/ARQ/Placement and local
   domain/disk/file cleanup as applicable. Reuse existing normal order where
   safe; each required result is accounted. Driver.destroy currently combines
   `_destroy` and `_cleanup`, so expose/consume the stop receipt at that seam
   before its disconnect loop instead of confirming only after opaque destroy.
5. Do not swallow incomplete managed cleanup. Three concrete baseline traps:
   libvirt `_cleanup:1759` catches disconnect failures when cleanup_instance_disks;
   manager `_shutdown_instance:3132` catches Cinder detach/delete failures;
   `_delete_instance:3307` calls `_cleanup_volumes(...raise_exc=False,detach=False)`
   then unconditionally writes DELETED and destroys DB row. Their managed scoped
   variants must retain unknown/error and forbid final success/BDM removal.
6. Commit final guarded destruction only after all required cleanup receipts.
   Atomically retire topology and instance/BDMs with completion under exact
   owner/revision; ensure no generic instance_destroy guard exception, cascade,
   archive/purge or cleanup finally erases retained LUN journals/mutation records.
   `_complete_deletion` allocation cleanup is an effect before terminal finish,
   not an untracked call after DELETED. Protected history remains independently
   queryable by cell/project/instance/token after instance deletion.
7. A terminal same-key finalization may return its retained receipt after row
   deletion; it must not need a live Instance or authorize another send. Any
   permitted deferred non-I/O cleanup consumes a retained exact source snapshot
   through5b's separate purpose-specific consumer; no resurrection of generic
   `_locked` authority. If required cleanup is unfinished, deletion is not
   complete. Missing snapshot blocks cleanup rather than loading target BDI.

Source cleanup after an owner move (rebuild evacuation, unshelve, migration)
never fetches current destination attachment/CI for source disconnect. Snapshot
must predate handoff; immutable source host/node/generation/action and source
attachment/connector/domain identity travel with cleanup receipt. Missing
historical identity is an explicit gap, not permission to fabricate it from
current BDM.5b consumes this interface;5f/g/h own their transfer producers.

## Focused meaningful tests after source release

Use existing validation/run-unit.py and affected modules; preparation ran no
tests. New cases belong in `nova/tests/unit/compute/test_lun_lifecycle.py` and
`test_lun_delete.py` or existing focused managed-lifecycle files if final5a2/5b
adds them. Actual API/manager/conductor paths and native peers must participate;
mocking out admission or only asserting a helper was called is insufficient.

| Test family | Required positive and negative evidence |
| --- | --- |
| Real admission/order | Parameterize reboot/stop/start/rebuild/rescue/shelve/delete versus LUN and ordinary mutation using independent DB sessions + deterministic barriers. Both orders: winner retains exclusion across paused RPC/native call; loser has zero side effects/task theft. Include first-LUN race during initially unmanaged lifecycle and preserved unrelated unmanaged behavior. Assert no active DB transaction at external peer entry. |
| API early refusal | Incompatible image/flavor/machine/rescue topology has zero image/system_metadata/RequestSpec replacement, Glance create/delete, source power, attachment change and mount. Direct receiver with stale host/revision or altered image intent has zero effects. Old RPC/service cannot strip token. |
| Reboot/start/stop | SOFT success, settled SOFT→HARD fallback, explicit HARD, STOPPED start and stop already-off branch. Real generated XML retains all addresses, aliases, boot order, empty controller and canonical machine; same-WWID changed path passes. Timeout then RUNNING must not clear UNKNOWN; unsettled soft attempt prevents HARD fallback and cleanup. |
| Rebuild | Compatible image success from ACTIVE and STOPPED, root reimage branch, explicit attachment replacement receipt and unchanged LUN WWID. STOPPED result returns to STOPPED inside parent invocation. Wrong-WWID/new binding prevents spawn; invalid new image prevents shutdown. Failure between replacement attachment create/delete/BDM save retains exact resources, no blind old-attachment restoration or automatic replay. |
| Rescue/unrescue | Positive compatible stable overlay, defaults selecting managed stable mode, and original layout roundtrip. Unaffected addresses remain identical; only exact rescue frontend/boot override differs. Tampered unrescue.xml, stale source path, image machine mismatch, conflicting rescue address, current BDM drift and wrong WWID fail before domain launch; late workers/unknown retain rescue resources. |
| Shelve/unshelve | Image-backed retained shelf, immediate offload, volume-backed direct offload, periodic offload, retained-host unshelve and domainless same-cell target unshelve. Same invocation spans task callbacks/handoffs. Snapshot/attachment/host/null transitions are exact. Target incompatible/cross-cell refuses before connection or source effects; UNKNOWN spawn cannot run terminate-connections/clear-host exception cleanup. |
| Delete order/success | Real completed attachment plus ordinary sibling volume: domain I/O stop receipt precedes disconnect; then exact attachment cleanup; then final topology/BDM/instance retirement. LUN volume.delete count=0; ordinary DOT policy preserved. History and terminal receipt remain queryable after instance deletion. No active tx at I/O. |
| Delete failure matrix | Destroy timeout, domain replacement/restart, incomplete native worker, disconnect exception, Cinder delete lost response, allocation/network/share cleanup failure, final DB CAS loss. Assert unfinished outcome retains guard/topology/history/resource refs; no false success through each of three catch/raise_exc=False traps. Retry observes receipt, never duplicate power/storage send. |
| Delete bypasses | API.force_delete with arbitrary task, down-host _local_delete, hostless offloaded delete, terminate direct call, instance.destroy direct call, soft-delete/restore/reclaim, startup partial deletion and running-deleted cleanup. Positive verified-offload/excluded-source route plus negative service-down-only route.5b owns periodic guards;5e tests their actual consumption of lifecycle authority. |
| Moved source and races | Source/target have deliberately different attachment/CI. Retained source cleanup cleans only source once; missing/stale snapshot yields zero target changes. Pause source cleanup while ownership moves; finalizer cannot erase target task/topology/attachment. Delayed callbacks, old owner after host ABA, duplicate RPC and lost finish reply retain exact-generation semantics. |
| Disabled/unmanaged/version | Flag-off permits all completed-topology lifecycle and detach; unresolved guard remains. Unmanaged successful/error cleanup regression unchanged. Real OVO/conductor roundtrip with compute SQL disabled, wrong project/cell/token rejected; serialization/service version/hash updated only for actual changed contracts. |

Affected existing regressions: compute `test_api`, `test_compute`,
`test_compute_mgr`, `test_rpcapi`; conductor `test_conductor` rebuild/unshelve;
libvirt `test_driver` reboot/rescue/destroy/spawn and `test_lun_topology`;
DB/OVO `test_device_mutation` plus LUN journal/topology deletion tests. Confirm
actual module/class names on reviewed base before commands. No full-suite or
hardware acceptance claim follows from focused local green tests.

## Dependencies and genuine unresolved decisions

1. **Final5a2 contract closure:** pin actual service/RPC/OVO versions after the
   sole writer and packages complete. Current attach/storage private adapters
   are not advertised complete lifecycle support. Need fixed lifecycle-capable
   scope, purpose-specific local writes, transport one-attempt behavior, joined
   native worker accounting and real LUN connector integration. Never mint an
   ordinary token to bypass LUN/lifecycle ownership or reopen a stored grant.
2. **Concrete native stop semantics:** libvirt `_destroy` retries destroy when
   domain ID changes; `_soft_reboot` performs shutdown then launch and driver
   reboot catches errors to HARD fallback; destroy wraps storage cleanup.
   Scoped lifecycle variants must retain normal successful semantics while
   preventing resend after ambiguity and cross-generation destroy. Define
   correlated stop/run identity and continuing no-domain-I/O proof for selected
   libvirt/QEMU contract. Cached XML/power alone cannot settle interrupted calls.
   Daemon-external autostart/old executor exclusion is deployed qualification,
   not proven by a local Nova lock. Do not invent fencing or permanent bans.
3. **5b cleanup and5c identity:** agree exact protected source snapshot and
   post-delete read/claim/confirm shape; receiving pure compatibility/physical
   validator and CI-save receipt must exist before5e producer wiring. Current
   unrescue no-regeneration path needs explicit physical validator consumer.
4. **Minimal fixed schema extensions:** define offloaded hostless admission and
   designated destination handoff (existing begin requires host); finite
   conductor role; guarded state/metadata/BDM transitions; delete finish that
   retains terminal evidence after instance removal. Implement in existing
   DB/OVO table/contracts with migrations only if needed. No assumption that
   present finish or cascade automatically supports these cases.
5. **Rescue overlay representation:** select exact temporary device/boot overlay
   using existing stable rescue machinery while preserving base topology. This
   is required positive compatible rescue support, not an optional future path.
   Ensure original authority is not only a mutable unrescue.xml file.
6. **Provider qualification and other effects:** native connector/encryptor,
   Glance snapshot completion, share mount/Manila and Neutron/Placement/ARQ
   mutations reached by these real helpers consume final5a2 scoped contracts;
   unavailable correlated remote settlement remains UNKNOWN. Report a specific
   method/provider/version gap; do not assert all helpers are safe from a
   successful outer return and do not replace them with another orchestrator.
7. **HA boundary:** user HA is Masakari→Ironic and etcd coordination only.
   Local5e never fences. Down-host delete/source cleanup may consume5h/Task6
   generation-bound verified exclusion plus native-request settlement. Neither
   Ironic cached power nor coordinator lease expiry alone proves either fact.

These are reviewable bounded integration decisions. They do not relax the
approved lifecycle support matrix or release source while storage5a2s is active.
