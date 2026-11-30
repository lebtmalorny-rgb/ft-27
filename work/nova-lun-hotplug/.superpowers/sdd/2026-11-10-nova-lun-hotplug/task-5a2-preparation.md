# Task5a2 — bounded ordinary device wiring preparation

Status: PREPARATION ONLY, 2026-11-12. Inspected HEAD
`8a95a09af24097c5139bfbf14fdf9798cec7e272` for the full route audit; updated
against final5a1 report/interfaces at `cff3db63025e95038c4ac1e1b4323099effa7d95`.
Independent5a1 review and shadow_instances counter migration fix are pending;
interfaces below remain subject to reviewed-base changes. This document and
[task-5a2i-brief.md](task-5a2i-brief.md) are the only preparation writes. No
source/test edits, suites, dependencies, children, commits or native/remote work.
Implementation requires independently reviewed5a1 plus separate explicit release.

Read5a2 brief including adapter ruling, adapter audit,5a1 brief/report,5a brief,
4a final review fixes and Task6 receipt/no-inflight contracts. Inspected actual
API/manager/RPC/PVS/event routes below. Dependency seam detail comes from the
bounded adapter audit; this preparation does not requalify installed libraries.
No ancestor AGENTS.md was present. Source findings are not runtime acceptance.

## Integration contract to freeze at the reviewed5a1 handoff

Keep one token per accepted invocation; seal flow1, exact client semantics and
resource identities, then use repository begin/handoff/claim/seal/dispatch/
confirm/apply_local/finish. Reads and validation may precede begin; mutations
may not. Do not reconstruct authority from Instance or pass an optional token
that old RPC can discard. Compute continues normal conductor object indirection
with SQL disabled. No DB transaction spans RPC, HTTP or native work.

The fixed RPC candidate is `execute_device_mutation(context, instance,
token_id, handoff_generation, step)`: reload authoritative args/results; fixed
kind/step dispatch only. Duplicate/losing claim reads status or returns busy,
never grants a send. Reserve uses call; final volume attach/detach retain cast.
**Controller clarified:** NIC attach retains call and NIC detach retains cast
(`rpcapi.py:575-584,679-684`); preserve current HTTP timing/body semantics.

Actual5a1 apply_local calls _no_inflight and cannot write inside a helper;
_grant requires current revision equal dispatch revision. The controller-approved
extension is a separate purpose-specific in-grant BDM writer with immutable
grant and exact bounded local receipt chain, not globally relaxed revision checks.
The common-unit brief defines fixed bdm_connected CI/size write, atomic receipt,
R→R+1 confirmation, exact replay and actual explicit/update_db-finally save seam.
Generic saves/bypass flags remain forbidden. Add PCI/cache/metadata/share/boot
writers only with their consumers; preserve observations/unmanaged concurrency.

Freeze complete request/result schemas before each consumer: disk/CD-ROM,
bus/device/tag/delete-on-termination, validated multiattach/encryption/stopped
semantics and offloaded branch; resolved identities belong in protected results.
The implemented5a1 attach request/states remain narrower than all ordinary
inputs; freeze exact reservation/default and flow/object compatibility first. Do not squeeze missing semantics into mutable caller objects.
Managed finish atomically commits an exact verified descriptor delta at the
expected topology revision, preserving every unaffected device/address. That
small completion hook is5a2; full startup/lifecycle integration remains5b-h.
The common brief binds pure ordinary descriptor baseline/delta/scopes to the
confirmed helper result and atomic topology revision + completion + closure;
use lun_topology snapshots, not the LUN-only NativeAdapter._descriptor.

## Source coverage and concrete effect boundaries

Paths are relative to checkout. Line references describe inspected HEAD.

