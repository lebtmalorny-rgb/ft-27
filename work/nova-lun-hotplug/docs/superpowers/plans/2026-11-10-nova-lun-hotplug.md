# Nova PVS LUN hotplug implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Attach and detach a Cinder-managed whole FC/iSCSI LUN to a running VM, creating a virtio-scsi controller when possible, with durable recovery and stable topology across the supported same-cell lifecycle.
**Architecture:** Cell database admission/journal; a pure topology planner and libvirt effect adapter; a compute coordinator using existing Cinder/os-brick interfaces; versioned API/RPC and lifecycle guards.
**Tech Stack:** Nova PVS baseline fab4aa5258919dc40dc08a003fc5bbfeb884c179, Python 3.11, SQLAlchemy/Alembic, oslo.versionedobjects, libvirt/QEMU.
**Spec:** /Users/dmitry/Desktop/cinder/docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md

## Global Constraints

- Hotplug and recovery must not automatically shut down, reboot, reset or pause the VM, or hot-unplug a controller. Explicitly requested lifecycle operations retain their native power semantics.
- A DISPATCHED/UNKNOWN physical effect is never replayed. Preserve transport, BDM and attachment while QEMU may use the disk. Persist intent before effects.
- A VM has one durable active operation. Admission, ownership and revision updates are atomic. Timeout/heartbeat expiry never proves fencing.
- Preserve existing disk/controller addresses. Feature disabled by default; KVM x86_64, single attach whole FC/iSCSI devices only. No encryption, multiattach, PR, partition/LVM/dm-crypt or arbitrary host path API.
- Old API disk/cdrom semantics remain. Disabling the flag does not disable safe detach, recovery or restoration of existing topology.
- Same-cell lifecycle support and migration target qualification are part of completion. Cross-cell transfer must reject managed topology before effects.
- Source archives and neighboring repositories are read-only inputs. Work only in this independent clone. Local tests do not prove SAN/QEMU/guest or HA acceptance.
- New API version is PVS 2.108, following local 2.107. Upstream history checked 2026-11-10 did not publish 2.107/2.108; document this as fork semantics, not upstream Epoxy support.

## Review Focus

1. Concurrent admission and lifecycle state update cannot both win (Tasks 1, 5).
2. A process dying after journal dispatch but before a call cannot authorize a retry (Tasks 1, 3, 6).
3. Detach timeout, partial XML and lost Cinder completion never invoke unsafe cleanup (Tasks 3, 6).
4. Root/CD-ROM/NIC/controller addresses survive regeneration and migrations, and unsupported destinations fail before source effects (Tasks 2, 5).
5. Idempotency and read/admin policy cannot leak operation or attachment data across project/instance boundaries (Tasks 1, 4, 6).

## Task 1: Durable topology and operation repository

**Files:** create `nova/db/main/lun_hotplug.py`, `nova/objects/lun_hotplug.py`, one Alembic revision following 485227e1f6a1, `nova/tests/unit/db/main/test_lun_hotplug.py`, object tests; modify models.py, objects/__init__.py and exception.py.

**Interfaces:** Database repository operates on real cell context/session. `admit(context, instance_uuid, project_id, volume_id, kind, request, idempotency_key, host, task_state)` returns `(operation_dict, replay_bool)`. Returns exact original operation on same scoped key and request, including terminal history, before admission checks; conflicting payload 409-class exception. Lock instance and topology row; atomically acquire expected task_state None, instance host and ACTIVE for attach/detach. New operation UUID generated internally. Empty topology is schema_version 1, revision integer, controllers list, allocations dict, active_operation_id nullable. `get_operation(context, operation_id)`, `get_topology(context, instance_uuid)` read durable state. `claim(context, operation_id, expected_revision, host, executor_id)` claims once; cannot transfer by lease expiry. `update(context, operation_id, expected_revision, changes, topology=None)` uses CAS, permits only mutable observations/status/phase/resource identifiers and validates legal phase transitions. `dispatch(context, operation_id, expected_revision, phase, owner)` atomically writes NOT_SENT->DISPATCHED, validates owner/instance host/task_state. `confirm(...)` and `unknown(...)` never reset phase to NOT_SENT. `finish(...)` permits terminal state only with no unresolved dispatched/unknown phases; releases only its own task state/guard. Repository never performs external effects.

Operation stores immutable normalized request JSON+SHA256, kind/volume/project/instance/key, created timestamps, revision, owner host/executor/generation, status, current phase, phases JSON, safe reason_code, observations JSON, BDM/attachment IDs and recovery linkage. UUID keys validated by API later; uniqueness on project/instance/idempotency key prevents changed volume/kind reuse. No FK cascade deleting history with VM. Topology must validate unique controller index/alias/PCI and SCSI allocation tuples before CAS. Resource IDs can be populated once, cannot be swapped silently. `InstanceLunTopology`/`VolumeHotplugOperation` versioned objects encapsulate repository with remotable methods; no downconversion silently loses fields. Distinct named Nova exceptions for conflict/not found/unsupported.

