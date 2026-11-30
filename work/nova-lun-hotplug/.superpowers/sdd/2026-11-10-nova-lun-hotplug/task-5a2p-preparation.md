# Task5a2p — bounded package4 consumer/dependency preparation

Status: PREPARATION ONLY, 2026-11-12; base and read-only HEAD confirmation
`e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`. Source package2 is owned by another
executor; package3 NIC preparation already exists. This agent writes only this
file and task-5a2p-brief.md in the ignored SDD directory. No source/test/index/
HEAD edits, suites, dependency changes, native/cloud/power actions, commits or
children. Source locations describe this base; adopt reviewed package2/3
interfaces on release, not a concurrent writer's unreviewed intermediate code.

Read task-5a2 brief/preparation/adapter audit first and reused their inventory.
Inspected only package4 consumers and reached completion seams, installed SDK/
os-brick/privsep source, and the existing Cinder archive producer. No supplied
Manila/Neutron server archive was identified by the controller's filename
inventory. A bounded official-document/source lookup below resolves upstream
Manila semantics without claiming PVS/deployed equivalence. This preparation
is not implementation release or runtime validation.

## 1. Common foundation to reuse, and exact extensions

`compute/device_mutation.py:_AttachInvocation` now has original `_thread` state
lock, native-thread-safe snapshot/poison/worker accounting and creator-native-
thread-only RPCful methods. `worker()` must be registered before dispatch to an
actual native thread; poll/save/confirm must be marshalled back, not invoked by
that worker. Helpers run outside state/RPC locks. Keep this reviewed I1 fix.
Existing scope is volume-attach-specific, not a generic available share/event
scope. Package2/3 own its finite generalization; package4 consumes it.

`db/main/device_mutation.py:instance_barrier` increments the real instance
`device_admission_generation` using CAS; `_locked` verifies owner/revision,
state and active LUN; `_no_inflight` rejects DISPATCHED/UNKNOWN. Existing
`begin` accepts ACTIVE/STOPPED ordinary requests only; `_state` repeats that
constraint. `FLOWS` at this base has volume_attach/lifecycle_stop only.
`apply_local` cannot write while a helper is inflight: add specific in-grant
writers through repository→OVO→conductor→DB, not an ignore flag or generic save.
Keep existing immutable-grant/exact-local-receipt chain; whole-helper partial
receipts never permit resumption by a replacement invocation.

Freeze new typed variants against reviewed producers:

| Variant | Minimal sealed request / result |
| --- | --- |
| `boot_order_replace` | Request version, ordered list of exact `(device_type, device_id)`, including empty; instance/project/host and owner belong to token. Local receipt binds expected old order digest, attached-device identity precondition, saved row identities/order and `pending_power_cycle` from authoritative allowed VM state. |
| `share_allow` | Request mapping UUID/share UUID, tag, protocol, exact export identity, host, expected mapping absent; access type/target/level and preexisting-rule provenance sealed before helper. Result exact rule ID, created/reused branch, active completion observation and mapping INACTIVE receipt. No access_key in ordinary result/log. |
| `share_deny` | Exact mapping UUID/share UUID/expected status+identity; host access principal, exact rule ID or qualified initially absent branch; shared-user decision captured under existing share serialization. Result `rule_retained_in_use`, `rule_revoked`, or qualified `rule_already_absent`, with local mapping removal receipt. Never generic success after 202. |
| lifecycle share mount/unmount | Fixed child helper input under existing lifecycle authority: mapping/share/instance, protocol, normalized export identity, derived mountpoint, reference identity and mount-manager generation. Result `reference_added`, `reference_removed_shared_mount_retained`, or `last_reference_unmounted`; exact native settlement and reference delta are required. This is not a new public share hotplug flow. |
| `event_vif_deleted` | Event envelope plus exact VIF/port UUID, MAC, bound host, native frontend/source identity, cached network/VIF row preimage, PCI/request/Placement provenance consumed from NIC producer. Result strict applicable live/config removal, cleanup outcome and exact cache/VIF/device-metadata/PCI delta. |
| `event_volume_extended` | Event envelope plus volume/BDM UUID, attachment ID (nullable only named legacy branch), connection fingerprint, backend/device identity, prior and target bytes/GiB, running/config-only and encryption semantics. Result observed transport/effective guest sizes, exact source binding, no frontend-address change, BDM size receipt. |

