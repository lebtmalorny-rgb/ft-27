# Task5a2n — source-backed NIC/fixed-IP preparation

Status: PREPARATION ONLY, 2026-11-12. Read-only source inspection at HEAD
`d84cb72a54626d92affae1e593faaee9d20100b5`; common native-thread/USB fix is owned
by another writer and provisional. Storage package2 precedes this package.
Only this document and `task-5a2n-brief.md` were written. No implementation,
suites, dependency mutations, commits, index/HEAD changes or native/remote/cloud
actions. This follows the existing SDD delegation; controller owns release and
review. Paths/line numbers below refer to this checkout and can shift after the
reviewed predecessor. Existing adapter audit is reused, not repeated.

## Producer and transport inventory

| Entry and source | Current contract and first boundary |
| --- | --- |
| `api/openstack/compute/attach_interfaces.py:150-211`, create | Policy/shape validation; calls API and returns `show` using returned VIF ID. Preserve synchronous success payload, existing rejection rules and tag/IP semantics. |
| Same file:213-240, delete | Policy + API dispatch; HTTP202. It does not wait for compute detach. |
| `api/openstack/compute/multinic.py:29-75` | Deprecated from2.44; actions only2.1–2.43, HTTP202. Add takes network ID, remove takes address. They are still actual supported producers in that range. |
| `compute/api.py:5500-5566`, interface attach/detach | Existing instance lock/state checks, VNIC restrictions/version checks, action recording. Port read with admin context is validation, not resource reservation. Begin before dispatch reaches an allocation; do not remove existing accelerator/remote-managed/vDPA guards. |
| `compute/api.py:4736-4746`, add/remove fixed IP | Instance-lock check then RPC; no current token or resource receipt. |
| `compute/rpcapi.py:568-584,679-684,1175-1181` | Add-IP cast, attach call returning VIF, detach cast, remove-IP cast; all use current `_ver(..., '5.0')`. A new private fixed-step route must preserve these call-vs-cast choices, never silently pass optional authority to an old receiver. |
| `compute/manager.py:8842-8854,8983-8991` | Per-instance-and-port local lock only; distinct ports do not exclude each other or LUN layout work. Token admission plus managed host-shared UUID layout lock must supply that protection. |
| `compute/manager.py:7144-7186` | Fixed-IP notification→network helper→inject→updated_at save→notification. `7801-7807` calls driver's injection; libvirt implementation at13161 is `pass`. |

No API resource mutation is needed before compute for these four routes. A
single API→compute ownership handoff and one retained helper phase per route is
sufficient. Read-only resolved input collection occurs under the claimed owner;
created-port ID naturally appears only after the send. Bound schemas must not
pretend it existed earlier. Private package tests may exercise the real producer
body and deterministic delayed dispatch; actual advertised RPC receiver/version
closure is package5, not evidence supplied by such peers.

## Compute, resource and local-state effects

