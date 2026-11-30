# Task5h completed-topology HA Implementation Plan

> **For agentic workers:** Implementation requires controller source release;
> then use superpowers:executing-plans or the controller's already selected
> execution method. No implementation or delegation is authorized by this file.

**Goal:** Preserve completed managed LUN topology through qualified same-cell
evacuation, prevent every old-source writer from regaining authority, and hand
uncertain operations to bounded Task6 recovery.

**Architecture:** Extend the existing durable lifecycle admission and migration
record with exact source/destination bindings and protected cleanup references.
Use existing Masakari/Ironic operational fencing and etcd coordination without
reinterpreting them as stronger UNKNOWN settlement evidence. Reuse5b startup,
5c target/identity and5a2 native scopes; recovery owns incomplete old effects.

**Tech Stack:** Nova API/conductor/OVO/cell DB, compute resource tracker,
libvirt/KVM, Cinder attachments; read-only Masakari PowerOps source input.

**Spec:** task-5h-brief.md; approved plan and design linked there;
task-6-preparation.md including its user-confirmed ecosystem and client handoff.

## Global constraints and provenance

- Preparation only, 2026-11-12. Accepted base is
  `e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`. The active storage5a2s writer owns
  changing source; named seams below are navigation, not frozen interfaces.
- Only task-5h-brief.md and this ignored file are authored. No source/test/index/
  HEAD edits, suites, installs, commits, native calls, cloud/power or child agents.
- Masakari input is read-only
  `/Users/dmitry/Desktop/debug/consul-ha-investigation/masakari-pvs_1.0.1`.
  `IronicPowerClient.fence()` sends power-off and must never be invoked by this
  preparation, LUN hotplug or Task6 recovery.
- Completed topology HA retains existing operational source-down/fencing policy.
  UNKNOWN takeover additionally requires exact executor exclusion and settlement
  of every outstanding effect. Lack of that stronger proof does not permanently
  reject completed-topology HA.
- Compute SQL remains disabled; changes use versioned OVO/conductor. No DB
  transaction spans Cinder/libvirt/network/Placement/native reads or writes.
- Persisted topology includes ordinary devices and retained empty controllers;
  `delete_on_termination=false`, saved WWID and canonical machine survive HA.
  New attach disabled must retain guard, restore, detach and recovery support.
- No generic `fence=True`, caller evidence JSON, force-clear, guessed operation
  receipt, new fencing service, lease-timeout takeover or hidden retry.

## Review focus

1. Masakari resets a non-null task before evacuation: open LUN/ordinary authority
   must survive that API call; test in Step1.
2. Source returns while destination has prepared storage but host still names
   source: startup must consult admitted destination authority; test in Step4.
3. Target BDM now holds a different attachment: old-source cleanup must never
   read/use it as its own storage authority; test in Steps3–4.
4. Native call succeeds but receipt/host publication reply is lost: replay must
   not reconnect/spawn/delete again; test in Steps2–3 and Task6 handoff.
5. A healthy etcd owner and repeated cached Ironic power-off do not settle a
   remote Cinder call or prove current hardware exclusion; test in Step5.

## Concrete ecosystem seams and their limits

| Existing source | Bounded implication |
| --- | --- |
| Masakari `engine/drivers/taskflow/driver.py:execute_host_failure` (~181) | Creates PowerOpsCoordinator with notification UUID, holds exact host lock around host flow. This serializes cooperating host-recovery flows; it is not a Nova generation or physical exclusion receipt. |
| `engine/drivers/taskflow/base.py:validate_powerops_host_flow` (~197) | Requires disable, ironic_fence, preparation and evacuation tasks; fence is pre-stage, outside reserved-host retry. Preserve existing power policy and flow ordering. |
| `powerops/coordination.py:_Etcd3GWLockHealthProbe.assert_owned`, `PowerOpsCoordinator.assert_healthy/lock` | etcd3gw distributed+linearizable backend and value comparison check this coordinator's live lock UUID. Lease loss refuses further cooperative progression but cannot retract a sent call, stop QEMU or settle Cinder. |
| `powerops/ironic.py:_validate_node/_result/fence` | Exact-name single enrolled node; manageable/noop/no error/nonconflicting target; fence may request off and polls stable off. `_result` contains node id/name/state only: no fence operation/generation/hardware observation timestamp. |
| `engine/drivers/taskflow/powerops.py:IronicFenceTask.execute/_wait_for_nova_down/revert` | Runs fence, then checks Nova disabled/down. Stored result is explicitly historical, including failure/revert. A fresh Ironic GET can still expose cached conductor state. |
| `host_failure.py:_evacuate_and_confirm` (~230), `_evacuate_vmoves_serial_powerops` (~405) | Locks server, may reset pending state, evacuates, polls moved host/task_state=None/expected vm_state, serializes under global evacuation lock. VM move success is control-plane completion, not per-LUN WWID or pending-effect proof. |
| `masakari/compute/nova.py:evacuate_instance/reset_instance_state` (~198) | Calls ordinary Nova servers.evacuate and reset_state. No protected fencing receipt crosses this boundary today. |

