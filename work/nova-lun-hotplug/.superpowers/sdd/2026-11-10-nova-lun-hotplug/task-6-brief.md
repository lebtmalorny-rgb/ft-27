## Task 6: Administrative reconciliation and recovery

**Files:** operation controller/schema/policy, coordinator/repository recovery methods, tests.
**Interfaces:** admin `reconcile`, `resume`, `recover` actions require expected_revision and idempotency key. Reconcile read-only native observations can confirm proven effects and finish proven terminal state; cannot replay. Resume only unsubmitted phases after positive executor retirement and no pending native effects, never heartbeat inference. Recover attached/detached creates immutable linked new operation and atomically transfers guard; no simultaneous recovery. Old phases remain unchanged. Native late effect uncertainty blocks mutations until explicit, verifiable maintenance/fencing evidence; no user bool bypass. Keep live controllers. Original attach recovered detached records failed with confirmed compensation.
- [ ] Tests first: partial live/persistent recovery each direction, late old worker, stale revision, unauthorized admin, stopped source not proven fenced, repeated recovery key, controller partial state, missing attachment identity and reconcile without mutation.
- [ ] Implement read-only observations, guarded recovery planning and executor exclusion evidence; no SQL manual cleanup required.
- [ ] Run failure-injection matrix and commit.



## Evidence and integration boundaries

Read current Task3/4/5 reports and integration-notes.md before selecting
recovery proof mechanisms. This task needs explicit normal-versus-recovery
repository APIs; do not relax original ACTIVE/host/revision/once-claim guards.
Use a bounded scoped implementation/review split if the complete task is too
large, with controller agreement. No placeholder success or user bool fence.

- Reconcile is native read-only: it may record trustworthy observations in DB,
  but does not reconnect, rescan, send device commands, delete resources or
  power a VM. Read errors/missing domains do not imply absence.
- Holding the host-shared external instance lock excludes prior cooperative
  executors only if the lock inode/mount is shared. It does not settle delayed
  requests in libvirt/QEMU/Cinder/os-brick. Do not confuse caller retirement,
  observed desired state, and proof that a counteracting late effect cannot
  still occur. XML/sysfs snapshots, timeouts and service-down are insufficient
  alone. Cross-host transfer needs independent native evidence.
- Resume continues only genuinely NOT_SENT phases, never reconstructing a
  different payload from mutable state. Preserve old intent hashes and owner
  history. A new recover operation may plan explicit missing/compensating
  effects only after old execution and pending effects have been excluded.
  Guard transfer plus old/new linkage/idempotency/revision must be atomic.
- Successful recovery must prove the same complete cross-component invariant
  as normal attach/detach. Recovery to detached after an unsuccessful attach
  records failed original attach with confirmed compensation, not successful
  attachment. Partial controllers are retained/reconciled; no live hot-unplug.
- An unverifiable pending native request remains guarded with an actionable
  reason. Implement concrete accepted cases (e.g. confirmed previous phase,
  next phase NOT_SENT and excluded prior executor), not just universal refusal.
  Any additional maintenance/fencing observation must be read-only and derive
  from actual native identity, not a flag from the administrator. Explain
  precisely which ambiguities can and cannot be resolved by the shipped code.

Bundled Cinder source facts (cinder-pvs.zip, not proof of deployed behavior):

- cinder/volume/api.py _attachment_reserve:2421 first conditionally marks volume
  reserved, then creates a reserved attachment. It permits same-instance
  reservation override for migration at2455-2467, so unique instance/volume
  matching is not a native idempotency token. attachment_create:2484 with no
  connector performs a later save of attach_mode at2530.
- attachment_update:2535 calls the volume RPC, then saves returned CI at2593.
  manager._connection_create:4880 performs export/initialize_connection, then
  saves attaching/connector at4930; manager.attachment_update:4941 calls
  volume_attached at4990 and returns CI. Do not equate a partial attaching row
  with proof that every request write completed.
- api/v3/attachments.py complete:288 separately saves attachment ATTACHED at300
  and volume in-use/attached at302. Observe both; one row alone can represent
  an interrupted request.
- volume/api.py attachment_delete:2671 calls backend termination (except
  reserved attachment), then volume.finish_detach at2695. manager may suppress
  remove_export errors at5072-5076. Cinder attachment absence therefore cannot
  be presented as direct proof of SAN export removal. Native host-device
  absence and no QEMU access remain independent prerequisites.

These source orderings are observations for designing a proof, not blanket
permission to treat any matching current state as pending-request settlement.
No remote services or host power changes are authorized. Write explicit tests
for stale workers, lost responses, cross-project/admin policy, every recovery
mutation boundary, idempotent replay and no native calls during reconcile.

Existing fencing ecosystem source pointers: /Users/dmitry/Desktop/debug/consul-ha-investigation/masakari-pvs_1.0.1/masakari/powerops/ironic.py and engine/drivers/taskflow/powerops.py (readonly inputs). See task-5-preparation.md when available. Existing Masakari flow fences before evacuation; do not invoke fence() from hotplug/recovery or change power policy. Repeated fresh Ironic HTTP GET of node.power_state can still be cached hardware state; a historical task result/forced_down/updated_at alone is not positive current exclusion. Establish exact host/node/operation correlation and actual verified completion evidence before using it for UNKNOWN ownership transfer. Completed-topology HA retains the existing operational fencing prerequisite; source availability is not deployed or hardware proof.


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


Accepted5d handoff: full686b8a4..1fe710b source scope accepted after all reviews.
Read task-5d-final-handoff.md and relevant final report sections at source release.
It supersedes provisional schema/boot/connector/serving-cell details above; all
actual lifecycle/migration/HA/recovery producer obligations remain mandatory.