Names are proposed internal variants, not already implemented methods. Every
result is a fixed validated schema; no arbitrary table/field/operation names,
raw XML, credential or caller-crafted completion flag. Secret connection data
stays only in already protected storage, if needed; fingerprints alone cannot
replace actual input needed by a live helper. No public response additions.

## 2. PVS boot order: concrete writer and preflight map

`server_boot_order.py:update` (2.106) enforces policy, calls
`API.set_instance_boot_order`, and returns boot_order/pending_power_cycle.
API `5660–5755` validates device type, unique ID, membership from BDM/VIF/image,
separate-kernel restriction and host capability for nonempty order. Empty list
resets defaults. `InstanceBootDeviceList.replace` creates row UUIDs and calls
`db.instance_boot_device_set`; `.destroy` calls delete_all. DB `4915–4970`
set locks the Instance but never checks device owner; delete_all does not even
use that row lock. No other production replace/destroy caller was found in the
bounded symbol search. Direct OVO/DB entrypoints still need backstops.

Use admission + local guarded replacement. Pre-admission reads remain allowed,
but attached identities/host/state are rechecked under ownership before commit;
port or volume detach between validation and replacement must not leave an
accepted stale order. Native/RPC/Neutron reads do not occur inside DB transaction.
Token grant/result and exact row replacement commit atomically. A replay returns
saved row identities/result; it must not generate new UUIDs and pretend it is a
new replacement. Reset/delete_all must join the same barrier and authorization.
Legacy direct writer on a protected/activated host has no implicit authority;
permitted pre-contract ordinary behavior retains existing API contract.

For ACTIVE, pending_power_cycle remains true even though no current domain XML
is changed. STOPPED returns false as existing behavior. This package does not
apply the order or power-cycle a guest. Boot order is not in current descriptor
shape: do not update current XML topology merely to match a future boot policy.
Later lifecycle native configuration applies the stored order under its token;
keep tests for driver `_apply_instance_boot_order` and missing-device behavior.

## 3. Shares: first write, actual success and transport/completion

### Controller and DB escape

`server_shares.py:create` reads instance/traits/Manila share, builds mapping,
then `_try_create_share_mapping` calls `.create()` BEFORE compute API allow.
Delete changes status to DETACHING and `.save()` BEFORE API deny. Admission in
`compute.API.allow_share/deny_share` alone cannot cover either effect. Move the
begin + typed first write into a service helper invoked by controller before
these writes; direct compute/helper entrypoints must require/reuse that token.
Preserve 201 create/200 delete and manager cast, existing policy and cell target.

`objects/share_mapping.py`: create delegates to save; save is remotable generic
upsert; delete uses `(instance_uuid, share_id)`; activate/deactivate also save.
`db/main/api.py:5075–5116` has no instance barrier and update creates if absent.
Typed token writers must enforce exact mapping UUID/old state and never recreate
a concurrently removed mapping. Backstop old save/delete entrypoints, including
activate_all/deactivate_all in lifecycle routes. Observational instance error
updates do not release the owner or prove a helper settled.

Create is STOPPED only; delete allows STOPPED or ERROR. Extend only share_deny's
state contract in both admission and receiver validation. Existing generic
ACTIVE/STOPPED checks would silently break supported error-state detach.

### Actual success is access policy, not a live filesystem attach

