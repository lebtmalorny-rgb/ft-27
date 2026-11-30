# Task5e — local lifecycle and completed-attachment deletion

PREPARATION ONLY, 2026-11-12. Accepted source base:
`e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`. Storage5a2s owns source;
this document does not release implementation. Read task-5-brief.md,
task-5-preparation.md (5e), this unit's companion preparation, task-5b-brief.md,
task-5b-startup-notes.md and task-5c-brief.md/preparation before implementation.
Final5a2 reviewed closure,5b and5c interfaces are dependencies, not assumed APIs.

**Outcome:** Positive managed soft/hard reboot, stop/start, compatible rebuild,
rescue/unrescue, shelve/unshelve and VM deletion using existing device_mutation
admission/receipts, stable complete frontend topology and saved physical LUN
identity. New-attach disabled still permits restore/detach/lifecycle. Managed
UNKNOWN blocks conflicting actions without automatic replay or cleanup.

**Approved spec:**
[/Users/dmitry/Desktop/cinder/docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md](../../../../../docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md).

## Boundaries

- Reuse existing cell DB instance barrier, OVO repository, one-use phase grants,
  helper scope, worker accounting and receipt finish. Add fixed lifecycle kinds,
  exact task/metadata/BDM writers and finish cases required by actual callers;
  no second workflow engine, arbitrary plan/values map or privileged bypass.
- Explicit user lifecycle requests authorize their established power operations.
  SOFT fallback to HARD is allowed only after a settled soft attempt under the
  same admitted request. Hotplug, reconciliation, timeout and restart acquire no
  new power authority. Task5b routes startup/periodic consumers to this contract.
-5c owns read-only image/flavor/native compatibility and connected-LUN binding,
  authorization/WWID validation. Run compatibility before API hardware writes,
  power, attachment replacement, image creation or host/resource changes.
- Positive rescue preserves original devices using a finite temporary rescue
  overlay; unrescue validates saved original layout and current backend identity.
  Legacy rescue's dropped BDI and direct reuse of unrescue.xml are not accepted
  proofs. Do not weaken topology matching or permanently forbid managed rescue.
- Offloaded unshelve is a required positive route through conductor and5c target
  qualification. Offload records durable original host/resources before clearing
  host/node; no current target BDM may be substituted into source cleanup.
- Completed managed delete proves domain I/O cessation before disconnect/Cinder
  cleanup; DOT=false LUN volumes survive. Retain topology, binding references
  and journal on uncertain cleanup. Only confirmed cleanup permits atomic final
  instance/BDM/topology removal with retained journal/receipt history.
- API down-host/local-delete, force-delete, reclaimed soft-deletes and direct
  manager calls must use the same authority. Service-down, absent DB host,
  cached SHUTDOWN, etcd lease loss or naked fence boolean is insufficient.
  HA remains Masakari→Ironic, etcd coordination only;5h/Task6 supplies exact
  generation-bound exclusion/settlement evidence where needed.
- Keep unrelated unmanaged behavior. No compute SQL, source/test/dependency/
  index/HEAD edits, suites, commits, children or native/cloud/power actions in
  this preparation pass. Implementation requires explicit source release.

## Tests-first implementation checklist after release

- [ ] Extend fixed request/task/phase/finish validation with exact host/node/cell,
  action, before/after state, topology revision/hash, image/flavor and protected
  resource bindings. Reuse reviewed final5a2 wire/version strategy; hard-refuse
  old or untracked managed RPC rather than silently dropping authority.
- [ ] Admit before first effect at API and alternate producers; claim receiver
  once under host-shared external UUID exclusion. Carry the same invocation
  through nested stop/rebuild/offload and conductor, with no release gap.
- [ ] Wire actual manager and libvirt bodies, including error decorators,
  broad catch/finally branches, callbacks and post-spawn state writes. Preserve
  uncertainty through all nested calls; fresh process cannot reconstruct an
  executable scope from DISPATCHED/UNKNOWN.
- [ ] Implement success paths for every lifecycle row in companion preparation,
  compatible images/flavors and stable rescue overlay, domainless start/offloaded
  unshelve, stopped rebuild state restoration, and new-attach flag false.
- [ ] Split delete's accountable I/O-stop boundary from resource cleanup; bypass
  no errors through libvirt cleanup suppression, manager shutdown swallowing or
  raise_exc=False. Record original resources before destructive changes and
  provide retained post-delete source cleanup data to5b.
- [ ] Add focused real DB→producer→receiver→native-peer integration tests for
  success, physical/frontend identity, strict ordering, both admission races,
  lost responses, duplicate/stale callbacks and each failure/cleanup boundary.
- [ ] Run existing validation/run-unit.py focused RED/GREEN and affected
  compute/API/conductor/libvirt/DB/OVO regressions; retain exact commands/counts.
  Obtain independent review only after source release and completed unit.

Review must distinguish local positive implementation from remaining deployed
Linux/libvirt/QEMU/os-brick/provider and HA qualification. A concrete native
interface gap is a named dependency, never a blanket permanent lifecycle ban.

## PVS share mount child handoff

Consume the accepted Task5a2p report's exact manager/driver/shared mount-manager
child intent, result and mapping-status interfaces. PVS supplies the real helper
under explicit lifecycle authority; this task must construct/pass its actual
durable owner for its startup/restoration or user-lifecycle routes. No fake
ordinary token and no silent fallback to unowned mounts. Shared pending/UNKNOWN
last-user umount must exclude new/reused references even if the path still looks
mounted; preserve the retained remote lifetime and singleton generation/state.

Source-files cleanup integration: read `task-5-source-files-handoff.md`. The concrete locality/evidence gap and positive cleanup obligation remain mandatory for this task; consume accepted5b final interfaces when released.

Offloaded-unshelve handoff: consume the final root clarification in
task-5c-brief.md and its accepted report.5c owns the narrow host=None/node=None,
SHELVED_OFFLOADED conductor admission and fixed target delegation contract;5e
must wire the actual API/conductor task-state transition, image and protected
attachment producer. Do not treat a missing old attachment as permission to
accept caller-supplied destination binding. Expected task state must be checked
at the actual atomic producer transition, not waived for the legacy caller.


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

Mandatory OPEN regression handoff: task-5e4-open-regressions.md records actual unmanaged delete nested-UUID-lock hang found in full legacy test_stop cleanup. Must close with source fix and original selector before5e4/final feature completion; stop-only alternatives do not count as that test passing.