| Source / actual call | Effect and required treatment |
| --- | --- |
| `manager._attach_interface:8856-8980` | Validates driver, builds NetworkRequest/PCI requests, computes resource requests; Placement allocation precedes PCI claim, Neutron allocation, driver attach, PCI allocation and instance.save. Preserve successful ordering and attach return. |
| `_allocate_port_resource_for_instance:8722-8824` | Picks Placement candidate in current compute-node tree; add allocation; fills PCI request provider mapping. Failure mapping a PCI provider automatically removes allocated resources. Bind exact consumer, provider quantities/mappings and request IDs; stop this cleanup after uncertainty. |
| `_claim_pci_device_for_interface_attach:8686-8720` | RT claim then appends claimed device to Instance. Current helper assumes at most one device per interface request; do not broaden cardinality by accident. PCI claim failure causes Placement cleanup in `_attach_interface`. |
| `resource_tracker.py:2058-2093`; `pci/manager.py:101-110,335-386` | Claim, allocate and free mutate shared in-memory tracker and call tracker.save; save loops all dirty PciDevices. `Instance._save_pci_devices:713` intentionally does nothing. A scoped Instance.save wrapper alone cannot account for these durable writes. Preserve RT semaphore and unrelated tracker devices; exact per-request writer/receipt must own only target PCI changes. |
| `objects/instance.py:706-717,1267-1275` | PCI requests serialize to instance_extra; remove mutates the instance request/device collections. The latter is not the DB PCI-device release. Avoid replacing another concurrent unmanaged port's request list with stale whole-instance state. |
| `manager._detach_interface:8993-9059` | Refresh cache; find exact port VIF; resolve matching PCI request/device; native detach; deallocate network/PCI/Placement; instance.save. Preserve exact condemned VIF/provenance before destructive work. |
| `_deallocate_port_for_instance:8661-8684` | Network errors can be swallowed by default; success unclaims PCI and removes request, then releases Placement. Token path must be strict. |
| `_deallocate_port_resource_for_instance:8626-8659` | Removes passed per-port resources and rethrows errors. Do not recalculate from later cache or subtract twice after ambiguous PUT. |
| `scheduler/client/report.py:1698-1781,1789+` | Add/remove are GET→arithmetic→PUT, with generation-conflict retry. Definite conflict may retry; lost PUT cannot be repeated or compensated based on a reread. |

## Neutron helpers, cache and cleanup escapes

| Source / seam | Observed behavior / scoped integration |
| --- | --- |
| `network/neutron.py:1187-1304`, allocate_for_instance | Creates both user and admin clients; validates ports/networks/security groups, adds allocation profile for precreated resource-request ports, creates ports, updates/binds ports and refreshes full info cache; filters returned info to this invocation. Keep both clients scoped. |
| `_create_port_minimal:491-555`, `_create_ports_for_instance` | Create with device_id/network/requested IP/security groups; created port with resource request is rejected and deleted; binding failure deletes as well. Successful created identity must not be lost into exception cleanup. Unknown create ID remains unknown. Preserve existing auto-created-QoS rejection; known completed allocations need explicit guarded cleanup if offered. |
| `_update_ports_for_instance:1306-1428` | Admin update/binding, VirtualInterface.create with `MAC/portUUID` storage convention, then tenant DNS update; on exception unbinds old ports, deletes created ports and destroys created VIFs. Guard each local write and suppress uncertainty cleanup; do not confuse VIF-address serialization with wire/native MAC. |
| `_unbind_ports:640-730` | Read failure can invent empty profile/network; update failure is logged then DNS reset proceeds. Profile may delete Cyborg ARQ before update. Fail closed on incomplete read/mutation for token path. Existing attach eligibility excludes accelerator-direct ports, but sealed non-accelerator provenance must rule out hidden ARQ effects or bind/qualify that actual seam; no unaccounted Cyborg mutation. |
| `_delete_ports:1845+`, deallocate_port_for_instance:1898-1988 | Reads admin port allocation before deletion; preexisting IDs from cache choose unbind, others delete; destroys VIF and deletes NIC metadata; derives resource quantities/profile, then refreshes cache. If port is absent it logs possibly leaked allocations. Missing port does not prove an older mutation settled, nor recover exact lost allocation quantities. |
| `_delete_nic_metadata:1990-2003` | Mutates `instance.device_metadata.devices` and calls instance.save independently of manager's final save. Must use exact local receipt writer. |
| `update_instance_cache_with_nw_info:104-143`, `refresh_cache:146-172`, `get_instance_nw_info:2047-2054` | Actual InfoCache.save under refresh-cache lock, including apparently read-oriented method and decorated mutation result. Distinguish `_get_instance_nw_info` building/refreshing in-memory information from persistence. Preserve observational cache refresh policy but route this operation's saves through scoped writer; cache is never authority for native settlement. |
| `objects/virtual_interface.py:97-125`, `instance_info_cache.py:75+` | Remotable VIF create/save/destroy and cache update are independent DB writers. A manager-only decorator does not supply same-grant atomic receipt. Guard direct bypasses for activated protected routes; do not convert ordinary read/cache observations into a new hotplug invocation. |
| add_fixed_ip_to_instance:2139-2172 | Loops ports and subnets; appends a subnet request to the observed mutable fixed-IP list and catches all update exceptions before trying again. Scoped path freezes a copied exact request per candidate, advances only after definite no-effect rejection, stops on ambiguity; complete success refreshes cache. |
| remove_fixed_ip_from_instance:2174-2204 | Selects first matching port, replaces fixed_ips; logs any update failure then returns fresh info. Strict token path cannot confirm a refresh after failed mutation. Preserve first-match behavior and existing not-found semantics. |

