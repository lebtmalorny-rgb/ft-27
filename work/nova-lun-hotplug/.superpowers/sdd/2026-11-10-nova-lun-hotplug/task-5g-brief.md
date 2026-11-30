# Task5g — same-cell live migration and rollback

PREPARATION ONLY, 2026-11-12. Accepted base:
`e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`. Storage5a2s alone owns source edits.
Read task-5-brief.md, task-5-preparation.md (5g), task-5c-brief.md INCLUDING
its final staged-selection resolution, task-5c-preparation.md,
task-5b-startup-notes.md and task-5fg-preparation.md before implementation.
The5c controller resolution supersedes its companion's older open alternatives.
This is neither implementation release nor runtime qualification.

Approved [plan](../../../docs/superpowers/plans/2026-11-10-nova-lun-hotplug.md)
and [spec](../../../../../docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md)
remain authoritative.

## Deliverable

Preserve successful supported same-cell live migration and definite rollback of
completed managed LUN VMs, with the same canonical frontend and saved WWIDs.
Use5a admission,5a2 retained scopes and5c qualification/identity; do not replace
support with rejection or add a second migration/hotplug coordinator.

1. Bind the admitted live move to exact instance/project, migration/action,
   task/admission/owner generations, topology revision, source/destination
   host+node+cell+root provider and source/target storage roles. Persist immutable
   source BDM UUID/volume/attachment/CI and source connector/network references
   before target preparation. The in-memory `source_bdms` closure in
   `_do_live_migration` and `old_vol_attachment_ids` dict are insufficient after
   process loss or delayed callbacks; original cleanup identities are durable.
2. In `LiveMigrationTask._execute`, qualify known forced targets before
   `replace_allocation_with_migration` and destination claim. Move cross-cell
   refusal before `_call_livem_checks_on_host`, which binds ports. Scheduled
   moves use5c's single-instance candidate-only route preserving mappings and
   allocation request/version, with no shared state consumption or claims.
   Qualify each candidate before source transfer/normal claim, PCI changes and
   live checks; all retries/direct paths receive the same validation. Claim
   conflicts need a fresh decision, not unconditional replay of source transfer.
3. At destination `pre_live_migration`, require exact receiver authority before
   Cinder, directories, VIFs or other effects. Create target attachment under a
   fixed grant, protect its complete current mapping and CI, then use the real
   driver connect loop through5a2. Apply5c's physical inspector after each connect
   with saved NONEMPTY WWID before VIF continuation or migration use. Target
   connection and source connection for THIS VM may coexist; unrelated VM
   multiattach remains forbidden by the managed-LUN contract. Each connection
   retains its own protected identity and cleanup role.
4. Destination preparation returns a durable target-ready result, never a bare
   boolean or caller-supplied CI. Save CI/rebind BDM only through exact lifecycle
   local receipts. Source rereads authority and revalidates target readiness
   before `driver.live_migration` and the eventual `guest.migrate` submission.
   Wrong WWID may leave target connection retained, but never starts migration.
   Missing receipt, unexpected target BDM/attachment/protocol/LUN, stale owner or
   revision cannot be hidden by matching paths or historical attach records.
5. Cover the actual live XML route: `_live_migration_operation` calls
   `migration.get_updated_guest_xml/_update_volume_xml`, not the normal full
   guest builder. Preserve complete saved canonical layout and validate every
   managed serial/volume association and resulting alias/controller/SCSI/PCI/
   boot/IOMMU configuration. Duplicate/missing serials must not silently skip a
   managed disk or overwrite one in a dict. Source cannot inspect a destination
   `/dev` path locally: it consumes the protected target identity result.
6. Retain ownership across libvirt migration operation and monitor workers.
   Migration submission, job completion, target persistent-domain definition,
   BDM/host ownership handoff and source cleanup are separate evidence steps.
   Successful native transfer with failed source cleanup remains target-owned
   with outstanding cleanup; do not roll the guest/BDMs back to source. Late
   monitor success/failure and exception fallbacks must CAS the exact phase.
7. Rollback only on a settled definite outcome with source still authoritative
   and target domain I/O excluded. Disconnect/delete exact target references,
   then restore exact original source BDM binding (or newly authorized source
   attachment if needed). `_remove_remote_volume_connections` by volume ID alone
   is too weak; target cleanup receives its protected snapshot. Do not use current
   source BDMs for target cleanup after restore, or current target BDMs for source
   cleanup after success. Source reconnects, if necessary, recheck saved WWID.
8. Replace managed-path unconditional exception/finally cleanup and swallowed
   Cinder errors with retained phase outcomes. Timeout, unknown native job or
   still-active worker blocks further cleanup, domain use, task clearing and
   automatic retry. Existing explicit live abort/force-complete semantics remain
   bound to the same migration identity; no new power/fencing policy, no lease
   expiry inference and no recovery-triggered shutdown. Duplicate RPC observes
   the existing result instead of resubmitting helpers or guest migration.

## Acceptance after source release

- [ ] Scheduled, explicit/forced and retry same-cell success through actual
  conductor and manager paths; cross-cell and incompatible initial candidates
  have zero source/target allocation, Cinder/connect, port or migration effects.
  Old scheduler/compute cannot strip the required authority contract.
- [ ] Real pre_live_migration driver loop verifies same saved WWID on a different
  host path and rejects wrong/missing WWID/current mapping before guest.migrate.
  Frontend validation covers preserved disks/NICs and empty retained controllers;
  source/target temporary overlap works with distinct attachment IDs.
- [ ] Exact target XML update preserves canonical machine/addresses/boot order;
  duplicate/missing managed serial, stale ready result and rebind/CI drift fail.
  Post-destination persistent definition uses the same target identity checks.
- [ ] Successful post callback cleans only original source IDs, records target
  owner and retains outstanding cleanup on failure. Definite rollback restores
  source IDs/CI and cleans only target; unchanged-source pre-live failure does
  not invoke source reattach or delete source attachment.
- [ ] Lost Cinder/create/connect replies, worker unsettled, migration submission
  timeout, post-copy/monitor uncertainty, destination post failure and stale
  callback after another move retain guard/task evidence with zero destructive
  compensation/retry. Confirmed supported cancellation still works.
- [ ] Focused conductor/manager/libvirt migration XML/RPC/OVO/DB tests and ordinary
  unactivated regressions after release, followed by independent review.

No tests, source/index/HEAD edits, dependencies, commits or native/cloud/power
operations were performed by this preparation. Exact phase serialization and
wire versions follow final5a2 closure. Deployment-native settlement, Cinder/SAN
same-VM overlap and actual live/post-copy behavior remain qualification limits.

Source-files cleanup integration: read `task-5-source-files-handoff.md`. The concrete locality/evidence gap and positive cleanup obligation remain mandatory for this task; consume accepted5b final interfaces when released.

Pre-live continuation handoff: consume final5c typed storage-stage result and
continuation interfaces from its accepted report, plus root clarification in
task-5c-brief.md.5g owns the remaining image/VIF/console/CPU preparation before
full destination readiness. A confirmed storage preparation alone cannot permit
source guest.migrate. Preserve the genuine target owner across the continuation
and journal its effects; do not route through an unowned legacy fallback.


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
