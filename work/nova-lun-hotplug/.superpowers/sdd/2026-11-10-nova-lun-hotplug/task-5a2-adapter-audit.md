# Task 5a2 — bounded audit of ordinary helper adapters

Status: read-only implementation advice, 2026-11-12. Source inspected at
`8a95a09af24097c5139bfbf14fdf9798cec7e272`; Task5a1 has a separate sole writer.
No source/test changes, tests, dependency installation, native calls or remote
actions were performed. This is source evidence, not deployment qualification.
All paths below are relative to this checkout; `SP` means
`.venv/lib/python3.11/site-packages`. Installed source inspected: os-brick6.11.1,
os-vif4.1.0, python-neutronclient11.4.1, keystoneauth1 5.10.0,
openstacksdk4.4.1, oslo.concurrency7.1.0, and the invoked bundled OVS/ovsdbapp
implementations. No exhaustive connector/backend audit is claimed.

## Decision for the next implementer

Keep the whole-helper grant chosen in `task-5a2-brief.md`. There is no reason
here to replace ordinary successful volume/NIC helpers with a durable workflow
for every internal command. However, a wrapper only around Nova's final helper
return is insufficient: installed libraries can return normally after hidden
failed/retried effects. The token route needs operation-local adapters at the
specific seams below. An unresolved helper grant prohibits owner transfer,
revocation and competing LUN admission throughout these internal operations.

Minimal shape: an explicitly passed, thread-safe operation scope bound to the
exact durable grant; a sticky incomplete/uncertain outcome; scoped HTTP request
options; fresh connector/encryptor/plugin or adapter objects where state is
needed; strict error propagation and guards on failure cleanup. This is not a
new public workflow engine or a DB phase for every command. Once an attempt
becomes uncertain, subsequent mutating calls/automatic rollback are stopped,
and the whole helper remains unresolved even if some caller swallows its error.
At final return, refuse confirmation if the scope reports any incomplete work.

The scope must distinguish read polling and definitive rejected commands from
ambiguous effects. Do not label every nonzero subprocess exit or generation
conflict UNKNOWN. Conversely, timeout/process disappearance/observed XML cannot
prove that a daemon, privsep worker, remote service or queued transaction has
settled. Do not persist credentials, process input, connection secrets or raw
command lines in receipts.

## Ordinary volume: actual seams

| Source/call | Observed behavior | Narrow token-route integration |
|---|---|---|
| `nova/virt/block_device.py:647-738`, `_volume_attach`; `nova/virt/libvirt/driver.py:2115-2126,2356-2411` | Existing Cinder/connect/encrypt/attach sequence has automatic detach/disconnect/attachment-delete on error. | Keep the successful call chain; use existing reviewed Cinder single-attempt seam and suppress these failure mutations after any incomplete effect. This is the already-established outer boundary, not a new pipeline. |
| `nova/virt/libvirt/volume/iscsi.py`, `LibvirtISCSIVolumeDriver.__init__/connect_volume/disconnect_volume`; `volume/fibrechannel.py`, analogous methods | Drivers cache connector instances; iSCSI disconnect catches `VolumeDeviceNotFound`. | Use an invocation-owned connector/adapter for token work. Do not temporarily patch cached connector methods, executors or decorators. Classify the missing-device case precisely; a missing path alone does not prove all prior transport activity settled. Preserve `_should_disconnect_target` multiattach/shared-target policy at `driver.py:2128-2177`. |
| `SP/os_brick/initiator/connectors/iscsi.py:530-556` | `connect_volume` catches failure and calls `_cleanup_connection(force=True)` automatically. | Intercept this private cleanup seam for the token-owned connector. No forced disconnect after unknown connect. A top-level executor hook alone does not intercept all cleanup. |
| Same file:571-605,702-797,1130-1159 | `@utils.retry` on single/multipath connect and portal setup; failed single targets clean up with `force=True, ignore_errors=True`. | Stop ambiguous retries/cleanup at their first occurrence; either a small version-scoped subclass/adapter or an explicit upstream-equivalent option is necessary. Preserve observation/rescan loops and retries proven to follow definite rejection. Do not unwrap all decorators: synchronization and prepare-result behavior matter. |
| Same file:607-700,737-797 | Portal errors and scan errors are caught internally. Multipath starts worker threads; its normal path signals stop and joins **all** workers before returning. Comment at619-621 also identifies iscsid's own login retries. | Propagate the same scope explicitly through the owned connector into workers; guard subsequent mutations on its latch. Normal joined success is usable evidence for helper completion; an exceptional/timeout path is not. No claim that iscsid pending login is canceled by a caller timeout. |
| `SP/os_brick/utils.py:298-348`, `connect_volume_prepare_result` | Encrypted device symlink is created through direct `priv_rootwrap.link_root`; failure calls `disconnect_volume(force=True, ignore_errors=True)`. | Account for the direct privsep boundary and block automatic disconnect after uncertainty. Injecting `_execute` alone misses this call. A symlink failure after successful transport connect leaves a partial helper, not a safely canceled attach. |
| `SP/os_brick/initiator/connectors/fibre_channel.py:213-269,357-390` | Connect polls/rescans for discovery; no analogous top-level automatic connect cleanup in this inspected path. Disconnect uses `ExceptionChainer` and `force`. | Keep discovery semantics. For ordinary token cleanup, do not silently turn uncertainty into `force=True`/ignore-errors; require complete strict disconnect outcome before confirming. |