## Native and dependency scope (reuse existing audit)

`virt/libvirt/driver.py:3099-3150` plugs VIF, constructs config, attaches native
device in config plus live for running/paused, builds/saves metadata and writes
guest metadata. Attach libvirt exception unplugs. Metadata build/save exception
calls detach under `save_and_reraise_exception(reraise=False)`; final metadata
error only logs. All three are scope escape/suppressed-failure seams.

`driver.py:3152-3191` detaches through `_detach_with_retry`, catches DeviceNotFound
and unconditionally unplugs in finally; metadata error again only logs. Reuse
storage/common single-send removal/wait primitive where applicable; validate
NIC-specific matching and both XML scopes. `guest.py:425-450` catches parse/
domain errors and returns an empty device list: this is not strict absence proof.
`guest.detach_device:452+` calls detachDeviceFlags once; asynchronous completion
still requires strict observation and no unresolved send. Native absence alone
cannot retire unknown Neutron/OVS/privsep work.

`driver._build_device_metadata:13096+` reads cache, VIF rows, BDMs and shares,
then parses native interfaces/disks/hostdevs. Thus VIF/cache persistence may be
needed before final driver metadata build. Strictly account guest.set_metadata,
even though it is not part of the frontend descriptor delta.

The existing adapter audit supplies the bounded seam rationale and locally
inspected versions: os-vif4.1.0, python-neutronclient11.4.1, keystoneauth1 5.10.0,
openstacksdk4.4.1, oslo.concurrency7.1.0. It inspected bundled OVS/ovsdbapp
implementations without naming their distribution versions. This preparation
does NOT add a new installed-version qualification claim. At implementation,
record those transitive versions plus selected plugin/backend/private signatures
and verify narrowly against the already named seams; do not label the whole
requirements range or actual deployment qualified.

- Neutron client retries0 plus per-request connect/status retries0,
  allow_reauth=False, redirect=False for BOTH client identities; never mutate
  shared session defaults. Preserve auth/endpoint/global request-ID semantics.
- Placement options at actual Proxy request/PUT seam (Proxy defaults can
  override constructor settings); preserve definitive generation-conflict retry.
- Invocation-owned os-vif plugin/backend rather than cached shared instance.
  `vif.py:707-739,825-857` attempts os-vif conversion then falls back; preserve
  actual dispatch and supported fallback success.
- OVS strict transaction/command errors in native and vsctl backends. Native
  queued transaction timeout retains work ownership; ambiguous TRY_AGAIN must
  not resubmit. Keep same selected backend/commands. Worker scope cannot be
  dropped when caller stops waiting, and local join alone is not remote proof.
- LinuxBridge and actual legacy ib_hostdev/hw_veb/macvtap/midonet/iovisor/tap
  privsep/executor seams retain partial outcomes; inspected fallback catches
  must propagate scope poison even if legacy API logs them. Documented no-op
  plug/unplug branches remain no-op. No blanket protocol ban or copied library.

## Minimal common extensions and source-resolved decisions