| Route | First effects and required accounting |
| --- | --- |
| Disk/PVS2.107 CD-ROM `compute/api.py:_attach_volume`5127, `_attach_volume_shelved_offloaded`5167 → `_create_volume_bdm` → `manager.reserve_block_device_name`8068 → `_check_attach_and_reserve_volume` → `manager.attach_volume`8115 → `virt/block_device.DriverVolumeBlockDevice.attach` → libvirt | Begin before BDM reservation. Compute reserve/name + atomic BDM receipt → API Cinder create-once + protected ID + atomic binding → compute whole attach grant. Preserve readonly CD-ROM, stopped/config-only and multiattach semantics; ordinary disks gain no LUN WWID/type policy. |
| Ordinary detach `api.py:_detach_volume`5312 / offloaded5282 → `manager.detach_volume`8271 → `_detach_volume` → block-device `_do_detach` | Begin before begin_detaching; receipt its single attempt. Compute exact BDM/attachment + one detach grant; strict native absence before disconnect/encryption close/Cinder delete or legacy terminate. Guard BDM/device-metadata deletion. Explicit attachment_id=None and offloaded no-domain branches; offloaded delete-on-termination behavior remains accounted for. |
| Swap `api.swap_volume`5384 → RPC → `manager.swap_volume/_do_swap_volume/_swap_volume`8336-8563 | Begin before old begin_detaching and new reserve/create. Record both identities, complete/update migration result, new CI and old-resource release. Existing roll_detaching/unreserve/delete on exception needs exact new cleanup authority. Keep managed-LUN swap rejection; ordinary disk swap on managed VM succeeds only with verified descriptor replacement. |
| Attachment attribute PUT `api/openstack/compute/volumes.py:_update_volume_regular`623-657 | It directly saves delete_on_termination. Admit before save, atomically bind exact BDM/version/fields and receipt. Preserve immutable-field checks and managed LUN false-only rule. Coordinate swap plus attribute-update ordering; no independent unguarded save after swap admission. |
| NIC `api.attach_interface/detach_interface`5500/5538 → `manager._attach_interface/_detach_interface`8848/8985 | One grant covers Placement allocation, PCI claim, Neutron create/bind, VIF/native attach, cache/PCI completion; detach removes native first then unbind/delete/release. Record port provenance, request/device/provider/allocation identities. A lost create ID remains uncertain. Per-port lock is insufficient for managed layout; add shared host UUID lock without serializing unrelated unmanaged tokens globally. |
| PVS2.106 `server_boot_order.update` → `api.set_instance_boot_order`5660 → `InstanceBootDeviceList.replace` → `db.instance_boot_device_set`4914 / delete_all4955 | Atomic local replacement and receipt under admission barrier, including direct OVO/DB entrypoints; validate attached device set. Preserve pending_power_cycle and valid completed-topology edits. No native or power effect; GET/list remain reads. |
| `server_shares.create/delete`99/230 → ShareMapping create/status save → `api.allow_share/deny_share` → manager4652/4800, `_mount_share/_umount_share`4936/4971 | Admission belongs before controller mapping write. Exact mapping/status receipts and shared-resource identities; audit Manila allow/deny and host mount/umount under retained grants. Topology preflight rejects actual incompatible layout before effects, not every share operation. Lifecycle mount callers require their lifecycle authority. |
| VIF deletion `manager._process_instance_vif_deleted_event`11635 | Currently removes cache before direct driver detach and can swallow failure. Persist event before acknowledgment; admit before cache/native changes. Port disappearance is not native-detach settlement; retain exact VIF/PCI/allocation provenance and verified descriptor removal. |
| Volume extension API external event → `manager.extend_volume`11689 | Currently saves BDM size before native call. Persist event/admit first, bind exact BDM/attachment/current source host, dispatch extension, then atomic size/result/descriptor completion. Unsupported managed-LUN native size semantics must be explicit; no legacy fallback or forged success. |
| `api.volume_snapshot_create/delete`6117/6138 → manager4626/4638 → libvirt block jobs | Token covers fixed backing/device changes; existing InstanceNotRunning catch cannot imply completion. Retain offline intermediate-merge rejection. Preserve existing block-job completion wait (`driver.py:4020-4023,4073-4076`) inside grant and verify final state; launch is not completion. |
| `api.add_fixed_ip/remove_fixed_ip`4736/4742 → manager7144/7166 → `network/neutron.py`2140/2175 → inject network info | Bind exact port/IP update and cache/native follow-up. Add loops through ports/subnets after any exception; remove logs update error then returns fresh info. Scoped path stops ambiguous attempts and exposes failure; pure cache refresh is not a Neutron mutation. |
| PCI/mdev resize/migration helpers, `manager.remove_volume_connection`8571, `_rollback_volume_bdms`10307, startup/periodic cleanup | Guard actual call boundary with owning lifecycle/migration token; never manufacture ordinary authority. Full bodies stay5b/5f/5g, but active-LUN bypass tests and activation gate remain mandatory here. |
| PVS `add_runtime_ssh_key`, ordinary metadata/status reads | Metadata-only behavior does not acquire device-hotplug reservation. Preserve existing policy/state/observational writes. |

