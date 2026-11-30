# Task5h — completed-topology HA and Task6 handoff

PREPARATION ONLY, 2026-11-12. Accepted base:
`e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`; storage5a2s owns changing source.
This brief releases no implementation. Read task-5-brief.md,
task-5-preparation.md, task-5b-startup-notes.md, task-5c-brief.md and its
preparation, task-6-preparation.md, then this companion preparation.

Approved [plan](../../../docs/superpowers/plans/2026-11-10-nova-lun-hotplug.md)
and [spec](../../../../../docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md)
remain authoritative. User-confirmed ecosystem is **Masakari → Ironic, etcd**.
No mechanism question is pending. No cloud, service or power action is authorized.

## Deliverable

Support same-cell evacuation of completed managed topology under the existing
operational fencing/source-down prerequisite, with durable source/destination
authority and safe returning-source behavior. Consume5b startup,5c target/WWID,
5e lifecycle and reviewed5a2 native-scope contracts; do not create another
coordinator or claim that a trait, service-down or etcd lease establishes fencing.

1. Admit the evacuation atomically against active LUN and ordinary-device work;
   retain the exact migration, topology revision, source identity, source BDM/
   attachment/CI snapshot and receiver generation. Reject UNKNOWN before state
   reset, allocation, network or storage effects. Masakari currently calls Nova
   reset_state on a pending task: the Nova DB/API backstop must preserve that
   task and guard, returning the recovery prerequisite instead of clearing it.
2. Qualify forced and scheduled same-cell targets before effects using5c's
   approved candidate-only selection, root trait, current service/RPC and native
   layout contract. Old RPC cannot strip managed authority. Restore saved
   machine, controllers, all addresses and every managed allocation's saved WWID;
   target preflight cannot require a source-style RUNNING domain.
3. Replace the managed evacuation attachment/BDM path with exact admitted
   source and destination bindings. Distinguish a confirmed source attachment
   retirement from target creation/update/complete and local transport work.
   Every actual attempt uses reviewed scopes/receipts; retain unknown outcomes
   without legacy retries or automatic exception cleanup. No new volume deletion.
4. Permit only the admitted destination to prepare/spawn before final host
   publication. Commit host/node/compute_id, topology ownership, binding and
   completion with generation/revision checks; preserve the resource tracker
   semaphore ordering. A lost final reply must not cause another spawn.
5. On returning source, guard every startup writer/effect before metadata
   repair, task clearing, resume, domain start, storage or cleanup. Cleanup uses
   only immutable source references and its own purpose-specific authority;
   never current target BDI. Missing references or uncertain cleanup remain
   explicit pending cleanup, without clearing target owner or marking completed.
6. Hand unresolved operations to Task6 with exact operation/token/migration and
   retained phase/binding evidence. UNKNOWN takeover requires independent exact
   executor/I/O exclusion **and** pending-effect settlement. Current Ironic node
   dictionaries and etcd ownership checks do not provide that stronger receipt.
   Preserve positive local/confirmed-prefix recovery and hand its established
   completed invariant back to separately admitted lifecycle/HA.

## Required acceptance

- [ ] Positive completed-topology same-cell forced/scheduled evacuation, including
  new-attach disabled, empty retained controller and target-state semantics.
  Same saved WWID on a new path succeeds with unchanged frontend addresses.
- [ ] Unknown attach/detach/ordinary work, concurrent admission, Masakari-style
  reset_state, wrong cell/target/RPC and stale target messages all fail before
  their first forbidden effect. No down/force/fence boolean bypass.
- [ ] Destination connection identity mismatch prevents spawn; unknown connect,
  attachment retirement/create/update/complete or spawn retains exclusion and
  never blindly retries, compensates or switches back to source.
- [ ] Real DB/OVO ownership-transfer and late-source races, lost reply and
  duplicate receiver tests; source startup before/during/after publication
  cannot mutate target BDM/CI/topology or restart the old owner.
- [ ] Source-only cleanup succeeds from protected snapshot; absent snapshot,
  wrong generation, target BDI substitution and failed allocation/storage cleanup
  cannot report completion. Native autostart exclusion is a qualification item.
- [ ] Task6 confirmed-prefix positives plus local DB barrier case; cached Ironic
  result, repeated GET, etcd lease loss and unresolved Cinder effects reject
  stronger takeover. No initial attach/detach invocation masquerades as resume.

After source release: focused RED/GREEN via existing runner, affected
API/conductor/compute/RT/libvirt/OVO regressions and independent review. Local
tests are not deployed Masakari/Ironic, BMC, Linux or SAN acceptance. Feature
activation waits for integrated required lifecycle/recovery and native qualification.
Preparation writes only this ignored brief and task-5h-preparation.md; no source,
tests, dependencies, index/HEAD, suites, commits or native/cloud/power actions.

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

D2 Ceph directory/mount additions (implementation ongoing, no acceptance):
include immutable prepared NOT_SENT target/component reservations, separately
dispatched mkdir children, private Ceph mount workers and full mount witnesses
in the later effect inventory. Etcd expiry is no settlement. Ironic fencing can
exclude the old host's future execution; do not infer that any already-issued
remote filesystem operation completed from that alone. A compute-local mkdir
means a call in the compute process, not proof the configured parent filesystem
is local storage: qualify the actual parent source or keep remote-effect
uncertainty. Same-process lost-confirm quarantine and fresh-process authoritative
restoration remain distinct. Consult final d2 contracts/report before wiring;
these notes do not release any native HA execution or add a new coordinator.
