# Task5f — same-cell cold migration/resize, confirm and revert

PREPARATION ONLY, 2026-11-12. Accepted base:
`e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`. Storage5a2s remains the sole
source writer. This brief does not release source work or activate support.
Read task-5-brief.md, task-5-preparation.md (5f), task-5c-brief.md INCLUDING
its final controller resolution, task-5c-preparation.md, task-5b-startup-notes.md
and task-5fg-preparation.md. The controller resolution supersedes the older
unresolved selection alternatives in task-5c-preparation.md.

Approved [plan](../../../docs/superpowers/plans/2026-11-10-nova-lun-hotplug.md)
and [spec](../../../../../docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md)
remain authoritative.

## Deliverable

Preserve actual supported cold migration and resize of completed managed LUN
VMs within one cell, including confirm, revert, stopped-instance behavior,
canonical topology and original-source cleanup. Use5a admission, reviewed5a2
retained grants/receipts and5c target/identity qualification; no second engine,
blanket managed resize rejection or weakening of ordinary guest behavior.

1. Admit the exact resize/migration before mutating state. Bind instance/project,
   action/migration UUID, task/admission/owner generations, source/destination
   host+node+cell+root provider and topology revision. Preserve the existing
   image/flavor proposal, old flavor/power state and complete canonical layout.
   Refuse active/unknown conflicting work; authoritative lookup failure is not
   unmanaged absence. Every receiving/direct callback revalidates current state.
2. Split managed migration record creation from source allocation transfer in
   `MigrationTask._preallocate_migration`. Known targets qualify before transfer;
   automatically selected targets use5c's bounded ONE-instance candidate-only
   route: no claims, shared HostState/group consumption or source transfer.
   Preserve Selection allocation request/version and provider mappings. Qualify
   each candidate before normal source transfer/claim. `_reschedule` must qualify
   EVERY alternate before its claim; missing allocation_request does not waive
   the qualification contract. Cross-cell refusal precedes all allocations,
   ports and storage, including direct CrossCellMigrationTask entry.
3. Persist immutable original source BDM UUID/volume/attachment/CI and connector
   authorization, topology/frontends, old flavor/state and relevant source
   network/provider references BEFORE any target rebinding. Current target BDMs
   can never replace this cleanup/rollback source. Protect sensitive CI in the
   authoritative cell store; use references/digests in transport and reports.
4. Add a narrowly typed target-storage preparation stage before `_prep_resize`
   casts `resize_instance` to source. Existing `_finish_resize` is too late:
   `_resize_instance` already calls `driver.migrate_disk_and_power_off` first.
   After read-only5c qualification, create/update a separate protected target
   attachment, seal current mapping, connect once through5a2 and inspect the
   whole device against nonempty saved WWID. Return a persisted ready result
   bound to exact destination, migration, generation, topology and per-LUN
   attachment/CI. Source BDM remains source-bound until the protected handoff.
   This same-VM source/target connectivity is intentional, not multi-VM
   multiattach. No target domain is created in this stage.
5. Source receiver revalidates the ready result and source authority before
   `migrate_disk_and_power_off`, including a fresh target-side readiness check
   under the existing admitted move. A target-path WWID mismatch may leave a
   retained target connection, but causes zero source shutdown/migration and
   zero target domain use. Read-only compatibility rejection has zero storage
   and allocation effects. Do not claim physical identity can be checked before
   connecting or that placement has not changed by this later stage.
6. Use original source bindings for source disconnect/attachment retirement.
   Managed `_terminate_volume_connections` must not create/delete/rebind a
   second target attachment after one was prepared. Commit target BDM CI and
   owner using a purpose-specific CAS receipt; `_finish_resize` and the shared
   guest builder consume/revalidate the prepared connection without repeating
   an uncertain connect. Preserve device aliases, SCSI tuples, controllers,
   PCI/boot order/IOMMU, empty retained controllers and machine pinning.
   Supported flavor/swap changes use an explicit protected topology delta;
   preserve unrelated devices and the exact revert preimage.
7. Finish produces a protected confirmable target outcome, with separate source
   cleanup obligation. `confirm_resize` cleans only original source resources;
   source driver `confirm_migration/_cleanup_resize` must never destroy a current
   destination domain. `revert_resize` proves target domain I/O has ceased before
   target disconnect/delete, then restores source using current authorized
   source mapping and saved WWID before recreating its domain. A retired source
   attachment is not reusable: a new attachment needs its own exact receipt.
   Keep approved stopped/active and same-host resize behavior where supported;
   on same-host resize never disconnect a device still serving the other role.