Manager `allow_share:4652` chooses access (`NFS`: configured storage IP;
`CEPHFS`: cephx `nova`), checks current access, creates if absent, polls
`has_access`, then sets mapping INACTIVE. Existing polling looks up only by
type/target, not returned access ID or requested level. Preserve reuse of a
compatible existing rule, but pin ID/level and stop on replacement/error.
Returned create ID is currently discarded; capture it in the scoped helper.

`deny_share:4800` queries every cell-local mapping of the share, retains access
if still used, otherwise calls deny, then deletes mapping immediately. Share-
not-found/access-not-found is caught and mapping deleted. Exact preexisting
absence can be a successful no-send branch only when no pending/unknown work
exists and identity is checked. It cannot settle a prior timed-out mutation.
The current usage check is cell-local and process share lock is not a global
cross-cell proof; do not broaden permission to revoke a shared access principal.
Preserve valid existing shared-user semantics and explicitly qualify host/
principal scope before asserting a last-user deny, especially cephx `nova`.
A distributed global reference system is not authorized by this package.

Allow/deny never call mount/umount or driver attach filesystem. Actual mounts
are reached through manager `_mount_all_shares`/`_umount_all_shares` in resume,
start/shutdown/reboot/rebuild paths (`1334,3129–3130,3471–3475,4450–4459,5188`).
Those need owning lifecycle authority at helper boundary; package4 must not mint
an ordinary event/share owner to bypass Task5b lifecycle scope.

### Owned SDK request and asynchronous completion

Local `share/manila.py` requests API2.82. Allow calls admin
`create_access_rule(..., lock_visibility=True, lock_deletion=True,
lock_reason='Lock by nova')`; deny finds the rule by tuple then invokes
`delete_access_rule(id, share_id, unrestrict=True)` and accepts only HTTP202.
Installed SDK4.4.1 `_proxy.py:797–840` returns a create resource or delete
Response; deletion defaults ignore_missing=True and can return None on404.
`share_access_rule.py:_action/delete` POSTs the deny action; no wait is built in.
`Proxy.request` defaults connect_retries=1 even if constructor policy differed.

Use a fresh owned proxy/session facade at its actual request seam (both user
read and admin mutation identities where reached); no shared-session mutation.
Scoped mutation options: connect/status retries0, allow_reauth=False,
redirect=False. Preserve exact payload/microversion and request context. For
denial use explicit ignore_missing=False and deliberate status classification.
Read polling must skip SDK cache, preserve errors, follow exact access ID and
validate share/principal/level. It must not adopt a replacement tuple match.