- [ ] Write DB tests using Nova SQLite fixture for idempotent replay, changed payload conflict, concurrent/stale revisions, host/task-state rejection, durable restart reread, irreversible dispatch, safe finish, retained history and unique addresses. Run before implementation; expected missing repository behavior.
- [ ] Implement models, migration, repository and objects with focused tests passing.
- [ ] Run migration model comparison/object tests where available. Expected no new schema mismatch or object serialization loss.
- [ ] Commit scoped files; report tests and unresolved environment limits.

## Task 2: Topology planning and libvirt XML

**Files:** create `nova/virt/libvirt/lun_topology.py`, corresponding `test_lun_topology.py`; modify config.py, volume/volume.py, driver.py only focused storage regeneration hooks; tests for config/volume/storage generation.
**Interfaces:** pure `plan(live_xml, persistent_xml, topology, volume_id, bdm_uuid)` returns updated topology and controller/disk allocation; raises Unsupported/Conflict before mutations. Planner chooses retained managed controller first, otherwise dedicated virtio-scsi controller. Adopt existing only when all its addresses are explicitly persisted. Use complete device occupancy across live/persistent XML and DB. Strict matching machine UUID/type, all existing addresses, controller model and live/persistent agreement. Reserve PCI only from known hotpluggable i440fx slots or empty existing q35 root-port downstream bus, preserving all prior addresses. Fail conservatively on unknown topology. Store standard disk alias and SCSI tuple; no hostpaths. `apply_config(guest_storage_config, topology, bdms)` preserves existing devices/addresses and appends managed controllers, including empty ones; enforces consistent device identity. No autostart or hot-unplug. For managed guest regeneration, assemble once with deferred volume placeholders, validate the full prospective topology before connects/BDM saves, then replace every placeholder with real backend config preserving boot/address settings; no placeholder may escape. Do not build the whole guest twice.
- [ ] Tests first: existing managed reuse, new controller, busy PCI/root ports, root/CD-ROM units occupied, sparse controllers, conflicting XML, duplicate/reserved addresses, full target/unit space, roundtrip stable addresses.
- [ ] Add #2127196 regression: LUN suppresses blockio and serial; ordinary disk retains both. Observe failure then fix.
- [ ] Build XML with stored controller index/bus/target/unit instead of unconditional controller zero. Integrate regeneration for reboot/start and existing managed topology; tests prove preservation and no image mutation.
- [ ] Run focused config/volume/driver tests and commit.

## Task 3: Compute coordinator and libvirt effect adapter

Execute this task as three sequential implementation and review units. Task 3
is complete only when all three units and their integration tests pass:

1. **3a — native intent and Cinder calls:** seal immutable phase intents in the
   journal before dispatch, expose object methods, and add a Cinder path with
   single-attempt mutations plus a real volume-type UUID read.
2. **3b — native adapter and device validation:** read-only whole-device
   identification, explicit live/config libvirt calls and observations, and
   storage connection primitives without implicit cleanup.
3. **3c — coordinator and compute contract:** integrate the preceding units
   with the durable repository, BDMs, configuration and versioned RPC; exercise
   the complete attach/detach failure-injection matrix.

**Files:** create `nova/compute/lun_hotplug.py`, `nova/virt/libvirt/lun_hotplug.py`, `nova/privsep/lun_hotplug.py` as needed; modify manager.py/rpcapi.py/driver.py/task_states.py/conf/compute.py/service.py; add unit tests.
**Interfaces:** `execute(context, operation_id, instance)` on compute locks instance UUID, claims owner, checks real RUNNING KVM x86_64 domain and driver support, then dispatches journaled phases. RPC sends only operation ID and instance using a new minor RPC version and service version. Each side effect journaled before invocation, persisted result/observation before advancing. BDM creation and Cinder attachment identity recovered by read-only lookup on lost response. Connect uses existing Cinder attachment_update and os-brick, saves connection_info before QEMU; verify actual entire FC/iSCSI block device and expected identity using privileged read-only sysfs inspection. Reject partitions/LVM/dmcrypt/loop/files; validate multipath slaves and WWID. Cinder type UUID allowlist is config-gated, actual protocol checked again.
Attach order: BDM/attachment -> controller live -> controller persistent -> map/connect/validate -> disk live -> disk persistent -> Cinder complete -> verified finish. Detach: disk live request and completion observation -> persistent absence -> disconnect -> attachment delete -> BDM delete/address release -> finish. Never call legacy exception cleanup for these operations. Exceptions after any dispatch preserve operation and guard. Fail without effects can finish failed. Native reads are separated from writes, do not catch unknown as absence.
- [ ] Tests first with stateful external fake and real repository: attach/detach phase order, controller reuse, running checks, enable/type/protocol/device validation and timeout after every effect. Assert externally observable preserved resources, no VM power action and no effect replay.
- [ ] Implement coordinator, driver adapter and RPC/config support; enable defaults false and allowed types empty. Persistent guarded operations remain manageable when disabled.
- [ ] Verify BDM/attachment cleanup not reached on partial attach/detach or lost complete response; run related regression tests, commit.

