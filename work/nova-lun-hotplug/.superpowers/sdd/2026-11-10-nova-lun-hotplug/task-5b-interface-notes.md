# Task5b bounded interface readiness — 2026-11-13

Status: READ-ONLY READINESS COMPLETE; implementation NOT RELEASED. Root's
explicit release after independently accepted final5a2z remains required.
Accepted base/observed HEAD: `4a4736572f8a77619e748218c58cd3a89d29f2aa`, branch
`feature/lun-hotplug`. Final5a2z author `lun_wire_executor` retains sole
source/test ownership. Its unfinished work is provisional.

Read the current5b brief first, then existing preparation/startup notes, accepted
PVS handoff and final5a2z brief. Used named semantic source reads; did not repeat
the broad bypass audit. The named source seams below had no diff from the
accepted base when checked. Existing untracked `test_lun_owned_connection.py`
belongs to5a2z and was neither read nor changed. No suites, source/test edits,
index/HEAD/branch/dependency changes, child agents or native/remote actions.
Only this ignored report was written. No RED/GREEN/runtime claim is made.

## Accepted interfaces to consume

- `device_mutation_repository.begin(context, token_id, *, instance_uuid,
  project_id, kind, request, admitted_host, initial_owner)` uses the OVO route.
  DB `begin` joins `instance_barrier` with exact host/task=None, checks topology
  and open work, and preserves managed exclusivity. The initial owner is API
  role/generation0; this is not a ready-made startup-owner constructor.
- Accepted generic lifecycle kind is only `lifecycle_stop` (`power_off` phase).
  It requires active VM/task=None and writes `stopping`. It cannot honestly
  represent startup metadata, host-boot resume, retained deletion or cleanup.
  Task5b needs fixed purpose-specific classify/admit and local-writer contracts,
  including non-None retained tasks and the first-LUN/no-topology race.
- Reuse handoff/claim, seal/dispatch/confirm, mark_unknown, apply_local and
  `finish(... expected_revision, owner, outcome, completion)`; do not make
  `list_open` + topology reads an authority decision. Preserve exact one-use
  grants, immutable intent, owner/generation, admission generation and revision.
- `Executor.execute` in `compute/lun_hotplug.py` holds
  `lockutils.lock(instance.uuid, lock_file_prefix='nova-', external=True)`
  before fresh guard/claim. Startup uses the same namespace/order with the DB
  barrier; no native I/O inside DB transactions and no compute SQL fallback.
- `InstanceDeviceMutation` accepted version is1.6, fingerprint
  `1.6-1c90d01d4dfd2da937eef1c84a258296`; service70/RPC6.6 is the predecessor.
  Final5a2z owns final wire/version/selector changes; rebase once on its accepted
  handoff, not on dirty definitions. Its planned71/6.7 is not acceptance here.
- WAITING events remain ownerless. Accepted `pvs_events.receive` attempts atomic
  WAITING admission; wake is a hint, not an owner/handoff/grant. Startup must
  classify conflicting trusted waiting work while preserving active LUN finish.

## Current startup consumers and exact gap

`ComputeManager._resume_guests_state` still loads current BDI and calls
`_mount_all_shares` before `driver.resume_state_on_host_boot`; its broad failure
branch calls `_set_instance_obj_error_state`. `_mount_all_shares` calls
`_mount_share` without scope. The accepted `_mount_share(... mutation_scope=)`
branch already validates `scope.intent == share_mount.prepare(...)`, checks
native authority and forwards scope to the real driver. Task5b must construct
its real durable startup child owner before this first mount; a fake ordinary
attach token or an unowned fallback is not a valid integration.

`LibvirtDriver._register_undefined_instance_details` still builds disk info,
reads guest config, calls `_find_default_for_image_property`, mutates the local
metadata dict and calls `instance.save()`. Existing DB hardware backstops block
writes under active work but do not prevent earlier inference/native reads.
Guard this direct writer before inference, and preserve same-owner canonical
values through a named local writer rather than today's defaults.

Mount handoff is concrete:

- `share_mount.prepare(driver, instance, mapping, action)` freezes version,
  action, instance UUID, mapping UUID, share ID, host, fstype/export/mountpoint
  and `mapping_before`; `resource_key` and `validate_result` bind exact output.
- `_HostMountStateManager.restore_owned(children, host)` accepts CURRENT durable
  `(intent, result)` mount users, not every historical confirmed receipt.
  `restore_pending(intents, host)` reinstalls unsettled DISPATCHED/UNKNOWN
  exclusion. Both reject already initialized/in-use singleton state.