`SP/os_brick/executor.py:34-64` supports injected execution per instance.
Its `Thread` at71-87 explicitly copies oslo request context, not arbitrary Python
ContextVars. Do not rely on a thread-local token magically reaching multipath
workers. `SP/os_brick/utils.py:72-102` constructs tenacity retry at invocation
and offers no public per-call retry-disable argument; changing global tenacity
behavior would affect unrelated ordinary operations.

### Encryption and subprocesses

* `driver.py:2246-2300` selects native LUKS versus external encryptor and may
  format before secret creation; `2302-2337` handles detach. Preserve protocol,
  existing-key, native-secret and encryption-policy selection.
* `SP/os_brick/encryptors/base.py:32-38` and `cryptsetup.py:34-43` accept an
  injected executor. `luks.py:157-160` formats with `attempts=3`; `213-216`
  closes with `attempts=3`. A token executor can enforce a single mutating
  attempt and a sticky uncertainty result while keeping normal successful
  commands unchanged.
* `SP/os_brick/privileged/rootwrap.py:56-161` implements attempts/timeouts;
  an earlier timeout can be hidden by a later attempt, and `raise_timeout`
  defaults from `check_exit_code`. At the relevant mutating call boundary,
  force `attempts=1`, require timeout propagation and preserve allowed definite
  exit codes. `oslo_concurrency/processutils.py:344-388` distinguishes process
  completion/nonzero from communication timeout; neither alone settles remote
  daemon work. Existing low-level read polling need not be disabled.
* `SP/os_brick/encryptors/luks.py:29-48` maps **any** `ProcessExecutionError`
  from `is_luks` to false. Attach at173-203 can then format after open exit1.
  The native-LUKS driver calls this probe without the encryptor executor.
  Add a strict token probe: only a definite supported "not LUKS" result may
  authorize existing format behavior; unavailable/failed probe retains the
  grant and must not trigger formatting. Do not invent a new encryption policy.

## Ordinary NIC: Neutron and Placement

The successful chain remains `ComputeManager._allocate_port_resource_for_instance`
(`nova/compute/manager.py:8714+`) -> Placement allocation -> network allocation
-> `driver.attach_interface` -> guarded local descriptor/PCI/VIF completion.
Detach invokes driver/native removal, network deallocation and Placement release.

