# Task5a2n — package3 NIC and fixed-IP consumers

## Current source release (2026-11-12)

The preparation history below is retained for provenance. The common package
is accepted at `e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`. Storage is accepted
through `5f39d993aa560f8894eca7ee9eed28760ec0694a` after full-package review and
targeted re-review. This exact HEAD is the implementation base. The controller
now releases package3 to `lun_network_executor` as the sole source/test writer.
Implement, validate, self-review and make scoped local commits; no push/merge,
deployment, dependency installation/change, native hardware or cloud action.
Do not force-track ignored SDD reports or other internal preparation files.
The report path is `task-5a2n-report.md` beside this brief. The complete package
requires independent review before acceptance; checkpoints are not acceptance.

At checkpoint3, `InstanceDeviceMutation.VERSION` and `MIN_VERSION` are `1.4`,
with explicit storage support levels 1/2/3. Allocate the network extension
against the final accepted version, and add its own support negotiation;
neither a storage level nor a historical version implies network support.
Storage contracts now have multiple exact local receipt chains. Preserve all
of them and add only the network-specific chain actually consumed here.

Unmanaged storage XML proof now uses explicit `target_v1`; swap additionally
uses `target_source_free_hashes`. Its typed metadata writer uses
`disk_target_v1`, merging the selected disk into current metadata instead of
replacing the whole preimage. Historical discriminator-absent whole-domain
and whole-metadata contracts remain strict. Managed topology remains strict.
The interface notes' older statement that storage always compares the whole
unmanaged domain is superseded. Actual NIC/storage concurrency must use the
new accepted discriminator and the real typed writers, while rejecting drift
of the selected target. No duplicate storage implementation is needed.

The complete producer/receiver and concurrency requirements below remain in
force. No public selector, service/RPC advertisement, or first-LUN activation
is authorized by this handoff clarification.

Historical preparation status: the source release above supersedes the old
preparation-only state. Controller retains independent review authority.
Read this first, then `task-5a2n-preparation.md`, `task-5a2-brief.md`,
the approved five-package grouping in `task-5a2-preparation.md`, and the existing
`task-5a2-adapter-audit.md`. Reuse that bounded audit; do not reaudit libraries
or the earlier DB foundation. No child agents.

Preparation base: `d84cb72a54626d92affae1e593faaee9d20100b5` on
`feature/lun-hotplug`. The common unit has a separate sole writer fixing native
thread locking/USB canonicalization; observed dirty interfaces are provisional.
Storage package2 is next and not yet released. Before this package is released,
consume the reviewed common fix and storage handoff, reconcile changed signatures
and reuse their scope/native/descriptor adapters. Do not restart those packages.

## Outcome and scope

Wire the actual ordinary NIC attach/detach and add/remove-fixed-IP producers,
receivers, allocation, PCI, Neutron, VIF/native, metadata and cache writers to
the retained ordinary-mutation grant. Preserve supported ordinary success on
managed and unmanaged instances, new/preexisting ports, tags, requested IPs,
running/paused/stopped guests, existing policy/state and concrete VNIC eligibility.
Use one fixed helper phase per route, not a workflow engine for every command.

Preserve `attach_interface` **call** and returned VIF; the controller still
returns its normal `show(..., vif['id'])` representation. Preserve
`detach_interface` **cast** and HTTP202; add/remove-fixed-IP also stay **cast**
and HTTP202 in the existing microversion2.1–2.43 multinic actions. No public
token, new response body, arbitrary executable plan or idempotency API.

Package3 may provide private producer/receiver wiring and deterministic transport
peers for focused acceptance. Actual public RPC/service activation and proposed
71/6.7 advertisement remain final5a2 closure, together with all producer/receiver
coverage, rollout drain and later Task5 gates. Private deterministic transport
does not establish the advertised wire contract. Do not activate first LUN here.

## Authority and minimal typed contracts

1. Begin once per API invocation before Placement/PCI/Neutron/cache/native
   mutation; validations/reads may precede it. Handoff API→compute with saved
   generation and a fixed step; reload authoritative request/host/project and
   claim before sealing/dispatch. Duplicate/lost-claim delivery returns saved
   state or busy, never reconstructs a scope. No old-RPC token downgrade.
2. Extend the common fixed allowlist with `interface_attach`,
   `interface_detach`, `fixed_ip_add`, `fixed_ip_remove`, each initially one
   compute phase: `compute_interface_attach`, `compute_interface_detach`,
   `compute_fixed_ip_add`, `compute_fixed_ip_remove`. These are proposed internal
   names to freeze against the reviewed predecessor; flow/request versions must
   use its explicit compatibility rules, not overwrite volume-v2 semantics.
