## Task 5: Lifecycle, scheduler and startup integration

**Files:** compute API/manager, libvirt driver, conductor migration tasks, scheduler request filters, compute traits/capabilities, appropriate tests.
**Interfaces:** One shared guard checks durable active operation and topology; invoke for all mutating VM lifecycle/device paths including force-delete and startup cleanup. Acquire through same instance task_state transaction semantics to prevent guard check races. Target compute requires new service contract + custom Placement trait and driver preflight; validate direct target paths too. Persisted topology restored on reboot/start/rebuild/rescue/shelve/unshelve and same-cell migration/resize with stable addresses and rollback. Cross-cell rejected before effects. Evacuation completed topology only after existing fencing/source-down requirements; unknown operations block until recovery. Do not change unrelated power or storage policy.
- [ ] Tests first: admission versus lifecycle races, bypass task-state paths, startup preserves unknown task/guard, feature-disabled boot/detach, target unsupported/cross-cell reject, confirmed/reverted resize and live migration topology preservation, HA owner change and stale source refusal.
- [ ] Integrate guards and target/preflight contracts. Reject unsupported machine/image changes early with explicit reason.
- [ ] Run lifecycle/scheduler regression selections, commit.



## Source-backed integration obligations

Read integration-notes.md for the verified baseline traps and the reviewed
Task3/4 reports for current contracts. This is a broad task; propose bounded
sequential implementation/review units to the controller before coding if
needed. Do not silently replace required lifecycle support with permanent
rejection or declare completion with only entry-point guards.

- Admission must exclude ordinary volume/interface changes already accepted
  before the first managed LUN operation. Baseline API._attach_volume does not
  acquire a task_state; reserve_block_device_name and attach_volume have
  separate manager UUID locks and Cinder attachment creation lies between them.
  API.attach_interface similarly only checks a stale task_state and sends RPC.
  Checking for a LUN guard immediately before a native call is not enough if
  another process can admit LUN after that check. Demonstrate both admission
  orders with real database state and no transaction held across external I/O.
- Baseline db._instance_update performs conditional update_on_match; protect
  active operation/task ownership atomically against arbitrary-task-state
  updates, force-delete, and direct instance_destroy paths. Preserve unrelated
  observational DB updates and old non-LUN behavior. No generic privileged
  bypass flag which a stale writer can reuse. Use owner/host/revision evidence.
- Guard startup _init_instance before retry-delete/state clearing/auto-start;
  independently audit _destroy_evacuated_instances old-source cleanup so it
  cannot erase target attachment/state after ownership moved. Heartbeat and
  service-down are not fencing evidence for unresolved operation ownership.
- Task2 stores the complete frontend topology. Ordinary disk/NIC mutations
  admitted after a completed LUN attachment must update preserved descriptors
  while retaining other addresses, with conservative handling of unknown or
  partially completed changes. Omitting the update makes the later rebuild
  correctly reject stale topology; weakening restore matching is not a fix.
- Legacy BDM device_type=lun is not mass-rewritten. Before its first new-path
  action, implement explicit read-only acceptance of actual frontend topology,
  unique protected Cinder attachment and whole-device WWID; preserve all
  addresses on an adopted controller. Never fall back to legacy detach just
  because managed topology is absent. State the API/adoption contract.
- Driver capability and destination trait must remain available with new attach
  disabled. Require compatible compute service, custom Placement trait, and
  receiving-side native machine/topology preflight even for direct targets.
  Source readiness requires an existing running domain; destination validation
  must be a separate read-only compatibility contract for a host without that
  domain, rather than calling source readiness or connecting storage early.
- Required same-cell scenarios: soft/hard reboot, stop/start, live migration
  and rollback, cold migration/resize and confirm/revert, completed-attachment
  evacuation after existing fencing, rebuild, rescue/unrescue and shelve/
  unshelve. Preserve saved canonical machine and source-independent frontend
  addresses. Reject incompatible new image/flavor before source effects.
  Cross-cell transfers reject before effects.
- Completed LUN VM deletion retains volumes (delete_on_termination=false),
  verifies loss of domain I/O before storage cleanup and removes topology only
  after cleanup. Preserve retained journal history independently of instance/
  BDM deletion. A delete request is an explicit lifecycle power operation;
  hotplug/recovery still must never power the VM themselves.

Use meaningful failure and concurrency tests, existing runner/provenance, and
source-scoped reports. No children, dependencies or remote host effects. If
new DB/OVO/RPC contracts are required, update their migration/serialization/
service-version tests and retain single-owner semantics. Record unresolved
native qualification separately from local code acceptance.

## Managed storage regeneration identity

Task2 validates prospective frontend before connecting, but current
LibvirtDriver._get_volume_config only delegates backend get_config/cache/IOMMU;
it does not run the whole-device inspector or compare the saved allocation
WWID. Runtime attach's NativeAdapter.disk_config does those checks separately.
For each lifecycle connection/reconnection of a managed LUN, validate the
authoritative BDM/Cinder binding, complete target/LUN authorization and saved
WWID on the newly connected host path before it can enter an actual domain.
Do not assume stable controller addresses imply the correct physical LUN.
Reuse focused primitives rather than recursive full-guest construction. Include
wrong-WWID/new-host-path tests proving no destination launch/source migration
after a mismatch, alongside positive same-WWID path-change coverage.