| Source/call | Observed behavior | Narrow integration |
|---|---|---|
| `nova/network/neutron.py:250-273`, `get_client` | Builds a client over shared session with `connect_retries=CONF.neutron.http_retries`; both tenant and admin clients are used. | Construct operation-local client/session forwarding wrapper for **both** identities. Apply request-level `connect_retries=0`, `status_code_retries=0`, `allow_reauth=False`, `redirect=False` to mutation requests; never edit `_SESSION`. Keep identity/auth/endpoint/request-ID semantics. |
| `SP/neutronclient/v2_0/client.py:323-370`; `client.py:305+`, `SessionClient.request` | Neutron client's PUT/DELETE loop retries connection errors (`retries`, default0); POST avoids that loop, but still passes through the KSA adapter/session. | Set client retries0 as well as lower session options. "POST is not retried" at this layer is not proof of a single transport attempt. Preserve valid successful response metadata. |
| `nova/network/neutron.py:_create_port_minimal` at491+, `_update_ports_for_instance` at1306+, `allocate_for_instance` at1187+ | Compound create/update/bind/DNS/cache work has port cleanup and unbinding on failure. `_cleanup_created_port`482-489 suppresses delete errors. | Use one unresolved helper grant; token-specific error paths stop cleanup after uncertainty. Preserve completed port IDs as protected outputs only when a complete boundary is confirmed. Do not use a fresh list-port query to assert a lost create request cannot finish later. |
| `_unbind_ports:702-730`, `deallocate_port_for_instance:1898+` | Generic unbind update exception is logged, then processing can continue. Preexisting ports are unbound; Nova-created ports are deleted. | Strict token path must expose incomplete unbind/DNS work and prevent normal helper confirmation. Preserve definite PortNotFound handling only where exact operation semantics establish it is safe; an unrelated prior pending attempt remains guarded. |
| `nova/compute/manager.py:_deallocate_port_for_instance:8653+` | Default failure cleanup can log network errors and skip raising before further cleanup. | Scope-aware strict completion/cleanup; do not let the helper's legacy return mark success after failed network mutation. Preserve existing PCI ownership bookkeeping atomically with accepted completion. |
| `nova/scheduler/client/report.py:276-300,1698-1781,1789+`; `nova/utils.py:968+` | Placement uses openstacksdk Proxy. Add/remove allocations are read-modify-write helpers. Internal `@retries`150-170 handles explicitly reported `placement.concurrent_update` conflicts. | Retain retries after definite generation rejection. Do not retry lost/ambiguous allocation PUT, then reread and add/subtract again. The whole helper stays unresolved. Pass scoped HTTP options through the actual report-client put seam. |
| `SP/openstack/proxy.py:141-199`; `SP/keystoneauth1/session.py:733-744,1106+,1180-1306` | Proxy.request defaults `connect_retries=1`, passes it explicitly; KSA also supports reauth, redirects and status retries. | Set options at the actual request, not just adapter construction (Proxy default can override it). No broad shared SDK mutation. Read retries are not mutation receipts; recovery reads should bypass SDK cache where relevant. |

## NIC native helpers: os-vif/OVS need more than an outer exception wrapper

`nova/virt/libvirt/driver.py:3099-3150` plugs VIF, attaches guest device and
saves device metadata; error paths unplug/detach. Final guest metadata errors
can be logged. Token route must distinguish complete requested topology from
partial native/local metadata work and retain incomplete effects. This connects
to the established libvirt no-ambiguous-replay requirement; no new libvirt audit
is claimed here.

`nova/virt/libvirt/vif.py:707-739,825-857` dispatches os-vif conversion/plugin.
`SP/os_vif/__init__.py:65-116` itself only wraps plugin exceptions; it has no
retry/rollback. Plugins are cached manager objects. The inspected OVS plugin
creates `self.ovsdb` in `SP/vif_plug_ovs/ovs.py:124-126`; use an invocation-owned
plugin/backend adapter, not a monkeypatch of the shared plugin.

Concrete OVS hazards and bounded seam:

1. `SP/vif_plug_ovs/ovsdb/ovsdb_lib.py:70-84,110,200,242-250` uses transactions
   and command.execute with default `check_error=False` in important writes.
   `impl_vsctl.py:98-110` suppresses execution exceptions when false. Native
   `SP/ovsdbapp/backend/ovs_idl/transaction.py:51-65,90-138` also suppresses
   errors with that default. A normal plugin return can therefore hide failure.
   Supply strict transaction/command defaults at the owned backend seam.
2. Native IDL `Transaction.commit:51-59` queues work then times out waiting for
   results without canceling it. `do_commit:74-138` retries `TRY_AGAIN`.
   `SP/ovs/db/idl.py:1213-1216,1783-1798,1991-1998` shows TRY_AGAIN includes
   connection loss/outstanding transactions, not merely a definite optimistic
   conflict. A later successful retry cannot prove the earlier request settled.
   The token backend needs a bounded transaction implementation which does not
   resubmit ambiguous TRY_AGAIN (conservatively retain on any TRY_AGAIN if the
   reason is unavailable). Queue timeout retains the grant; do not cancel it
   by simply losing the transaction reference. No owner transfer while queued
   work might execute. This uses the existing plug/commands, not a new VIF
   topology implementation.
3. For configured vsctl backend, preserve that choice and command semantics;
   make errors strict and retain on timeout. Do not silently switch the host
   between native and vsctl as a workaround. os-vif configuration supports both
   via `ovsdb/api.py:18-29`.

`SP/vif_plug_ovs/linux_net.py:72-85` creates a veth pair by first deleting names,
then adding and configuring it. This is normal multi-step helper behavior, not
rollback-on-error; whole-helper partial failure stays unresolved. Do not replay
the entire plug after uncertainty. `SP/vif_plug_linux_bridge/linux_bridge.py:102-130`
calls ensure-bridge helpers and has no-op unplug. Its linux_net commands are
ordinary processutils operations; preserve successful behavior, retain partial
errors. Legacy Nova VIF fallback paths (e.g. midonet/iovisor/ib_hostdev catches in
`vif.py:670-687,770,801-822`) can also suppress failures: conversion to os-vif
must not be assumed universal. Wire strict token error propagation at actual
fallback call sites or name them as incomplete coverage before activation.

## Limits, tests to request, and handoff

The concrete gap is **public-API-only wrapping is insufficient** for installed
iSCSI retry/cleanup and OVS native transaction behavior. Neither exposes all
needed single-attempt/retain options. Small version-scoped Nova-side owned
adapters/subclasses at the seams above are a bounded integration option; an
upstream dependency API addition would be another. Do not pretend executor
injection or `os_vif.plug` try/except solves both. If Task5a2 scope excludes
these narrow private seams, iSCSI/encrypted volume attach and native OVS NIC
plug cannot be declared safely covered; raise that decision before coding.
No required ordinary successful functionality was found inherently impossible
with these bounded seams. Qualification against other installed/deployed
connectors/plugins remains explicit, not inferred from this limited audit.

Request focused adapter tests, not a backend rewrite:

* normal encrypted/iSCSI/FC and OVS/LinuxBridge success keeps existing payload,
  discovery, multiattach and VIF behavior;
* first mutating timeout followed by a tempting library retry never sends the
  second mutation; caught inner error cannot yield a confirmed helper;
* iSCSI failed connect/symlink does not invoke force cleanup; worker scope is
  shared and a late worker cannot clear uncertainty;
* failed LUKS probe never formats, and format/close do not retry invisibly;
* Neutron admin and user clients, Placement Proxy, both OVS backends: strict
  per-invocation options, no change to concurrent unscoped clients/plugins;
* OVS queue timeout/TRY_AGAIN and swallowed-unbind failure retain admission;
  delayed completion cannot authorize a replacement owner;
* separate-session first-LUN admission stays blocked during each unresolved
  helper, including after caller timeout; a complete protected receipt permits
  only the normal atomic finish path. Observational reconcile cannot settle
  an unresolved remote request.

These checks extend5a2 acceptance. They do not restart the eight Task5 units,
add speculative writers to5a1, or claim full Task5/Task6 recovery is complete.