Smallest future stronger-proof integration seam: retain a protected, correlated
result in the existing IronicFenceTask execution/notification context and pass
an opaque reference with the existing vmove→Nova evacuation/recovery admission.
Nova resolves it through a trusted read-only integration and binds exact
notification/vmove, instance, source host/node/cell, Nova owner generation and
Ironic enrolled node identity. Reference validation must establish which native
power request completed, authoritative hardware observation provenance and
continuing exclusion/restart prevention for that source generation. The existing
`_result`, request_id, updated_at or repeated get_node alone cannot populate this
proof. Need a qualified existing Ironic driver/conductor/BMC completion contract;
its deployed provider is not present in these inputs. Do not fabricate it by
adding fields locally. This is the specific limit for unavailable-source UNKNOWN
takeover, not a required redesign or prerequisite for ordinary completed HA.
It still would not settle remote Cinder/export effects or API workers elsewhere.

## Nova path and exact hazards

| Existing seam | Necessary consumer behavior |
| --- | --- |
| `compute/api.py:API.evacuate` (~5949) | Checks compute service down; sets REBUILDING with save(expected_task_state=None); creates accepted EVACUATION migration and invokes recreate. Atomic managed admission must precede those writes and all subsequent effects. Down check alone is not fencing evidence. |
| `conductor/manager.py:rebuild_instance`, `_allocate_for_evacuate_dest_host` (~1204/1161) | recreate means evacuate; forced host directly claims allocations; scheduled branch replaces network request_level_params then selects. Use5c approved candidate-only selection and reapply root requirement; qualify exact cell/provider/service/native target before claim or ARQ/network work. Missing managed migration is an error, not legacy fallback. |
| `compute/rpcapi.py:rebuild_instance` (~1123) | Existing versions drop unsupported target_state/reimage fields. Managed authority must have a hard capability floor and never be silently stripped in the downgrade chain. Unmanaged wire behavior remains compatible. |
| `compute/manager.py:rebuild_instance`, `_do_rebuild_instance_with_claim`, `_do_rebuild_instance` (~3812/3986/4025) | Destination receives source-owned Instance; destination resource claim/migration context precedes network and storage. Receiving-side fresh admission must explicitly authorize this target while instance.host is still source. Normal LUN same-host/ACTIVE checks must not be weakened. |
| `_do_rebuild_instance:detach_block_devices` and `_rebuild_default_impl` (~4150/3714) | Precreates attachment, detaches old, updates BDM then `_prep_block_device` reconnects and spawn follows. Legacy helper can retry/cleanup and ordinary saves lack lifecycle authority. Replace managed branch with scoped exact bindings and receipts. |
| `virt/block_device.py:DriverVolumeBlockDevice._do_detach` (~514) | Remote rebuild skips source driver_detach yet still deletes old Cinder attachment; hence no local source disconnect proof. Legacy missing attachment/connector fallbacks must not apply to managed HA. |
| `compute/resource_tracker.py:finish_evacuation` (~2116) | Under COMPUTE_RESOURCE_SEMAPHORE applies migration context, saves host/node/compute_id, drops context, marks migration done. Couple managed publication to durable completion/ownership rather than independent unrestricted saves. |
| `compute/manager.py:_destroy_evacuated_instances` (~775) | Reads accepted/pre-migrating/done migrations, loads CURRENT BDI, destroys local domain, removes source provider allocations and marks completed even after logged allocation removal failure. Managed cleanup needs snapshot and accountable result. |
| `init_host/_init_instance/_resume_guests_state`; libvirt `init_host/_register_undefined_instance_details` |5b must cover metadata repair before manager startup and all resume/delete/task-clear paths, not only a late host comparison. Native daemon autostart is outside these Python guards. |

## One bounded admission and handoff contract

Extend the reviewed5e lifecycle form of the existing device-mutation admission,
not a second HA workflow engine. Current `device_mutation_contract.FLOWS` only
lists volume_attach, volume_detach and lifecycle_stop; evacuation support is
prospective. Final method/version names follow reviewed5a2/5e, not an arbitrary
new service number. The following exact data and transition semantics are
required regardless of naming:

| Protected record part | Required contents |
| --- | --- |
| Intent and owner | Immutable instance/project/source cell, action=evacuate, migration UUID, original source host/node/compute identity, executor/owner generation, admitted instance/task and topology revisions, requested target state and existing operational HA context. |
| Source snapshot, captured before target work | Every volume's BDM UUID, volume UUID, old attachment ID, full protected source CI/connector authorization, saved whole-device WWID and topology allocation identity; source-only cleanup resource/attachment references and source provider identity. Snapshot must remain usable after BDM rebinding. |
| Destination grant | Exact target host/node/cell/root provider, compatible service/RPC, validated canonical machine/image/flavor/layout, target generation and sealed source→destination transition. No token-free destination route. |
| Destination bindings/results | Per-volume target attachment ID and authorized CI/transport set; protected confirmed outputs from create/update/connect/complete and local BDM writes, scoped native worker settlement; no stale source attachment substitute. |
| Completion and cleanup | Exact frontend/physical/domain invariant, destination publication receipt and separate source cleanup progress. Migration done means destination published; completed requires accounted source cleanup. Source cleanup cannot release destination admission/history. |

Historical attach operation host fields remain history; do not rewrite all old
journals as though they executed on the destination. Current instance ownership,
topology authority and future admissions follow the destination generation.
All source snapshots are protected storage data, not tenant status/log payloads.

Required state boundaries, implemented with purpose-specific DB/OVO operations:

1. **Admit:** common instance barrier then topology/admission locks; reject active
   operation/open managed ordinary mutation; check fresh completed binding;
   record source snapshot + migration/action identity and REBUILDING authority.
   Source is already operationally fenced/down, not contacted to take a snapshot.
   Cinder reads and verification run outside transaction; commit rechecks exact
   revision/binding so stale reads cannot authorize target work.
2. **Grant destination:** after read-only target qualification, CAS expected
   admission generation/revision and exact target. This grant blocks old-source
   startup despite instance.host still naming source. Only one receiver claims;
   duplicate delivery reads receipt. Task state never becomes temporarily NULL.
3. **Prepare bindings and regenerate:** scoped single-attempt target attachment
   creation and source attachment retirement preserve normal Cinder semantics;
   explicit source/target overlap is migration-owned, not global uniqueness or
   arbitrary multiattach. Old source I/O is excluded by operational prerequisite.
   Source retirement UNKNOWN blocks target progression; target create UNKNOWN
   cannot be guessed from a unique current row. Bind new attachment/CI only by
   local purpose-specific receipt. Invoke5c whole-device saved-WWID validation
   after connect and before any domain use, preserve whole-guest frontend.
4. **Spawn and publish:** receiver authority checked before actual spawn; native
   uncertainty retains guard. Verify target state and full LUN invariant, then
   guarded local completion under RT semaphore publishes host/node/compute_id,
   destination topology/bindings and migration done in one consistent authority
   boundary. If storage is split across existing local transactions, receipts
   and guard must make partial state non-actionable until the final publication;
   no unlocked interval or generic Instance.save bypass. Receipt loss is observed,
   never an instruction to spawn again.
5. **Source cleanup:** separate restricted authority permits only old local
   domain/resource cleanup from pre-move snapshot. Existing evacuation cleanup
   may destroy old local domain under lifecycle policy; recovery itself never
   powers it off. Confirm no old-domain I/O before local storage disconnect.
   If old attachment was already retired, do not delete it a second time; if
   still legitimately pending, only its exact settled identity may be retired.
   Target attachment/CI/volume never enters source cleanup. Preserve snapshot on
   unknown/failure; remove only source provider allocation and acknowledge its
   result before completing cleanup. Missing snapshot refuses storage cleanup.

Destination failure after dispatch is not permission to restore old source
ownership or try a different target. Safe pre-dispatch refusal can cancel its
own admission with checked no-inflight semantics; any confirmed resources need
their explicit disposition. Rebuild fallback and general exception handlers
must not reset task/error/host or clean attachments outside this authority.

## Sequential implementation and exact tests after source release

Each step is an independently reviewable change to the existing lifecycle
contract. Tests listed below are proposed test names, not claims they exist.
Use actual DB/OVO peers and effect counters; mock only the external boundaries.

### Step1 — admit completed evacuation and reject uncertainty