8. Confirm/revert, their API/periodic/delete-induced entrypoints and every RPC
   use the same migration decision authority. Duplicate/late/stale callbacks
   cannot clear a newer task, restore old BDMs, delete target attachments or
   move/delete newer allocations. Receipt recovery observes an existing result;
   it never rebuilds a live scope from DISPATCHED/UNKNOWN. No DB transaction
   spans remote I/O; phased lock ordering must avoid same-host RPC deadlock.
   No live scope survives a user confirm/revert wait.

## Acceptance after source release

- [ ] Actual conductor scheduled/direct/alternate same-cell success; wrong cell,
  trait/provider/service/RPC/machine/flavor fails before source+target allocation
  writes, ports, target connect and source shutdown. Candidate-only preserves
  mappings and HostState/group state; old scheduler is rejected.
- [ ] Actual prep_resize→target preparation→resize_instance→finish_resize path
  with distinct source/target attachment IDs and changed device path/same WWID.
  Wrong/missing WWID or mapping leaves source running and no target domain.
  Exercise every LUN, including second-LUN failure after first connect.
- [ ] Confirm and revert preserve full topology and exact original cleanup refs,
  active/stopped result, flag-off restore, supported same-host resize and ordinary
  unmanaged regressions. Revert source reconnect identity is checked anew.
- [ ] Timeouts before/after attachment-create, target connect, source shutdown,
  BDM handoff, target launch and source cleanup retain exact uncertainty. No
  automatic retry/disconnect/delete/revert allocation or task clearing on unknown.
- [ ] Delayed previous-target reply, alternate claim conflict, stale source,
  duplicate confirm/revert, periodic confirm and startup during incomplete resize
  cannot replay effects or clean current target state. Proven no-effect failures
  still take supported rollback/reschedule paths with fresh qualification.
- [ ] Focused existing conductor/compute/libvirt/DB/OVO/RPC tests use actual bodies
  and deterministic peers after release, followed by independent review. No
  dependency changes or native/cloud/power execution in this preparation.

Final wire/schema names and lifecycle CI-write receipts depend on reviewed5a2
closure and5c implementation. Deployed Cinder same-VM overlap, native worker/job
settlement and SAN qualification remain runtime acceptance limits; local tests
cannot claim them. No generic power-policy or lease/fencing semantics change.

Source-files cleanup integration: read `task-5-source-files-handoff.md`. The concrete locality/evidence gap and positive cleanup obligation remain mandatory for this task; consume accepted5b final interfaces when released.


## Accepted5c integration checkpoint (superseded only by later accepted tasks)

Task5c full db52890..686b8a4 is independently accepted in source scope. Consume
final I1/I2/I3 sections of task-5c-report.md and task-5c-i3-review.md at source
release; historical preparation numbers are not current contracts. Service73 /
computeRPC6.9 / scheduler4.6 / InstanceDeviceMutation1.10 are the accepted5c floor.
Later5d may extend these; use its final accepted handoff before implementation.
Canonical receiver connector evidence is identity projection, not a raw Cinder
request or attachment-creation authority. Actual protected target producers must
use the actual receiver connector, then delegate exact resulting bindings plus
evidence; source/target BDM/attachment/CI must stay distinct. Observations use
get_lun_connector and the selected readonlyFC/iSCSI collector, never unscoped
all-protocol discovery (which can create NVMe identity files). Immutable per-BDM
provenance and current-local/freshCinder comparison are required before dispatch.
Complete supplied pre-live frontend is checked before first connect and built
from protected bindings. PreparedVolumes remains incomplete; actual continuation
must reload current protected receipts and keep ownership before further effects.
Four backend tests, nestedFC liveness and native/SAN/HA qualification stay open;
source-level acceptance of this shared contract is not runtime readiness.


## Pending5d boot-state integration obligation

Task5d I1 correction is in progress and not accepted. At source release, read
its final correction report/re-review for the exact versioned machine.boot
descriptor and accepted-origin fields; do not implement against provisional
field names. Preserve accepted actual OS/per-device boot and supported
loader/file-NVRAM configuration. PVS future boot policy is separate from
current XML and needs an explicit admitted lifecycle transition when applied.

Read-only target boot/firmware compatibility must precede resource preparation;
actual target config/connection/domain use needs protected destination boot-
resource binding. Existing5c has no destination boot-resource receipt. Wire
the required concrete extension and actual producer in the relevant lifecycle/
migration/HA path; an interim refusal is not completed cross-host support. Do
not create a preflight/preparation cycle, copy source paths as authority, accept
a bare readiness boolean, or permanently forbid all UEFI. Preserve same-host
UEFI positives and account for NVRAM ownership in source cleanup/retention.


Accepted5d handoff: full686b8a4..1fe710b source scope accepted after all reviews.
Read task-5d-final-handoff.md and relevant final report sections at source release.
It supersedes provisional schema/boot/connector/serving-cell details above; all
actual lifecycle/migration/HA/recovery producer obligations remain mandatory.