## Preserve helpers through invocation-owned adapters

One retained grant spans all helper subcalls, local saves and strict final
verification; never transfer/revoke during it. A thread-safe explicitly passed
scope has sticky incomplete/uncertain status and stops later mutations and
automatic rollback. A swallowed failure or later unrelated success cannot
clear that status. Interrupted helper internals are not resumable phases;
only confirmed boundary outputs become durable protected results.

| Seam | Minimal treatment / dependency qualification |
| --- | --- |
| Cinder API/manager/block-device/libvirt | Use reviewed attachment_*_once where payload semantics match; add scoped begin/roll_detaching and legacy reserve/initialize/terminate/attach/detach/unreserve equivalents. Eliminate token-path API timeout BDM destroy, API finally destroy, manager8115 BDM destroy, manager `_attach_volume` attachment delete/unreserve, block-device647-738 detach/delete, update_db finally save and driver2356-2411 disconnect. Unknown is retained, never cleaned through legacy catches. |
| iSCSI/FC connectors | Owned connector instance; scoped executor and explicit worker scope. Narrow version-bound iSCSI cleanup/retry/portal seams plus direct privsep encrypted-symlink seam; do not unwrap synchronization decorators. Preserve joined normal multipath success, discovery polling and multiattach/shared-target disconnect rules. FC strict complete disconnect; no force/ignore-errors after uncertainty. |
| Encryption | Owned encryptor executor, single mutating attempts and timeout propagation; strict native/external LUKS probe distinguishes definite not-LUKS from failure before formatting. Preserve existing encryption/key/native-secret selection. |
| Neutron/Placement | Owned tenant AND admin clients, request-level no connect/status/reauth/redirect replay plus neutronclient retries0. Strict create/update/unbind/DNS/delete propagation through allocation and manager cleanup. Placement Proxy request options at actual put seam; retain proven generation-conflict retry, never replay lost PUT. |
| os-vif/OVS/LinuxBridge | Owned plugin/backend; strict transaction/command errors for selected native or vsctl backend. Native queue timeout and ambiguous TRY_AGAIN retain grant, no resubmission. Preserve existing commands/topology and backend choice. Strict errors at actual legacy VIF fallback sites; conversion to os-vif is not universal. |
| Libvirt disk/NIC detach | One exact removal per native scope plus strict read/wait; no `_detach_with_retry`/`_detach_from_live_with_retry` ambiguous resend. Verify applicable live/config absence before host cleanup; missing/error domain or relaxed get_disk is not proof. |
| Manila/shared mounts | Actual `share/manila.py:allow` uses SDK create_access_rule; deny accepts HTTP202. Audit request transport and authoritative asynchronous access-rule completion, manager status/error/delete paths and mount worker settlement before confirming composite success. HTTP202 alone cannot certify applied revocation. |

Private Nova-side adapters/subclasses are approved, not site-package edits,
global monkeypatches or library copies. Qualify explicit dependency versions
and interface signatures before protected work; no unsafe fallback. Audit's
local set includes os-brick6.11.1, os-vif4.1.0, neutronclient11.4.1,
keystoneauth1 5.10.0, openstacksdk4.4.1, oslo.concurrency7.1.0; requirements
allow wider versions.5c must qualify deployed connector/plugin/backend sets.
Keep unactivated ordinary hosts' behavior. Concrete unsupported private seams
block qualification before effects; they do not justify permanent rejection of
all ordinary features or speculative replacement of storage/network libraries.

Known-no-send failures or confirmed success may enter an explicitly planned
cleanup with a NEW grant bound to confirmed exact resources. Unknown add/remove/
connect forbids compensating disconnect/delete. A reserved BDM is a retained
resource, so API RPC timeout cannot simply cancel/delete it. Lost handoff or
final reply is resolved by exact record/receipt; never mint a replacement token.

## Bounded delivery packages and acceptance ownership