Current `compute/device_mutation.py` dispatches only volume attach and reserves
BDM through private manager entry. Provisional scope uses original `_thread`
state lock and creator-native-thread guard for RPCful methods, with cooperative
RPC serialization. Snapshot/poison/worker accounting are native-thread safe;
new adapters explicitly marshal RPCful work to owner. This is a consumer of
the pending fix, not authority to change that writer's scope now.

`device_mutation_contract.FLOWS`, `request`, `handoff`, `validate_intent/result`
need four typed network flows. `local_chain` is deliberately one volume-specific
`bdm_connected` checkpoint today; `db/main/device_mutation.finish` has only
volume/lifecycle branches. Existing interface descriptor helper is not an
implemented interface flow or atomic finish. Extend through repository→OVO→
conductor→targeted DB writer, using the existing ownership/barrier rules.

Proposed minimum local checkpoints, to freeze with the implementation (finite
typed variants, not caller-controlled table/field names):

| Checkpoint | Purpose and exact boundaries |
| --- | --- |
| `interface_pci_claimed` (optional) | Exact target PCI device(s), request and expected old status/owner/node→claimed status and request identity before Neutron binding needs PCI data. Keep RT lock/order and publish in-memory state consistently with committed receipt. Do not flush every unrelated dirty tracker device under this token. |
| `interface_bound` | Exact VIF row create with tag/MAC/port and this invocation's cache/request delta after successful Neutron bind; sufficient for normal driver metadata build. Merge/revalidate latest cache under its existing lock rather than stale whole-cache replacement. Optional PCI claim identity is linked. |
| `interface_attached` | After native success: exact NIC metadata update and claimed→allocated PCI transition; final cache/request state validation. Atomically bind only permitted fields and existing receipt hashes. |
| `interface_detached` | After verified native removal and successful host/Neutron/Placement cleanup: exact VIF removal, NIC metadata/cache/request delta, target PCI release. If source dependencies require earlier local release, retain a separate typed checkpoint at that actual seam, not a generic early free. |
| `fixed_ip_cache_updated` | One exact target-port fixed-IP cache delta after acknowledged Neutron result; preserve unrelated cache entries. updated_at remains observational; no arbitrary Instance.save authority. |

These checkpoints exist only within one live helper grant; partial receipts do
not create resumable private substeps or authorize a new helper. Exact replay
reads the existing receipt. If a prerequisite response is lost the whole helper
remains uncertain; a saved PCI/cache row cannot prove remote completion.

Ruling: fixed-IP adds do not need new per-candidate durable phases — existing
safe rejection-based candidate search stays inside one retained grant, with an
explicit attempt latch. Cost if misclassified: a hidden retry can apply more
than one IP; therefore test definite rejection separately from timeout/lost reply.

Ruling: do not fabricate a libvirt injection effect — current driver method is
empty. Managed fixed-IP finish verifies no descriptor change; no topology revision
increment is needed for an unchanged descriptor. An eventual other driver must
qualify its real injection operation before using that result kind.

Ruling: reuse current descriptor parser, but do not mistake it for exact native
network binding validation. `device_mutation.interface_attach:182-194` matches
MAC and delta; `lun_topology._shape:61+` excludes interface source/runtime tap.
Add binding validation for selected native config/source, without persisting
raw XML. Add exact removal/no-change variants and atomic managed finish. Common
parser rejects standalone hostdev identity (`lun_topology._identity:24-49`),
while metadata builder supports it. Qualify actual VNIC→config shape; add a
bounded hostdev descriptor when necessary for an admitted managed path. Existing
managed topology limits remain explicit and unmanaged ordinary PCI success
must not be silently disabled by requiring managed-LUN descriptor support.