**Files:** `nova/compute/api.py`, `nova/db/main/device_mutation.py`,
`nova/compute/device_mutation_contract.py`, `nova/objects/device_mutation.py`,
the existing lifecycle repository; tests in `compute/test_compute.py`,
`db/main/test_device_mutation_v2.py`, `db/main/test_device_mutation_concurrency.py`,
`objects/test_device_mutation.py` under `nova/tests/unit/`.

**Consumes:** completed topology/BDM,5e lifecycle admission and source-down check.
**Produces:** exact admitted intent/source snapshot and migration reference above.

- [ ] RED: `test_managed_evacuate_admission_both_orders` races ordinary/LUN
  admission with evacuation in separate sessions; exactly one wins before effects.
  `test_reset_state_cannot_clear_unknown_for_masakari` preserves old task, owner,
  active pointer and phase history; zero evacuation dispatch/storage calls.
- [ ] Implement admission and snapshot CAS; no blanket managed-VM reset bypass.
  Test ACTIVE/STOPPED/ERROR accepted lifecycle states without relaxing normal
  hotplug ACTIVE predicates; open UNKNOWN still refuses in every allowed state.
- [ ] GREEN and OVO roundtrip tests; missing migration/DB error fail closed;
  unmanaged evacuation unchanged. No source snapshot from a target-mutated BDM.

### Step2 — qualify and claim the destination

**Files:** `nova/conductor/manager.py`, `nova/compute/rpcapi.py`,
`nova/compute/manager.py`; tests `conductor/test_conductor.py`,
`compute/test_rpcapi.py`, `compute/test_compute_mgr.py`.

**Consumes:** Step1 intent;5c staged scheduler/preflight contract.
**Produces:** exclusive receiver grant with exact target and protected references.

- [ ] RED: `test_managed_evacuate_forced_and_scheduled_target` succeeds same-cell
  with no destination domain. Parameterize wrong cell/root provider/machine,
  stale trait, old service/RPC and delayed foreign target: zero allocation writes,
  ARQ/network mutation, Cinder/connect/spawn on incompatible target.
- [ ] Implement receiver-grant handoff and strict old-RPC refusal; preserve root
  requirement after networking request_level_params replacement. Candidate-only
  scheduler response carries unclaimed allocation request/version; no legacy
  fallback. Successful normal claim still uses consumer-generation checks.
- [ ] GREEN: real serialization/replay test shows one receiver owner and no
  redispatch after lost claim reply; unmanaged downgrade tests retain old behavior.

### Step3 — scoped storage, topology and publication

**Files:** `nova/compute/manager.py`, `nova/compute/resource_tracker.py`,
`nova/virt/block_device.py`, lifecycle scoped adapters and5c libvirt consumers;
tests `compute/test_compute.py`, `compute/test_resource_tracker.py`,
`virt/test_block_device.py`, `virt/libvirt/test_driver.py` and repository tests.

**Consumes:** exact receiver/source snapshot,5a2 scopes/settlement,5c binding/WWID.
**Produces:** verified destination completion and guarded ownership publication.

- [ ] RED: `test_managed_evacuation_rebind_preserves_topology` uses stateful
  attachment/device peers: new attachment, same saved WWID on new path, stable
  controller/alias/PCI/SCSI/boot layout, retained controller, one spawn, target
  ownership/BDM agreed; run with new attach off and supported target states.
- [ ] RED failures: wrong WWID has zero spawn; unknown source-delete/target-create/
  update/connect/complete/spawn has no retry/automatic cleanup/alternative target;
  changed authoritative BDM/revision cannot save CI. Count every external attempt.
- [ ] Implement scoped managed branch and RT-semaphore-compatible publication.
  Preserve original source snapshot and detach retention; no volume deletion.
- [ ] GREEN: `test_managed_evacuation_publish_lost_reply` and queued old local
  writer prove exact receipt replay with zero second spawn, no stale host/BDM/
  topology write and no intermediate unguarded state. Verify full terminal
  invariant before task clear, including requested STOPPED semantics; explicit
  lifecycle power behavior is separate from hotplug/recovery.

### Step4 — all-writer startup refusal and source-only cleanup

**Files:** `nova/compute/manager.py`, `nova/virt/libvirt/driver.py`, lifecycle
cleanup repository; tests `compute/test_compute_mgr.py`, `compute/test_compute.py`,
`virt/libvirt/test_driver.py`, DB concurrency/OVO tests.

**Consumes:**5b fresh startup admission, source snapshot, destination publication.
**Produces:** accounted old-source cleanup without target authority mutation.

- [ ] RED: `test_returning_source_before_during_after_handoff` injects source
  startup at all three boundaries using a stale supplied Instance: no metadata
  repair, state clearing, retry-delete, mount, VIF, reboot/unpause/resume/start or
  current-target storage action from old owner. Test feature-disabled path too.