Official API documents queued_to_apply/applying/active/error and queued_to_deny/
denying; active denotes successful application. [Manila API reference](https://docs.openstack.org/api-ref/shared-file-system/?expanded=list-share-access-rules-detail).
Pinned [Manila20.0.0 share API](https://raw.githubusercontent.com/openstack/manila/20.0.0/manila/share/api.py)
creates the rule then sends update_access RPC; deny queues per-instance denial
and sends RPC. [20.0.0 access helper](https://raw.githubusercontent.com/openstack/manila/20.0.0/manila/share/access.py)
calls the driver, processes returned statuses, then advances applying rules or
deletes per-instance deny mappings; exceptions persist error. Migration
read-only handling and legacy-driver fallback also exist. These sources establish
asynchrony, not deployed PVS/backend qualification or global deletion semantics.

Bounded completion rule: acknowledged exact create → poll that rule active;
acknowledged exact deny → poll qualified final removal of that exact rule,
including relevant share-instance sync/error state and absence semantics of the
qualified server/backend. HTTP202 is merely accepted work. Before claiming the
upstream deny path qualified, inspect its global access-record deletion/aggregate
state implementation and selected backend completion guarantee. The bounded
lookup retrieved access.py; the attempted DB-source follow-up could not resolve
its host, so that global-record detail is NOT claimed verified here. No supplied
PVS server source exists in this task inventory. Preserve this qualification
boundary; do not invent a terminal `deleted` state or a fake success peer.

If acknowledged work is still queued/denying, retain the helper and poll read-only
within its lifetime. If wait times out, record incomplete/UNKNOWN; periodic may
observe but cannot resume the helper, resend deny, or remove local mapping.
Create reply lost (possibly no ID), error after partial backend work, and deny
reply lost cannot be retired by tuple matching/404 or a later unrelated success.
Existing normal success stays implementable for qualified exact rule semantics;
this is not reason to refuse every share or every managed guest.

## 4. Mount worker and local cleanup: exact reached code

Driver `_get_share_driver_manager` creates an NFS or CephFS filesystem volume
driver. Connection uses export/share_id, with ephemeral Ceph credentials.
`volume/fs.py:connect_volume` → `mount.mount` → shared `_HostMountState.mount`;
disconnect → `mount.umount`. `_HostMountStateManager` is singleton with state
generation/use_count; per-mountpoint lock protects attachment references
`(vol_name, instance_uuid)`. Retain this coordination instead of constructing
isolated mount managers that forget other users.

`mount.py:mount` ensures directory, calls privsep mount, suppresses process error
if `ismount` becomes true, and adds reference. `umount` removes reference BEFORE
native removal; when last user, `_real_umount` logs process errors, probes mount,
and possibly rmdir. Its return can be false (no users) even if failed umount
left the mount active. Native `privsep/fs.py:umount` retries3. These are concrete
false-completion/cleanup seams, not speculative async behavior.

Scoped adapter needs exact mount-table source/fstype/target verification, single
mutating attempt, strict errors and reference result, preserving normal shared-
mount no-op behavior. `ismount` alone could recognize a different export; do not
mark exact requested mount complete on that evidence. Do not remove the final
reference or directory after uncertain mount/umount. If a local reference
transition precedes native effect, retain it explicitly inside helper result/
uncertainty so a later caller cannot interpret it as completed release.

Installed `oslo_privsep/daemon.py:_process_cmd` executes a native future then
replies in callback; `comm.Future.result` timeout returns PrivsepTimeout without
canceling remote command. A normal result after command completion is usable;
caller timeout/socket loss is not cancellation. Explicit scope worker accounting
covers Nova workers; privsep daemon work needs its own acknowledged outcome.
Local join or fresh mount observation cannot by itself retire an unknown daemon
request. No lazy OVO/RPC in native state-lock blocks; marshal local receipts to
owner thread. No mounted-Ceph secret in logs/protected result projections.

## 5. Durable trusted event envelope and acknowledgment

`server_external_events.py:create` policy-checks trusted event API, reads
instance mappings/cells, constructs name/status/tag, and marks response code200
before invoking compute API. `InstanceExternalEvent1.5` has no stable event UUID;
key is name+tag. Public schema is not a source of trusted flow/phase/host data.
VIF-deleted tag is not in current TAG_REQUIRED; scoped admission must require an
exact valid port ID rather than enqueueing an unbounded all-port operation.
Preserve other event types and existing public semantics.

Cinder archive evidence: `/Users/dmitry/Desktop/cinder/cinder-pvs.zip`, member
`cinder-pvs/cinder/compute/nova.py:142–145,216–227` emits only name/server_uuid/
volume_id tag for volume-extended (API2.51). No event ID, target size, attachment
or source compute host is provided. Do not call request_id/global_request_id an
upstream operation identity. Neutron server source is absent; Nova's accepted
shape itself cannot supply a native stable ID for this event today.

API `external_instance_event:6167` obtains relevant hosts, including migration
source/destination and potentially both cells, records extension action and
casts to each host (`rpcapi:1555`). Persisting only at compute would leave an
HTTP-success→lost-cast gap and could run the event on both migration copies.
For these two device events, persist in authoritative instance cell before HTTP
success, bind one observed source cell/host/node/compute identity, then send a
wake-up referencing saved row/token. Existing nondevice event fanout stays as
is. Direct manager entrypoints must enqueue before acknowledgment too; raw
untracked dispatch must not bypass the activated contract. Notification failure
after durable enqueue is recoverable through existing periodic framework, not
native replay. Do not require a new broker/service/version advertisement here.

Recommended minimum persistence reuses InstanceDeviceMutation with a strict
`waiting` status (display WAITING), nullable owner, fixed event request, empty
phases and retained closed_at. Add enqueue/admit OVO/repository methods. Event
request envelope contains version, event_type, resource_id, source identity
(kind plus optional native ID), source cell/host/node/compute ID, source binding
preimage when available, event-generation UUID and received status. A distinct
new UUID is sufficient as local generation; it is not forged upstream identity.
Only internal trusted factory constructs envelope; server-side reads set owner
and source. Failed/in-progress input status must not claim native completion.

Enqueue takes instance barrier but tolerates active LUN/ordinary work, writes
no cache/BDM/native effects, and grants no execution right. Coalesce under that
same transaction only equivalent still-open generation/type/resource/source.
New receipt after terminal row creates a new generation. For a waiting extension
without target size, re-observe current Cinder size at admission. Once a helper
is sealed/dispatched, target is immutable: if a new notification indicates a
larger size, create successor WAITING. If equivalence cannot be established,
retain a successor rather than swallowing the later event. Never revise running
request hash or let duplicate enqueue alter its owner/revision authority.

Admit atomically revalidates source host/cell and resource binding, excludes
active LUN/conflicting admitted token, assigns exact owner/generation and seals
fixed event flow before any effect. Reuse DB barrier/claim, not boolean guard.
Fresh remote reads happen outside DB transaction; their exact binding/preimage
must still match at guarded local/native boundary. Missing or replaced BDM/VIF
is a specific no-effect/stale outcome, not authorization to operate a new device.

Explicit integration points: `_open` currently sees every unclosed row and LUN
admission rejects it; queued event may therefore block a later LUN, but enqueue
must not revoke the already active LUN or prevent its own finish. `admit` must
exclude its own waiting row and respect other admitted conflicts; it cannot
call generic begin and collide with itself. `_state` needs fixed event semantics,
not unrestricted states. Existing `guard_instance_write`/`_invalidate` must
invalidate waiting source on actual host/lifecycle transitions, including host
A→B→A, or the same hostname can revive stale work. The general admission counter
changes for unrelated operations and is NOT by itself a stable host epoch.
Use retained invalidation on the waiting row; never silently rewrite host.

Periodic scans WAITING only for admission, and reads receipts for admitted/
DISPATCHED/UNKNOWN. It never reconstructs live scope from stored grant, resends
native work, or substitutes current host for saved source. Stale/unknown events
remain visible for closure/Task6; saved row is the acknowledgment boundary.
No etcd delivery queue, fence token or new coordinator belongs in this package.

## 6. VIF-deleted and volume-extended actual completion consumers

VIF manager `11643` gets cached VIF, logs leaked allocations, deletes cache entry,
then driver.detach_interface; NotImplementedError and NovaException are swallowed.
Preserve original exact VIF/cache/PCI/Placement provenance BEFORE removal. Reuse
package3's strict native removal/source matching and local metadata writers with
a named external-deletion branch. Neutron already removed the port: no synthetic
unbind/delete and no claim that its404 proves native detachment. Native removal
must precede host unplug/resource release and cache/VIF metadata finalization.
A target absent from cache does not prove absent from domain; bounded strict
native inspection plus known mapping provenance decides no-op vs reconciliation.
Do not duplicate ordinary NIC detach API flow or inherit blind finally-unplug.

Existing driver detach modifies instance.device_metadata and guest metadata;
package3 owns narrow writer/strict libvirt set_metadata result. Exact VIF source
validation is more than MAC matching: frontend descriptor excludes source/tap;
reuse real VNIC config/source/PCI mapping match and applicable live/config
absence. Event must preserve unrelated NICs and controllers. Existing event
allocation-leak log is not an implementation of safe cleanup; use NIC producer's
exact known allocation release branch or retain explicitly uncertain resources.

Volume manager `11697` reads exact BDM, Cinder size and CI, then saves volume_size
BEFORE supports_extend check/driver. Move this save after confirmed helper via
exact BDM/attachment/previous-size writer. Preserve event action notifications;
a logged missing BDM/CI should become explicit saved no-effect/blocked reason,
not a fabricated successful native extension.

`driver.extend_volume:3034` invokes selected connector, rejects None, skips on-1,
then running/paused guest blockResize; stopped guest skips live resize. Device
selection uses CI device_path or first disk whose serial matches volume_id.
Scoped path must validate exact source+target+BDM binding and uniqueness, not
first matching serial or arbitrary path. Strict native reads are required;
relaxed guest.get_all_disks swallowing errors cannot certify completion.
`Guest.BlockDevice.resize` calls blockResize with BYTES once; successful return
plus exact applicable size/source verification is required, not XML address
comparison alone. Do not treat a lost reply as safe retry.

NFS/net extend return requested size because backend already resized; preserve
these success paths. iSCSI/FC extend invoke connector.extend_volume → linuxscsi.
Installed os-brick6.11.1 `linuxscsi.py:681–742` validates all paths, rescans each,
reads sizes and optionally calls async multipath reconfigure + resize. Its
`multipath_resize_map:652` retries output containing timeout; a single executor
attempt option alone does not stop that outer ambiguous loop. Reuse package2's
owned connector/executor and add this specific extension seam: preserve safe
read checks and actual normal success, prohibit uncertain resend/cleanup.
This is reached volume-extension accounting, not a separate multipath project.

Encryption: native LUKSv1 subtracts measured payload-offset before QEMU resize;
external LuksEncryptor.extend_volume calls cryptsetup resize then get_device_size.
Plain CryptsetupEncryptor has NotImplementedError. Preserve exact supported
native/external semantics and stop before effect for unqualified branches.
Record requested backend bytes and verified effective guest bytes separately.
`new_size == -1` is an explicit backend skip, not proof of requested size; resolve
the selected driver's no-op/verification contract before reporting success.
Managed LUN has distinct scsi-lun/SG_IO semantics; no evidence here establishes
that ordinary blockResize satisfies them. Retain explicit unsupported preflight
for that target only, with durable event disposition, while supported ordinary
disk extension on managed topology remains positive acceptance.

## 7. Topology preflight, completion and unresolved handoffs

Current `lun_topology._identity` supports disk/interface/controllers/etc, not
filesystem. `_snapshot` skips unaddressed unknown devices but rejects addressed
unknown identity. Driver `_guest_add_virtiofs_for_share:13573` creates filesystem
mount/passthrough/virtiofs source_dir and tag target; future libvirt address
assignment is real frontend layout. Do not call it represented merely because
an unaddressed candidate was skipped. Share policy mapping does not itself
change XML; topology preflight must distinguish that from future lifecycle
filesystem configuration. Reject demonstrated incompatible layout before mapping
or Manila effects; keep valid mapping/policy success and unmanaged ordinary
shares. If managed filesystem representation is required by supported lifecycle,
coordinate a bounded filesystem identity/shape/address contract with Task5b,
including unchanged sibling devices, rather than universally refusing shares.

Boot and size changes may have unchanged frontend descriptor; require no false
revision/delta. VIF removal uses reviewed exact managed removal delta, preserving
all unaffected addresses/controllers. Unmanaged target completion must not use
whole-instance before-plus-one equality that invalidates unrelated simultaneous
ordinary work. Public native-result consumers remain internal until final5a2.

Remaining handoff gaps, not new user mechanism questions:

1. Reviewed package3 exact external-deleted-port result/provenance and atomic
   cache/VIF/device-metadata/PCI/Placement writes; reuse without second NIC stack.
2. Reviewed package2 extension-capable scoped connector/encryptor and exact
   target/size verifier; specific linuxscsi resize timeout loop remains reached.
3. Manila server/backend qualification including global rule-removal/read
   semantics and shared access-principal ownership across actual user set; local
   SDK and pinned upstream helper do not prove PVS deployment behavior.
4. Lifecycle-owned mount worker/refcount/status writers and optional managed
   virtiofs frontend descriptor representation. Do not implement power flows
   here or invent authority for unreviewed lifecycle callers.
5. Event WAITING integration with existing `_open`, invalidation, service gate
   and public acknowledgment. Package4 supplies bounded internal semantics;
   final5a2 supplies actual advertised dispatch/rollout coverage.

## 8. Implementer test map and review evidence

Use current .venv/validation/run-unit.py provenance only after release. This
preparation ran no suites. Existing relevant tests: controller
`test_server_boot_order`, `test_server_shares`, `test_server_external_events`;
objects `test_instance_boot_device`, `test_share_mapping`; DB boot cases in
`test_api:7889–7957`; manager `test_compute_mgr:2483–3448` share allow/deny,
`5643–5697` deleted-VIF and `5856–5923` extension; driver
`test_driver:10891–11316` extension and `22855–22936` boot config; filesystem
`volume/test_mount`, NFS/CephFS driver tests; `test_manila`; existing mutation
DB/OVO/conductor/managed descriptor suites. Extend real helper paths, not an
empty fake helper wrapped in a receipt.

Required deterministic cases:

- Actual boot replace/reset/delete_all and direct OVO/DB callers against first
  LUN in BOTH admission orders, separate committed DB sessions. Losing path
  changes zero boot rows; valid completed managed topology succeeds with correct
  pending_power_cycle and no libvirt/power call. Replay keeps saved UUIDs.
- Real share controller first-create/DETACHING write vs LUN both orders; direct
  upsert/delete and ERROR-state deny; positive existing-rule reuse, new exact
  rule active, shared-user access retained and acknowledged deny fully settled.
  Actual HTTP transport peer must expose queued/applying/denying/error and count
  single sends; 202 alone must never delete mapping/confirm. Replaced rule ID,
  cached read, create-lost-ID and deny-lost-response stay held with zero cleanup.
- Actual host mount manager + fake privsep peer: NFS/CephFS normal completion,
  correct export and shared reference, last-user successful umount, failed
  umount with mount still active, timeout while daemon worker later runs,
  directory cleanup suppression. Concurrent unscoped caller policy unchanged.
- Persist event while LUN active: commit visible before API acknowledgment and
  after simulated cast loss/restart; no immediate native/cache/BDM effects.
  Release then admit exactly once; active helper blocks first LUN, reverse
  order defers event. Same-open coalesce, after-terminal new generation, larger
  size during admitted extension becomes successor. Host change and host ABA
  refuse old-source effect; wrong cell/source or replacement BDM/VIF fails.
- VIF event uses real package3 removal/local writer with strict native peer;
  successful removal before cleanup, preserved siblings, cache already missing,
  native read error/timeout, deleted port not proof, old exception-swallow path
  cannot mark complete. Exact allocations known vs missing provenance differ.
- Volume event uses real storage/driver helper with BDM DB: running/stopped,
  NFS/net plus supported iSCSI/FC and native/external encrypted success; effective
  size offset, wrong native source, duplicate serial, unsupported target/no-op,
  connector timeout loop and lost blockResize reply. BDM size unchanged on
  unconfirmed outcome; no cleanup/retry after unknown.
- Scope tests use original native workers and explicit owner marshal; off-owner
  RPCful methods reject before repository calls, poisoned late success cannot
  confirm. Real conductor serialization with compute SQL disabled; no transaction
  across HTTP/native/RPC; no unsafe field leakage in existing public outputs.

Review actual losing writes/send counts, stable owner/revision/receipts and
retained resources, not test quantity. No proof of deployment, hardware import,
Manila backend settlement outside the qualified contract, public RPC activation
or later Task5/Task6 completion follows from these local peers.