The earlier ten entries are coverage dimensions, not ten automatically repeated
large implementations/reviews. Use five sequential5a2 packages below; split a
package further only for demonstrated code size/risk. Each hands off scoped
interfaces, changed-path coverage and focused RED/GREEN evidence to the next.
These packages do not replace5b-h; all route-map rows above remain required.
Keep first-LUN activation closed and do not advertise incomplete receiver work.

1. **5a2i common receiver/local foundation:** follow the linked concrete brief.
   Actual reserve-name path, internal receiver/claim/handoff, invocation-owned
   scope, purpose-specific BDM local receipt and managed descriptor finish.
   No public API route or service/RPC advertisement. Accept exact grant revision
   chain and explicit/finally saves, real conductor, reserve race, pure disk/NIC
   descriptors and atomic managed finish; native helpers remain test peers.
2. **Storage routes:** actual disk/CD-ROM attach/detach, offloaded and legacy
   branches, scoped Cinder/connector/encryptor/libvirt adapters, ordinary swap,
   attachment attribute PUT and volume snapshot/block jobs. Accept successful
   managed/unmanaged/stopped/encrypted/iSCSI/FC behavior, immutable unaffected
   addresses, API-Cinder-compute handoffs, no timeout cleanup and one send after
   lost result; successful block-job completion and existing offline rejection.
   Integrate rather than duplicate common writer/scope/descriptor primitives.
3. **NIC and fixed-IP:** scoped Neutron tenant/admin, Placement, os-vif/OVS /
   fallback paths plus actual allocation/PCI/cache/native manager consumers.
   Preserve NIC attach call/detach cast. Accept new/preexisting ports, exact
   allocation/provenance, strict both-OVS-backend errors, no swallowed unbind/IP
   update or retry across ports after unknown, detached-before-host-cleanup,
   final descriptor completion and isolation from simultaneous legacy callers.
4. **PVS, shares and trusted events:** atomic boot-order replace/delete_all
   including direct OVO entrypoints; share admission before mapping create/
   status update and audited Manila/mount completion; durable VIF-deleted and
   volume-extended event enqueue/admit/periodic observation. Accept both DB
   admission orders, pending_power_cycle, supported share success, retained
   uncertain asynchronous work, durable event acknowledgment, host-change
   refusal and duplicate coalescing without conflating a later terminal event.
   Periodic worker retries WAITING admission only, never native UNKNOWN.
5. **Administrator and closure:** exact-cell nova-manage show/reconcile/cancel,
   safe projections, current authority/stable action-key/revision checks.
   Accept queued no-effect cancellation, pre/post-dispatch revocation races,
   revoked resources retained, committed/lost final reply, once-only completion,
   wrong-cell/project/role denial and honest remote UNKNOWN refusal. Close direct
   manager/alternate/lifecycle-helper bypass map; run actual API→DB→delayed RPC→
   native peers and unaffected regressions selected by all changed routes.
   Only complete receiver coverage supports proposed71/6.7 advertisement;
   rollout/dependency qualification and all later Task5 activation gates remain.

## Decisions and risks to carry to source release

* Controller resolved NIC timing: preserve attach call / detach cast. No new
  public idempotency/body/microversion contract is needed for ordinary tokens.
* Reviewed5a1 base is still required. Controller accepted narrow local writer
  plus immutable grant/exact receipt chain;5a2i defines concrete contracts.
  Freeze reservation schemas/object compatibility after review fixes, and add
  other local writers only alongside their real consumers.
* Need concrete Manila async and non-audited connector/plugin qualification;
  audit actual installed call path before coding each adapter. No established
  structural impossibility of successful whole-helper integration was found.
* Activation needs every API/conductor/compute writer upgraded and pre-upgrade
  untracked work drained/settled. A new compute version alone is insufficient;
  token machinery stays enabled for capable/managed hosts with new-LUN flag off.
* No remote final-receipt provider currently settles lost Cinder/Neutron native
  requests. Keep uncertainty visible for Task6; XML/cache/heartbeat/404/timeout
  or restart cannot retire such an effect. Never promise automatic helper resume.
* Final acceptance uses actual committed DB sessions in both admission orders,
  deterministic overlap, independent unmanaged token completion, real conductor,
  transport attempt counts and descriptor/XML checks. Select only affected
  existing regressions with current `.venv`/`validation/run-unit.py` provenance;
  no native/hardware or unrun database-engine readiness claim.