- [ ] RED: `test_evacuated_cleanup_uses_only_source_snapshot` observes target
  BDM/attachment already replaced; source destroy/disconnect sees original CI
  only and leaves target/history intact. Missing snapshot, wrong generation,
  source-provider mismatch, uncertain native cleanup or allocation removal false
  preserves pending cleanup and never writes migration completed.
- [ ] Implement restricted cleanup; target ownership remains valid while source
  cleanup is pending. Test source-local absence as a read outcome, not global
  storage deletion proof. Lost cleanup response cannot cause duplicate delete.
- [ ] GREEN with5b startup regressions. Document operational native libvirt/QEMU
  autostart/restart prevention separately; Python guard tests do not prove it.

### Step5 — concrete Task6 handoff, with positive cases

**Files owned by Task6:** `nova/compute/lun_hotplug.py`, repository/OVO/DB,
recovery-only libvirt readers, admin API/schema/policy and
`tools/lun-hotplug-client`;5h consumes their final accepted interfaces.

**Consumes:** exact retained operation/token/migration, source/destination
bindings, immutable phase seals/results, Task6 trusted assessment and action key.
**Produces:** either explicit still-blocked reason or exact verified completed
attached/detached invariant and generation handed to a separately admitted HA
action. Cross-host recovery cannot just assign operation.host to destination.

- [ ] RED positive: confirmed live attach + NOT_SENT config/completion resumes
  only config/completion; confirmed live detach resumes config/removal; partial
  controller and local DB barrier cases succeed as specified in Task6 prep.
  All-confirmed lost finish closes once. Preserve old seals/phase history and
  hydrate protected phase_results; never call initial attach/detach or planner.
- [ ] RED negative: historical Ironic dict, repeated cached GET, etcd lease loss,
  unrelated node/generation, missing unavailable-host proof or pending Cinder
  effect cannot authorize UNKNOWN transfer. Qualified local boot/exclusion may
  settle only its scoped local effect, never remote/backend work.
- [ ] Implement/consume explicit recovery assessment with separate executor
  exclusion, per-effect settlement and resource outcome. Recovery linked child
  transfers guard atomically; old generation callbacks reject. Stopped-domain
  recovery verifies stopped invariant without starting it; HA later owns start.
- [ ] GREEN: admin action idempotency/expected_revision, no secret serialization,
  client lost-response/linked-child behavior. A successful local positive must
  coexist with explicit blocked remote UNKNOWN cases; no blanket rejection.

Focused runner, after source release only (choose exact new test identifiers
first, then affected existing modules; this preparation ran neither):

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.db.main.test_device_mutation_v2 nova.tests.unit.objects.test_device_mutation
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_compute_mgr nova.tests.unit.compute.test_resource_tracker nova.tests.unit.compute.test_rpcapi
.venv/bin/python validation/run-unit.py nova.tests.unit.conductor.test_conductor nova.tests.unit.virt.test_block_device
```

Use validation/README.md and final5a2 report for exact environment and narrow
libvirt/LUN selections. Do not add synchronous tpool mode to prove concurrency;
native worker and independent-process tests require their qualified runner.
Review every implementation unit before a later owner builds on its contract.
No broad suite, dependency or environment change is implied by this plan.

## Genuine unresolved contract decisions / qualification limits

1. Final5a2/5e lifecycle form, wire/service version and CI/local publication
   methods must be frozen after their review;5h supplies the required exact
   data/transitions above, not a parallel schema or arbitrary version number.
   Candidate-only target staging is already controller-approved, not pending.
2. Existing Masakari→Ironic/etcd mechanisms are confirmed. The remaining stronger
   proof question is the deployed Ironic/native completion and continuing
   exclusion contract, and the smallest protected reference handoff at existing
   FenceTask→vmove→Nova seams. Current supplied code does not provide it.
   Unavailable-source UNKNOWN takeover remains specifically unqualified until
   that contract is available; completed-topology operational HA remains required.
3. Remote Cinder/backend UNKNOWN settlement is a separate missing native
   contract. Source power exclusion, etcd ownership and target observed rows
   cannot supply it. Ship explicit reasons plus Task6 confirmed-prefix/local
   positives rather than inventing receipts or dropping recovery altogether.
4. Runtime qualification must prove actual node identity, BMC observation,
   source restart/autostart exclusion, shared UUID-lock mount, native worker
   settlement, FC/iSCSI/SAN WWID identity and lifecycle failure cases. This source
   preparation and eventual local test pass do not certify deployed HA.