## Task 4: Public API and client

**Files:** schemas/volumes.py, volumes.py, API version history/max, routes.py, new operation controller/schema/policy, compute/api.py adapters, CLI tools and API/unit tests.
**Interfaces:** PVS microversion 2.108 accepts `device_type=lun` and omitted/scsi bus only, rejects delete_on_termination true. Existing POST 200/DELETE202 return operation header and Location. GET operation is side-effect free, project+instance authorization and sanitization; attachment GET/list include type/bus/latest operation. Idempotency key UUID replay even after completion; changed request conflict. Delete chooses managed LUN path from stored topology regardless microversion. CLI extension uses normal endpoints with preserved key and `--wait`; no fallback disk. Request quota/policy/volume owner check before journal; old compute rejected.
- [ ] Tests first for versions/bus/flags, old disk/cdrom behavior, headers, history after detach, crossproject and crossinstance lookup, repeated key conflict and safe oldversion detach.
- [ ] Implement controller/schema/routes/policy/views and compute API; use returned operation in HTTP response without synchronous physical waits.
- [ ] Provide installable OSC plugin or clearly packaged CLI wrapping existing add/remove volume contracts and operation polling; tests with HTTP transport doubles, no real cloud access.
- [ ] Run relevant API/policy/client tests and commit.

## Task 5: Lifecycle, scheduler and startup integration

**Files:** compute API/manager, libvirt driver, conductor migration tasks, scheduler request filters, compute traits/capabilities, appropriate tests.
**Interfaces:** One shared guard checks durable active operation and topology; invoke for all mutating VM lifecycle/device paths including force-delete and startup cleanup. Acquire through same instance task_state transaction semantics to prevent guard check races. Target compute requires new service contract + custom Placement trait and driver preflight; validate direct target paths too. Persisted topology restored on reboot/start/rebuild/rescue/shelve/unshelve and same-cell migration/resize with stable addresses and rollback. Cross-cell rejected before effects. Evacuation completed topology only after existing fencing/source-down requirements; unknown operations block until recovery. Do not change unrelated power or storage policy.
- [ ] Tests first: admission versus lifecycle races, bypass task-state paths, startup preserves unknown task/guard, feature-disabled boot/detach, target unsupported/cross-cell reject, confirmed/reverted resize and live migration topology preservation, HA owner change and stale source refusal.
- [ ] Integrate guards and target/preflight contracts. Reject unsupported machine/image changes early with explicit reason.
- [ ] Run lifecycle/scheduler regression selections, commit.

## Task 6: Administrative reconciliation and recovery

**Files:** operation controller/schema/policy, coordinator/repository recovery methods, tests.
**Interfaces:** admin `reconcile`, `resume`, `recover` actions require expected_revision and idempotency key. Reconcile read-only native observations can confirm proven effects and finish proven terminal state; cannot replay. Resume only unsubmitted phases after positive executor retirement and no pending native effects, never heartbeat inference. Recover attached/detached creates immutable linked new operation and atomically transfers guard; no simultaneous recovery. Old phases remain unchanged. Native late effect uncertainty blocks mutations until explicit, verifiable maintenance/fencing evidence; no user bool bypass. Keep live controllers. Original attach recovered detached records failed with confirmed compensation.
- [ ] Tests first: partial live/persistent recovery each direction, late old worker, stale revision, unauthorized admin, stopped source not proven fenced, repeated recovery key, controller partial state, missing attachment identity and reconcile without mutation.
- [ ] Implement read-only observations, guarded recovery planning and executor exclusion evidence; no SQL manual cleanup required.
- [ ] Run failure-injection matrix and commit.

## Task 7: Verification, packaging and handoff

**Files:** operator documentation, release note, qualification matrix, validation reports and patch package in workspace.
- [ ] Run all added tests and directly affected regression suites, SQL migrations and object/service version hashes. Expected pass or explicitly recorded platform/dependency limitations, never fabricated success.
- [ ] Attempt Linux/libvirt/iSCSI integration only in isolated available local environment; if unavailable record exact blocker and keep production qualification false/default disabled. No remote deployment authorized.
- [ ] Fresh independent whole-branch review, address critical/important findings with failing regression tests then rerun relevant suite.
- [ ] Produce reproducible commits/patches/checksums, reviewable source and Russian administrator guide. Record scope actually implemented versus accepted spec, test environment provenance and outstanding real hardware qualification. Do not claim completion while required code remains.