3. Seal only typed client intent: attach network/port/requested-IP/tag (nullable
   under existing validations); detach exact port; add exact network; remove
   exact canonical address. Compute intent binds source host/node, exact chosen
   port/provenance, baseline and resolved resource inputs where known. Create
   results resolve new IDs; do not require an invented port UUID before Neutron
   returns it. For add-IP preserve safe candidate selection after definite
   no-effect rejection; record the selected exact port/subnet/payload and never
   try another candidate after ambiguity. Removal updates the existing first
   matching port semantics; do not silently expand it to all ports.
4. Protected complete helper results bind exact port ID/MAC/network/VNIC/tag,
   created-versus-preexisting provenance, binding host/profile allocation,
   consumer/provider/resource quantities and relevant generations, PCI device
   ID/address/request/compute-node identity or explicit none, cache/VIF/local
   receipt hashes and strict native verification. Attach also preserves the
   VIF needed by its ordinary synchronous response. Fixed-IP results bind
   exact target port, before/after fixed-IP sets, selected subnet/address and
   completed cache outcome. Use bounded canonical projections, no credentials,
   raw commands, complete HTTP bodies or raw domain XML in public surfaces.
5. Reuse repository/OVO handoff, claim, seal, dispatch, confirm and finish. The
   current common `apply_local` rejects inflight work and `local_chain` accepts
   only `bdm_connected`; neither is a NIC writer. Add purpose-specific same-grant
   local receipts through conductor, never a generic ORM-values bypass or a
   relaxed revision check. Extend the finite exact receipt chain alongside its
   actual consumers; immutable dispatch grant, owner/generation and exact replay
   remain mandatory. See preparation for proposed minimal checkpoints.
6. Reuse explicit invocation scope. Native threads may snapshot, poison and
   account workers; all conductor/RPCful methods are creator-native-thread only
   and reject off-thread before any effect. Owned dependency workers marshal
   such work to the owner; no thread-local implicit token and no RPC/callback/
   lazy OVO under the native state lock. Keep scope registered before worker
   launch and retained until local workers AND remote/native attempts settle.

## Actual helpers and escape closures

Keep successful `_allocate_port_resource_for_instance` → PCI claim →
`allocate_for_instance` → driver attach → PCI/instance completion, with narrow
scope-aware extraction where needed. Guard both tenant and admin Neutron clients,
Placement read-modify-write PUT and os-vif/legacy fallback calls. Keep generation
conflict retries only after definite rejection; no ambiguous remote retry.

Intercept all actual local seams: RT PCI tracker saves, InstancePCIRequests,
VirtualInterface create/destroy, network-info cache saves including decorators,
device_metadata and final instance saves. Preserve refresh-cache and resource
tracker lock semantics; do not serialize unrelated unmanaged requests globally.
Existing metadata construction reads VIF rows/cache before final attach save:
do not simply defer every write to the end without supplying those dependencies.

Remove token-route escape through failed PCI mapping/allocation cleanup, failed
driver attach→network deallocation, Neutron create/update/unbind/delete/DNS
exception cleanup, suppressed unbind/IP errors, libvirt attach error unplug,
metadata-error detach and **detach finally-unplug**. Detach sends one exact
native removal then strictly verifies applicable live/config absence before
unplug, unbind/delete, PCI or Placement release. Domain/read failure and relaxed
Guest.get_all_devices/get_interface helpers are not absence evidence. Guest
metadata writes also need strict completion rather than logged success.

UNKNOWN stops subsequent mutation and compensation; local resources and grant
stay held even if caller times out, a worker later returns, a port disappears,
or a fresh read resembles success. Do not replay a whole helper on restart.
Only known-no-send or genuinely confirmed resource outcomes can enter explicitly
planned cleanup under a NEW exact-resource grant; do not forge a confirmed
whole-helper result just to run cleanup. Missing create ID remains specifically
uncertain. Do not infer release resources from unrelated/new cache contents.

## Dependency and descriptor boundary

Use invocation-owned Nova-side adapters at the existing audit's named seams;
no installed dependency edits, global client/plugin monkeypatch, library copies
or blanket protocol disable. Both selected OVS backends must be strict; native
IDL queue timeout/ambiguous TRY_AGAIN cannot resubmit or release ownership.
Qualify exact installed versions AND private method signatures before protected
native work. Audit versions are local evidence only; additional transitive
versions/signatures must be recorded at implementation without claiming deployed
qualification. Unknown support fails preflight for that concrete configuration,
while unactivated ordinary hosts retain their existing behavior. Task5c owns the
deployment qualification matrix.