Ruling: unmanaged completion uses exact target verification without committing
managed topology or invalidating a concurrent unmanaged token's unrelated NIC
addition. The current `_addition` requires a complete before-plus-one snapshot;
using it unchanged as a global unmanaged completion predicate can falsely reject
two valid same-instance operations. Keep that strict preimage for managed delta
finish, use a bounded target-specific unmanaged result, and test both tokens
settle before first-LUN admission can succeed. This also prevents managed parser
machine/device limitations from silently disabling ordinary unmanaged support.

Ruling: successful scoped ordinary helpers remain supported; private dependency
version mismatch blocks qualification before effects, not all ordinary NICs.
No deployment-wide claim follows from local deterministic mocks. Final closure
must audit direct helpers, external VIF-deleted events (package4), lifecycle PCI/
VIF consumers (later Task5) and public receiver coverage before activation.

## Concrete test map for later implementation

| Acceptance | Existing source tests / necessary extension |
| --- | --- |
| Call/cast and payload | `tests/unit/compute/test_rpcapi.py`, `api/openstack/compute/test_attach_interfaces.py`, `test_multinic.py`; assert public timing/body unchanged and private delayed peer remains explicitly unadvertised. |
| Ordinary success and failures | `compute/test_compute.py:10847+` interface attach/PCI/QoS,11695+ detach,4868+/8518+ fixed-IP notifications/timestamp; `test_compute_mgr.py:4374+`; actual helper paths with owned adapters, not an empty success fake. |
| Neutron port/cache/provenance | `network/test_neutron.py:1316+,2842+,2882+,5584+,5785+,5835+,5992+,6042+,6228-6526`; test both identities, DNS, new/preexisting port, extended/legacy resource request, strict failed unbind and fixed-IP ambiguity. Legacy unscoped semantics retain separate expectations. |
| Driver/native | `virt/libvirt/test_driver.py:25676-26072` metadata failure, running/paused/stopped attach/detach and same-MAC distinction; add strict absence/read-error and finally cleanup suppression. `test_vif.py` covers selected fallback dispatch. |
| DB/conductor/descriptor | Extend focused `test_device_mutation_v2`, `test_device_mutation_conductor`, `virt/libvirt/test_device_mutation`; new typed writer atomic rollback/replay, changed keys/owners, exact NIC removal/no-change results, inherited USB and controller preservation. No repeat of unrelated DB-foundation audit. |
| Placement/PCI | Reportclient add/remove resources tests plus resource-tracker/PCI-manager selected cases: definite generation retry vs lost PUT, exact target PCI state, sibling-port concurrency and no shared policy modification. |

Use explicit interleavings with independent committed DB sessions, no timing-only
sleeps: ordinary begin then first-LUN begin, and first-LUN begin then each of four
ordinary routes. Pause after token before remote effects, after Placement before
PCI, during port bind, after cache before driver, during detach wait, during OVS
queue timeout, and before finish. Verify actual losing DB/native/send counts,
counter/owner state and no transaction during HTTP/RPC/native I/O. Test both
managed serialization and two unmanaged distinct-port operations completing
without lost cache/PCI state. Old revoked sender cannot dispatch; once-dispatched
worker retains authority across caller timeout; duplicate delivery never replays.

Failure fixtures must count real transport-seam sends and swallowed-error paths:
lost create with no ID, successful port bind then failed metadata, failed DNS,
native detach timeout, Placement lost PUT, OVS native/vsctl errors and queued
worker completion. Confirm zero compensating delete/unplug/free after unknown,
no false CONFIRMED from later success, retained allocations and admission, and
exact once-only finish after fully confirmed work/reply loss. Positive scenarios
include optional tag/requested IP, preexisting QoS resource request, supported
PCI-backed VNIC, config-only stopped guest, and unchanged descriptor for IP.

Native workers test snapshot/poison/accounting with owner-context marshal;
off-owner poll/save/confirm are rejected before any repository call. A worker
finishing does not authorize release while a daemon/remote request is unknown.
No hardware acceptance, other dependency-version qualification, public service
activation, or real broker contract proof is claimed by this preparation.