- These calls must precede `host_up`. Actual libvirt `host_up` is in
  `_set_host_enabled`, not in manager `_init_instance`. The released startup
  implementation must place retained-host reconstruction before that callback
  can expose the singleton, including reconnect ordering. The existing manager
  startup hook alone is too late.
- `nova.db.main.pvs_mutation.write_lifecycle_mount_status(context, instance,
  intent, result)` is the accepted transactional subwriter. Its real DB test
  `test_mount_status_writer_requires_exact_old_mapping_and_rolls_back` proves
  mapping rollback with a failed parent transaction. It supplies no lifecycle
  receipt/owner itself;5b/5e must commit parent confirmation and mapping together.

## First real DB + manager/libvirt RED fixture after release

Create `nova.tests.unit.compute.test_lun_startup` using `LunExecutorFixture`
(from `test_lun_hotplug`) with `test.TestCase`'s real cell DB, real repository/OVO
and a real ComputeManager + LibvirtDriver with native peers stubbed. Reuse the
existing `test_restart_after_process_death_only_reads_durable_claim` mechanism:
raise `KeyboardInterrupt` at connect confirmation to retain a real DISPATCHED
connect grant and its BDM/topology; add the real UNKNOWN variant via the journal,
not a fabricated conflict response. Keep the existing event log as zero-effect
oracle. For the conductor variant reuse `DeviceMutationConductorTest`'s
`CheckedWire`/OVO indirection with compute DB access disabled.

First named case: `test_unknown_startup_preserves_task_and_receipts`.

1. Save exact operation/topology/task/owner/BDM snapshots; reload a real Instance.
   Provide valid metadata except one missing default to reach the early writer.
2. Call the actual direct libvirt `_register_undefined_instance_details` first;
   spy `_find_default_for_image_property`, guest config, disk-info and save.
   Expected: instance-scoped refusal before inference/save; exact durable state
   retained. The current accepted body is expected to infer before the DB guard,
   so this is a concrete behavioral RED, not an absent-method RED.
3. Invoke real manager `_init_instance` and direct `_resume_guests_state` for
   the same retained operation. Count VIF plug, mount, resume/power, deletion,
   storage cleanup and task/error reset. Expected: zero effects, preserved
   receipt/task/topology and no re-dispatch. The direct resume helper currently
   reaches mounts/resume without startup authority, giving a second real seam.
4. Repeat with an independent fresh DB owner change and a stale supplied
   `Instance.host`; fresh authority must win. Add ordinary DISPATCHED/UNKNOWN
   grant/handoff and WAITING variants after the accepted final5a2z rebase.

Do not claim whole `init_host` ordering from the direct test: add the explicit
host-init ordering case with real driver init entry and only unrelated host
capability peers stubbed. Missing metadata refusal must not be swallowed and
then followed by unguarded manager startup/cleanup.

Next required positives/races remain the existing brief's cases: completed
same-owner running and configured host-boot resume, new-attach disabled,
ordinary descriptor-finish then strict restore, initially unmanaged startup
versus FIRST LUN in both DB admission orders, no transaction at native entry,
and unrelated unmanaged observation/concurrency. No blanket lifecycle rejection.

## Concrete handoff questions for root / predecessors

1. Final5a2z: provide the accepted exact service/OVO/RPC versions, winning native
   control constructor and direct-receiver guard hook, plus representative
   successful disk/CD-ROM/NIC/swap completion fixtures. Task5b will consume the
   existing atomic descriptor finish and never introduce a competing finish.
2. Root/5b/5e: record the fixed startup metadata/resume action kinds and permitted
   task transitions under one coherent admission barrier; define the host-scoped
   durable CURRENT/pending child enumeration before `_set_host_enabled` can call
   `host_up`. The helper interface is accepted; durable parent construction and
   current-reference selection are the remaining lifecycle responsibility.
3. Root/5e/f/g/h: name the immutable retained source/deletion-reference envelope
   and read/claim/confirm methods. Bind action/migration, original source host/
   node/generation, topology revision, BDM/attachment/connector/CI and exact
   local resources before target ownership rewrites. Positive5b fixtures do not
   substitute for the later producer-to-consumer integrations. Missing snapshot
   blocks cleanup precisely; no current-target BDI or fabricated cleanup owner.

These are implementation/handoff questions, not a user mechanism question.
Masakari -> Ironic and etcd are already confirmed. Durable DB receipts remain
operation authority; expired lease, heartbeat loss or mounted-path appearance
cannot settle an outstanding effect or prove fencing. No recovery power action.