Reuse `virt/libvirt/device_mutation.capture`, `snapshot`, `interface_attach`,
`saved_snapshot` and address/delta validation. Add only exact NIC removal and
no-topology-change verification needed here, with atomic managed descriptor
finish at the expected topology revision. Verify port/MAC plus exact selected
backend/source separately: interface descriptor shape intentionally omits source
and runtime tap name. A standalone `<hostdev>` is not currently a supported
common descriptor identity; derive actual config shape for the supported VNIC
path and add a narrowly typed identity/binding if needed, or report the concrete
managed-topology incompatibility before effects. This is not a reason to ban
ordinary unmanaged PCI attach or all SR-IOV/VIF protocols. Preserve every
unaffected device/address/controller; unmanaged completion creates no topology.
Do not impose a managed whole-domain addition preimage on concurrent unmanaged
tokens: verify each target's exact identity/config and applicable scopes, while
allowing another admitted unmanaged token's independent addition. First-LUN
admission remains blocked until both tokens settle. Existing generic descriptors
must not turn their machine/device support limits into an unmanaged NIC ban.

Fixed-IP uses Neutron and cache effects. In this libvirt source,
`inject_network_info` is a no-op: retain invocation semantics without inventing
guest-agent/network-reset effects. For managed instances verify topology remains
unchanged and finish with an explicit no-change result; advance topology revision
only for an actual descriptor delta. Any later non-libvirt support requires its
real injection seam qualified before claiming completion.

## Required focused acceptance after release

- Real committed DB sessions, both admission orders: ordinary begin first then
  first-LUN begin (losing LUN has zero effects); first-LUN admission first then
  NIC/IP begin (losing ordinary has zero Placement/PCI/Neutron/cache/native
  effects). Pause before dispatch, inside remote call, between cache and native,
  at native detach wait, before finish, and with queued OVS work/caller timeout.
  No-effect revocation rejects a paused old sender; dispatched grant cannot be
  revoked or handed off. Late duplicate receiver never sends twice.
- Positive managed/unmanaged attach/detach with new/preexisting port, requested
  IP/tag, no-resource and Placement/PCI-backed supported NIC, running/paused and
  stopped config-only cases. Correct unbind versus delete; exact allocation
  release and local state; unchanged unrelated descriptors. Two independent
  unmanaged tokens can both finish, including concurrent same-instance distinct
  ports through cache/RT locks, without stale whole-instance writes losing one.
- Positive add/remove-IP through actual manager/network helper and protected
  cache writer; add can select next candidate after definite rejection, no
  candidate retry after timeout; remove cannot swallow update failure. Verify
  old multinic microversions, notifications and updated_at remain compatible.
- One mutating send after lost Neutron create/update/delete, lost Placement PUT,
  libvirt detach timeout and each OVS failure mode. Swallowed legacy exception
  cannot CONFIRM. Assert zero destructive cleanup, retained resources/grant and
  first-LUN exclusion after timeout, including delayed worker/native outcome.
- Both tenant/admin and concurrent unscoped-client isolation; native/vsctl OVS,
  LinuxBridge and the actually selected legacy fallback success/error seams.
  Preserve definite generation-conflict retry and read polling. Exact private
  dependency mismatch rejected before effects; neither shared plugin nor SDK
  configuration changes.
- Per-checkpoint rollback and exact replay (including lost reply), wrong port,
  PCI/request/provider identity, stale revision/host/owner and forged saved
  Instance/OVO data rejected. Finish reply loss closes once. Run through real
  conductor with compute SQL disabled; I/O occurs outside DB transactions.
  Native thread snapshot/poison/worker tests plus off-owner RPC rejection before
  effects and explicit marshal success. No source unit claims runtime hardware
  or public RPC activation proof.

Select affected existing interface/multinic/API/RPC/manager/Neutron/Placement/
libvirt/cache/PCI regressions and common receipt/descriptor tests using current
`validation/run-unit.py` provenance. Report commands, exact outcomes and limits;
do not rerun unrelated foundation suites. Controller supplies independent review.
Future report: `task-5a2n-report.md`, including changed-path/escape coverage,
typed schemas, dependency support set, RED/GREEN evidence, deferred closure
items and source commit(s) only when separately authorized.

## Cross-package storage/NIC concurrency acceptance

Storage checkpoint3 introduces explicit target_v1 unmanaged proof shapes,
retaining old whole-domain hash semantics when the discriminator is absent.
Managed topology remains full-layout strict. Its isolated regression can drive
the actual storage receiver with a concurrent NIC XML peer, but real NIC
producer/flow admission does not exist in storage scope. This package must
therefore close the real integration: an independently admitted storage and
NIC request on an unmanaged guest both finish through their actual receivers,
with no whole-domain false conflict or stale cache/metadata overwrite. First
LUN admission remains excluded while EITHER token is open, including after the
other has already finished. Exact target source/readonly/address identity drift
still fails. Use actual new NIC flow and real DB/conductor peers; do not
fabricate an invalid NIC row or serialize all unmanaged NICs to avoid the test.
Re-read the final accepted storage interfaces after its independent review.

## Root ruling: named Linux helper/privsep injection seam

During checkpoint2 the author found hidden Netlink suppression inside installed
os-vif4.1.0 privsep helpers. Root verified the selected sources, including
`os_vif/internal/ip/linux/impl_pyroute2.py` `_ip_link`, `lookup_interface` and
`exists`, named LinuxBridge/OVS `linux_net` helpers, and the installed
oslo.privsep wrapper. The existing public-wrapper-only approach cannot observe
those swallowed errors. Narrow invocation-local rebinding of an explicit fixed
set of installed function bodies to strict adapter globals is permitted as an
owned adapter: no copied library source/code text, shared globals/plugin edits,
site-package changes or caller-selected executable function/module/code.

Use fixed Nova privsep entrypoints and qualify exact versions, signatures and
known wrapper identity inside the privileged boundary before effects. Replacing
that particular privsep wrapper with the Nova boundary is not permission to
strip arbitrary decorators. Retain/reapply the exact known synchronization
lock names and external-lock semantics for each selected locked helper. Route
the finite named nested-helper graph through the same local globals; demonstrate
concurrent unscoped helpers remain unchanged. No generic rebinding framework.

`lookup_interface` currently converts every NetlinkError into
NetworkInterfaceNotFound, so merely catching that exception in a new `exists`
would retain false absence. Override the narrow translation too. Only successful
empty exact `link_lookup` establishes absence; lookup/I/O/permission errors
propagate. Preserve installed successful set/add/delete behavior through actual
helper bodies with syscall peers. Selected LinuxBridge route helpers also pass
permissive processutils exit codes; the owned strict single-attempt executor
must cover them, not only PyRoute2.

Distinguish internal helper failure from caller-side privsep timeout. An internal
error must stop subsequent helper statements; a caller timeout cannot prove
the already-dispatched remote worker stopped. Keep the durable UNKNOWN/grant
and prohibit outer continuation, cleanup, replay or ownership transfer. Local
worker counters alone are not remote-process settlement evidence. No universal
per-command conductor RPC or second coordinator is required. Record exact
selected helper support and actual installed-body positive/error tests in the
report; runtime privsep/Linux qualification remains separate.

## Root ruling: managed direct-physical frontend

The actual direct-physical configuration produces standalone `<hostdev>`, which
the present managed topology cannot represent. The brief already permits a
concrete managed preflight incompatibility. Reject that managed path before
compute dispatch and any Neutron mutation, PCI/Placement or native effect,
including a preexisting direct-physical port whose vif_type is still unbound.
Use authoritative port vnic/frontend inputs and revalidate against drift; retain
normal policy/read ordering. Do not broaden this to a PCI/SR-IOV ban: direct
HW_VEB `<interface type='hostdev'>` remains supported, and the ordinary unmanaged
direct-physical path retains its existing supported behavior. Test the exact
zero-effects rejection and positive guard boundaries. No standalone-hostdev
schema expansion is required just to avoid this permitted specific limitation.

## Root ruling: owned LinuxBridge filtering state and lock lifetime

Author RED28 proves that separate owned manager snapshots lose earlier owned
bridge rules: installed `_modify_rules` drops binary_name rules and rebuilds
from its in-memory table. Preserve the invocation-owned manager boundary, but
merge qualified current-kernel non-target state before the selected installed
rewrite. Do not publish state into or patch the shared cached manager. Unknown
owned state that would otherwise be discarded must be preserved with established
semantics or rejected before restore; never silently erase it. Keep normal
target payload/order without duplicate or stale target reintroduction and state
the exact IPv4/IPv6/filter configuration qualification.

Root found the corresponding lifetime gap in current helper_module: at
privileged=False, the external nova-iptables lock is held by compute around
separate privsep save/restore calls. A caller timeout may release it while the
remote restore still runs. Execute read→merge→installed rewrite→strict
single-attempt restore in one fixed privileged helper holding that existing
external lock through remote completion. A later owned helper must not overtake
the old restore. No generic remote lock-token protocol or workflow is needed.

Use only bounded typed helper data, no pickled manager or arbitrary executable
code/commands. Bind the expected binary_name namespace explicitly: installed
get_binary_name derives it from the process stack, so the daemon must not
silently choose another prefix. Test empty/current positive, two owned snapshots
sequentially/interleaved, original plugin/manager isolation, exact target cases,
unknown-state preservation/refusal and caller timeout with old restore paused.
The last test must prove actual privileged lock lifetime and no false remote
settlement, using syscall/transport peers only.

Original unscoped behavior/configuration remains unchanged. Concurrent isolation
does not authorize mixed untracked same-host mutating writers after activation:
final5a2z requires every writer routed/upgraded and pre-upgrade work drained.
Do not redesign shared state to support that prohibited rollout mixture.
