# Task5b — implementation report for independent review

Status: bounded implementation complete; **NOT independently accepted**, not
runtime/activation qualification. Sole source writer `lun_startup_executor`.
Base `3907da947711f514b7fd375f9e8aba90bad868f7`, branch `feature/lun-hotplug`.
Local commit `3570b02d281497399f7bf86ef7d82e1ef366cbd9`; tracked worktree clean.
SDD evidence stays ignored.
No children, installs/dependency changes, native/cloud/power actions, push/merge,
new coordinator or feature-default change.

## Result and explicit boundaries

Actual metadata/startup/resume consumers join one cell CAS decision, retain
unresolved ownership, and complete supported same-owner existing-domain startup.
Positive path uses actual saved topology, NativeControl-owned VIF/share/connection
helpers, atomic CI receipt, canonical existing XML and a verified RUNNING result.
No legacy managed hard reboot is used. ACTIVE + saved RUNNING + configured host
boot resume remains required; STOPPED/PAUSED/config-disabled controls do not start.

This is the controller-approved **existing-domain** scope: missing domain,
generalized ordinary-volume/regenerated XML and destination identity remain the
mandatory Task5c positives. Full lifecycle and migration bodies remain 5e/f/g/h;
5b provides fixed admission and receiving backstops, not pretend successful
execution of those deferred bodies. Their admitted records remain open.

Source consumer positively undefines only the exact inactive original domain and
disconnects original captured CI once, after protected retirement/handoff proof.
It never uses current target BDI, deletes target attachments, changes target
state/allocations, marks migration complete or issues fencing/power.
**directory != None is held before any effect** with durable reason
`source_files_locality_unproven`. Existing path/st_dev, fstype, raw shared-probe
False/None and delayed visibility are not locality proof. This is the explicit
root-accepted bounded limitation, not a permanently supported delete policy.
See `task-5-source-files-handoff.md`: 5e/f/g/h must add protected resource-bound
locality evidence and the full positive safe files cleanup before activation.

## Verification and exact command evidence

Final command (the full argv is the first line of `task-5b-final-covering.log`):

```sh
.venv/bin/python validation/run-unit.py <each line of task-5b-final-tests.txt>
```

`task-5b-final-tests.txt` is the exact ordered 30-selector argument list, not a
pattern or discovery approximation. The execution used Python subprocess argv,
with stdout/stderr saved in `task-5b-final-covering.log`.
**Exit 0: 183 tests in 19.040s, OK, no skips.** Includes all new startup/source
classes, affected DB/OVO/conductor tests, old OVO refusal/hash, owned PVS mount
suite, ordinary disk/CD-ROM/detach/swap/NIC completion-to-startup and selected
existing manager/libvirt unmanaged regressions.

Preserved failures are not counted as passing:

- `task-5b-final-focused.log`: 182 tests in 19.464s; 178 passed, 1 FAIL and 3
  ERROR. Sparse NoDB Instance fixtures lacked project fields before the OVO
  stub; one migration fixture lacked UUID; one test selector used the wrong
  class. The corrected loader is `LibvirtPMEMNamespaceTests`.
- `task-5b-final-recheck.log`: 4 tests, 2 passed/2 ERROR. Migration is not a
  dict (`get` was incorrect), and the UUID external lock consumed the old
  mock `os.path.exists` side-effect sequence before file helper entry.
- `task-5b-final-recheck-2.log`: **6/6, 0.889s**, includes those four controls,
  the retained-source deleted-row fix and actual periodic UNKNOWN matrix.
- Legacy NoDB cases explicitly model named unmanaged authority/absence through
  Session/boundary fixtures. Real unmanaged admission, in-flight first-LUN
  exclusion, unrelated-instance progress, native no-transaction and conductor
  controls remain in the new DB-backed tests and passed in the final run.

Selected RED/GREEN ledger (earlier logs remain available):

| Evidence | Actual observation |
| --- | --- |
| red-1 → green-2 | Early metadata inference and direct manager resume escaped retained ownership; 2/2 after fix |
| red-2 / red-3c → green-3 | Direct driver bypass and legacy reboot instead of owned connect/start; 8/8 |
| red-4 → green-4 | STOPPED/PAUSED were auto-started before desired-state fix; then 13/13 |
| red-5 / red-6 → green-5 | Pending mount absent at host_up / complete_deletion native-state bypass; then 14/14 |
| red-8 → green-7 | Both source-cleanup/local first-LUN admission orders allowed a race; source 8/8 |
| red-9 → green-8 | Capture did not atomically confirm parent source_capture; then source 8/8 |
| red-10 → green-10 | Stale XML backend still started; unobserved RUNNING incorrectly succeeded; direct driver cleanup escaped. 10/10 after fixes |
| red-11 → matrix-2/3 | Unqualified source directory was removed; now held before disconnect/domain/files. Initial matrix-2 share fixture used nonexistent ShareMapping.get_by_uuid; corrected to actual typed lookup |
| descriptor-diagnostic → focused-2 | Raw address-text comparison rejected semantically identical ordinary finish; accepted `_same_devices/_same_ports` now used. 45/45 in 11.610s |
| red-12 → final | Drifted managed LUN address was allowed to start; now controller/allocation frontend validation blocks before VIF/connect/start |
| red-13 → recheck-2/final | Deleted Instance/Topology + feature disabled lost closed source-row protection at direct file receiver; now retained source rows still block |
| process-death + final | Real file-backed SQLite child `os._exit(73)` leaves actual FC DISPATCHED; no reconstructed scope/send on startup. Separate from in-process cancellation UNKNOWN |
| conductor-1 + final | Actual manager startup and dispatch reply loss through serialized conductor with compute SQL disabled; 2/2 originally |
| vif-1 + final | Actual LibvirtGenericVIFDriver → owned legacy_tap under winning NativeControl; 1/1 |
| source-wire + final | Actual source get/claim/dispatch/confirm/finish with compute SQL disabled. First test assertion misread wire.calls tuple as JSON; fixture assertion corrected; consumer had completed |

red-7/7b were missing-interface/import fixture failures, not behavioral RED.
Earlier regressions-1: 107 tests, 102 passed, four NoDB fixture errors and one
expected OVO hash mismatch; regressions-2 corrected five passed. These were
superseded by the full final covering result above.

### Static quality gate

Exact established checker, no new ignores or dependencies:

```sh
PYTHONDONTWRITEBYTECODE=1 \
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages \
.venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5b-style.py
```

`task-5b-style.py` derives changed + new Python paths against exact base3907da9,
materializes baseline versions, and maps unchanged lines for exact classification.
Command policy: `flake8 --isolated --select=E,F,W
--ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731`.
`task-5b-style-final.log`: **current raw exit0/findings0; baseline raw exit0/
findings0; exactly retained0; introduced0**, all **19 Python paths**.
Initial introduced findings were fixed; cached autopep8/black formatting was
checked with AST equality. No formatter or package was installed.
`task-5b-static.log`: all19 compiled in-memory under .venv Python; `git diff
--check` exit0. No ignored-baseline waiver was used.

Environment: Python3.11.15, SQLite3.50.4, SQLAlchemy2.0.51,
oslo.versionedobjects3.6.0, oslo.messaging16.1.2, os-brick6.11.1,
os-vif4.1.0, ovs3.5.0, ovsdbapp2.11.0. Nova is source checkout, not installed
package metadata. Existing runner warns about macOS syscall shim and missing
storage_client (VSBD cannot run), pbr/distutils, inspector/SQLAlchemy, Eventlet,
oslo-policy JSON/default rules. System Python3.14 AST inspection also warned
about pre-existing return-in-finally syntax; supported .venv3.11 compilation
passed. No Linux/libvirt/FC/NFS/Ceph cluster, MySQL
multi-process contention, deployment, fencing or actual etcd qualification claim.

## Exact interfaces / versions

- `InstanceDeviceMutation.VERSION = MIN_VERSION = 1.8`; tested hash
  `1.8-061b5af7a9a37d8270b7a86e1fc31218`. Explicit old1.7 serialization refusal
  joins existing older-version controls. Service71 / compute RPC6.7 unchanged;
  no new public compute route. New methods are OVO/conductor class methods.
  Old conductors lacking methods cannot provide an effect grant; no SQL fallback.
- `startup_admit(context, token_id, instance_uuid, project_id, host, executor,
  action, enabled)` returns None only coherent unmanaged absence with disabled
  qualification, otherwise one immutable dict record. Under the instance CAS:
  current primary host, task state, open rows including WAITING and validated
  topology are read together. Request version1 contains `action`, all volume
  `bindings`, `binding={host,node,task_state,vm_state,topology_revision}`, and the
  full canonical topology without datetime bookkeeping.
- Exact row owner is compute/executor UUID/host/generation1, plus record revision
  and admission generation. Fixed actions in `nova/db/main/startup.py:ACTIONS`.
  `startup_check/dispatch/confirm/unknown/finish` require that retained owner and
  revision. Grant contains id/token_id/phase/seal_hash/revision/owner_generation.
  Saved DISPATCHED/UNKNOWN is never returned as a fresh invocation.
- `nova.compute.lun_startup.Session.native` dispatches first, then constructs
  `Invocation(NativeControl)`, joins native workers, and confirms only on settled
  completion. Nonempty VIF input uses accepted `network_adapters.driver_for_interface`;
  share uses actual manager/driver helper with explicit child scope; storage uses
  accepted `NativeAdapter.execute_connection(...scope=Invocation)` factory.
- **5c seam:** `connect:<bdm_uuid>` accepts exact connect intent bound to admitted
  BDM UUID/attachment/volume/CI hash/protocol identity and nonempty saved allocation
  WWID. `startup_confirm(...grant,{connection_info,identity})` atomically saves CI
  with the connect receipt; only local device_path/multipath_id may change.
  Subsequent checks substitute that confirmed CI. Existing XML frontend, both
  scopes' exact disk source path, saved WWID and current connection identity are
  checked before create; RUNNING is observed afterward. 5c extends the actual
  generalized native/CI-save consumer, not a fabricated ordinary token.
- `startup_finish` atomically writes permitted metadata additions and terminal
  receipt. Managed metadata only fills missing canonical machine; no new defaults.
  Share mapping status is written only with confirmed parent resume, not just
  mount availability. No standalone generic metadata writer was introduced.

## Mount restart interface

`startup_mount_references(context, host)` uses primary reader and pages100 over
fixed startup kinds. It returns `current=[(intent,result)]` per latest
(instance,mapping) ordered by admission_generation/grant revision, and **all**
DISPATCHED/UNKNOWN `pending` intents. A later confirmed umount removes an older
mount from current. Conflicting/pending keys remain uncertain across generations.
`restore_mounts` holds external host mount gate, calls host_down, waits active
users to quiesce, restores current + pending, then exposes host_up. Called from
actual libvirt `_set_host_enabled`, including reconnect; not only manager startup.

Native startup produces mount children. Tests of later umount history use explicit
protected 5e producer fixtures, never reconstruct a native scope from that row.
**5e must implement actual owning lifecycle/umount dispatch and complete parent
semantics using this child shape/host gate, and keep the enumerated fixed kinds
in sync if it introduces other lifecycle kinds.** No claimed positive stop/delete
body or actual umount producer is hidden in this report.

## Route matrix

| Actual boundary | 5b behavior / evidence |
| --- | --- |
| driver early metadata writer and direct caller | Coherent metadata admission before inference/save; retained owner refusal, canonical managed data, selected unmanaged metadata regressions |
| manager `_init_instance`, `_resume_guests_state`; direct driver resume | Actual positive canonical existing-domain restore; running only plug, STOPPED/PAUSED/config-disabled controls, UNKNOWN/DISPATCHED/reply loss/moved host/DB failure holds |
| `_complete_partial_deletion`, `_complete_deletion`, `_reset_live_migration` | Outermost fixed admission; no task/error/resource writes from legacy body under retained owner |
| interrupted build, build timeout, reclaim | Before first error/delete/state effect; fixed admitted later-consumer row or existing refusal |
| running-deleted cleanup | noop/log unchanged; shutdown/reap protected before power/events/volumes |
| power sync / `_stop_unexpected_shutdown_instance` | Power cache observations remain allowed; stop/force-stop/delete ownership checked before effect; actual unmanaged regressions |
| lifecycle migration event, `power_update` | Independent port-activation admission; power_update outside exception/revert decorators, no new unsupported libvirt power capability |
| rescued/shelved/unconfirmed resize timers | Before unrescue/offload/confirm or migration status overwrite; missing instance checks retained evidence |
| `_destroy_evacuated_instances`, pending deletes, incomplete migration cleanup | Protected source consumer before both native and allocation/status stages; missing snapshot/generation held, no target BDI fallback |
| direct libvirt destroy/cleanup/delete_instance_files/lingering resources/_hard_reboot | Receiving backstop raises instead of reporting false success; actual live unmanaged resume grant may retain its legacy body; managed startup never uses it |
| `_poll_rebooting_instances` | Existing libvirt no-op preserved; no invented reboot effect |

Actual periodic UNKNOWN matrix covers named loops; completed-topology fixed-action
admission matrix demonstrates positive admission separately. Full lifecycle/migration
native positives are mandatory later units, as the brief's ownership split states.
Ordinary public-wire disk/CD-ROM attach, managed detach, swap identity and NIC
attach/detach finish feed strict startup without moving unaffected descriptors.
Relevant rollback/lost-finish/stale cases remain included in final selectors.

## Protected original-source handoff (5e/f/g/h and Task6)

`source_capture(context,snapshot_id,parent_id,revision,owner,grant)` requires
fixed parent kind in `PRODUCERS` and its winning sealed `source_capture` phase.
Arguments are exactly `{domain,directory,connector,migration_uuid}`. Capture
freezes original instance/project/id, producer/migration identity, source
host/node/executor/generation, topology revision/machine/allocations, original
BDM UUID/volume/attachment/CI, connector and optional exact local references.
It confirms parent source_capture and creates snapshot in the SAME transaction;
producer must reload updated parent revision. Capture is exact-receipt replayable.

Domain ref `{uuid,xml_sha256}`; directory ref `{path,device}` is retained evidence
only, never locality authorization. Every captured volume needs saved WWID and
matching allocation; generalized ordinary-volume capture is a later producer gate.

`source_get/source_find/source_claim/source_dispatch/source_confirm/source_unknown/
source_finish` are purpose-specific OVO methods. Cleanup identity is exact
`{host,node,generation}`; compute also matches original host. Later trusted
producer/coordinator integration supplies `compute._source_cleanup_identity`;
it is absent by default, so periodic routes do not invent it. Lease expiry is
not a retirement receipt or fencing proof. Confirmed target remains Masakari→Ironic
and etcd, with durable DB/receipts authoritative.

Consumer verifies retained parent `source_capture`, `source_retire`,
`target_handoff`: exact grants/seal hashes/output hashes, snapshot id/hash/source
original generation, matching parent/project and no unresolved parent phases.
First two output `{snapshot_id,snapshot_hash,source_generation}`; target additionally
`{host,node,topology_revision}` (integer >= captured revision). Current target
host/node must match; post-delete receipt must explicitly target no host. Actual
source retirement/exclusion and transfer producers remain mandatory5e/f/g/h.
Fixtures are explicit protected producer fixtures, not evidence of an implemented
migration/fencing workflow.

Source rows intentionally have closed_at from capture: they must not reserve the
current target instance. Captured/running/UNKNOWN rows remain retained, enumerated
by purpose-specific source methods; deleted-row `startup_protected` includes them.
Claims serialize on the retained source row. Ordinary volume and LUN admission
lock matching source rows in UUID order, pages100, before publishing intention;
no DB transaction spans native I/O. Both orderings are tested. Once cleanup owns
or is UNKNOWN, unknown identity cannot acquire overlapping local resources.

Resource comparison is **qualified source host + volume ID + device_path + saved
normalized WWID**. Same WWID on another target host is allowed; same-host users or
pending unknown/new WWID cannot be asserted disjoint. Proven different nonempty
WWID/path/volume stays concurrent. No fleet-wide coordinator/host lock added.

Required phase sequence: optional `source_domain_remove`, then
`source_disconnect:<original_bdm_uuid>` for each original binding. Confirm requires
exact `{state:ABSENT,snapshot_hash,phase}`. Original inactive-domain hash/UUID/state
and post-undefine absence are observed; original connection absence uses saved
WWID. Missing/uncertain proof retains ownership without replay/compensation.
Directory-bearing snapshots return captured with `source_files_locality_unproven`,
no phases/effects/completion. The reserved source_files phase is not dispatched
until a later qualified locality contract exists. Source success is only cleanup
success; it never publishes migration success, target state or target allocations.

## Remaining acceptance gates

Independent full review is required next. Before activation:5c full storage
regeneration/destination identity;5e complete local lifecycle/umount/files
producers;5f cold migration;5g live migration;5h evacuation/coordinator retirement;
Task6 operator handling and trusted generation/exclusion. Required source file
locality extension is separately recorded by root. No broad runtime readiness
or completion of those later units is claimed.


## Review-fix batch I1 + M1 — 2026-11-13

Status: **DONE_WITH_CONCERNS**, pending fresh independent review and the explicit
row-writer backend gate below. Fix base
`3570b02d281497399f7bf86ef7d82e1ef366cbd9`; sole writer `lun_startup_fix`.
Local fix commit is recorded at the end of this appendix. No schema, public
contract/OVO version, default-enable or deployment changes. No children,
installs, native/cloud/power operations, push or merge. The saved review's
Important I1 and Minor M1 are the complete scope of this batch.

### Result and exclusion argument

`nova/db/main/lun_source_cleanup.py:59` adds the internal DB-only
`publication_barrier(context, host)`. Inside the caller's cell writer transaction
it UPDATE-locks exactly the current `Service(host, binary='nova-compute',
deleted=0)` unique row and requires exactly one match. It does not take a cached
service ID, create missing services, use node-nullability as identity, or treat a
service's health/generation as executor authority. Missing host/service,
ambiguous match, SQLite BUSY/snapshot failure and backend transaction failure
cannot yield an operation grant. The stored source host selects the cleanup
anchor even after the VM has moved to its target. The existing owner/generation,
retirement, target-handoff and phase receipts still decide actual authority.

The UPDATE explicitly self-assigns both `report_count` and `updated_at`, bypassing
TimestampMixin's default timestamp update. No heartbeat, last_seen_up, created_at,
disabled/forced_down/admin fields are changed. The full persisted Service row is
compared before/after actual LUN admission, snapshot capture and successful
cleanup in the new positive test, including nondefault report count, timestamps
and operator flags. It passes. This row lock is not a heartbeat or liveness claim.

Both `lun_hotplug.admit` (`nova/db/main/lun_hotplug.py:380`) and volume-bearing
`device_mutation.begin` (`nova/db/main/device_mutation.py:401`) take the host
barrier BEFORE their existing instance barrier and source scan. Capture
(`lun_source_cleanup.py:89`) takes it before `journal._locked`, then checks that
both the freshly locked Instance and parent still name the selected source host.
A drifted host rolls back without a snapshot. Offloaded host=None work and
nonvolume ordinary work do not acquire this local-volume barrier.

Thus an admission A already past its source scan still owns the same host anchor
that new capture B must acquire. B cannot publish its absent row until A commits
or rolls back. If A commits, B's later cleanup claim sees A's durable intent (or
its durable BDM result); unknown identity cannot prove disjointness. If B's
cleanup claim wins first, the later admission sees running/UNKNOWN source state
and cannot publish its conflicting intent. Captured-only source rows continue
to allow local admission; their later claim then loses. Source rows that are
already succeeded have no remaining cleanup effect authority.

This does not depend on a second unprotected absence check. Source scans and
cleanup resource/owner proofs are populated current locking reads. InnoDB
REPEATABLE READ therefore cannot use an earlier consistent read view to hide a
new snapshot or a committed local admission. PostgreSQL READ COMMITTED sees the
current rows; stronger-isolation serialization errors remain refusal, never
success. The current-source-read-view cases have dedicated backend selectors.

The current Service row may be deleted/recreated. An in-flight holder excludes
the deletion's write to that row; after commit a replacement-anchor client must
still current-read the durable operation/source rows. If deletion/replacement
races such that the conditional write matches no row, it refuses. No stale
service ID can fork the namespace. A real-row replacement test preserves a
running cleanup's exclusion against both ordinary and LUN admission. Database
uniqueness prevents two current host/binary rows; count!=1 also refuses rather
than accepting an ambiguous anchor. There is no production auto-create path.

### Lock ordering and scope

The proof deliberately does not acquire a source-row write lock before instance
locks. An earlier candidate implementation did so; self-review removed that
inversion before the final production covering run.

| Entry/helper | Lock order and fresh validation |
| --- | --- |
| LUN `admit` | Service(host) -> own `instance_barrier` -> topology/open journal -> current source rows ordered by ID -> operation/task publication; commit before receiver/native work. |
| Ordinary `begin` with local volume IDs | Service(host) -> own `instance_barrier` -> current source rows ordered by ID -> normal topology/journal/binding checks -> ordinary intent; commit before receiver/native work. |
| `capture` | Read parent only to select host -> Service(host) -> `journal._locked` instance/topology/parent -> fresh host equality -> retained BDM/topology snapshot and source row insert -> parent capture receipt. Exact replay only reads the existing immutable receipt and grants no native effect. |
| `claim` | Initial source read selects immutable source host -> Service(host) -> validate expected captured revision/identity -> `_proof` -> final source revision/owner CAS. It does NOT lock the source row before `_proof`. If the initial read was stale after waiting for another claim, the final CAS loses. Running/replayed claim refuses before proof. |
| `_proof` | Current source-local Instances PLUS the retained producer Instance, even when it is now on the target host, ordered by UUID -> current producer journal -> current host-local operation/binding rows. Local BDM lookup uses the already locked local UUIDs; it does not acquire a new joined Instance lock after journals. Unknown storage identity can belong to any source-local instance, so those instance anchors are required before reading local journals. No remote fleet scan. |
| `dispatch`, `confirm`, `finish` via source `_locked` | Validate token/owner/revision/status using initial read -> same instance-first `_proof` -> final source-row CAS. No source write lock or Service lock is retained across native I/O. `_locked(check=False)` for UNKNOWN takes only the final source CAS and never later waits for an instance. |

Normal instance/journal/BDM writers cannot be waited for after acquiring their
instance out of order: `_proof` locks the source-local instances and retained
target instance first. The retained parent is not first locked while holding an
operation row. Publication/claim Service scopes also serialize the paths that
would otherwise take multiple captured source rows in different orders. Current
backend ordering/deadlock behavior remains part of the explicit backend gate;
any detected deadlock/serialization error must abort, never grant native work.

All locks are DB-transaction-local. No native-operation/global host lock,
transaction over I/O, fleet coordinator, manufactured ordinary token or etcd
lease inference was added. Disjoint local ordinary admission and qualified other
host LUN admission both succeed from inside the actual source disconnect peer
callback while cleanup is in progress. The disjoint callback explicitly proves
no DB transaction is active at native entry. Those controls retain original
source CI and target independence. OVO/conductor-only compute access, typed
receipts, deleted-row protection, UNKNOWN retention and existing source-file
locality refusal remain intact.

Later producers must call the public capture OVO/DB transaction boundary before
host/BDM transfer, after persisting the parent grant. They must not nest it under
an already-held caller instance/journal lock: host publication ordering is the
DB helper's documented precondition. No new public wire method/version is needed.

### Regression coverage and RED/GREEN ledger

New source tests are in
`nova/tests/unit/compute/test_lun_source_cleanup.py:43` (missing LUN anchor),
`:53` (ordinary), `:69` (cleanup), `:83` (service replacement), `:114` (host drift
after anchor selection), `:144` (unchanged complete Service row), `:725`
(disjoint native-entry admission), `:770` (other-host native-entry admission).
Existing source-first/admission-first, UNKNOWN, stale generation, same-WWID local
versus target-host, original references and deleted-row controls remain in the
same executed module.

`SourcePublicationTest` at `:836` uses a real file SQLite cell, independent
contexts and bounded thread events. A pauses after its real source scan and
before publishing. B attempts the FULL real capture -> protected fixture
retirement/handoff -> actual source consumer claim/dispatch/native path. The
fixture waits until B attempts a DB write, then releases A after a bounded wait.
It asserts one authority path, one winning durable intent/task, captured cleanup
without owner/grant leakage, and zero losing native effects. The protected
fixture was factored into `_prepare_source`/`_handoff_source` solely to run this
entire competing path; migration/HA producer implementation is still deferred.
SQLite may reject B with BUSY before overlap, in which case B retries in a new
transaction after A commits and cleanup then loses to durable intent. **That is
SQLite serialization/protocol evidence, not reproduction of concurrent InnoDB
writers.** No race loops or native emulation claims.

`SourcePublicationBackendTest` at `:1009` contains the same two full-path tests
plus stale-read-view tests for both LUN and ordinary entry. It requires an
explicit dedicated EMPTY disposable MySQL/MariaDB or PostgreSQL database via
`NOVA_SOURCE_PUBLICATION_DB`, refuses a nonempty database, creates/drops its test
schema, and sets MySQL REPEATABLE READ or PostgreSQL READ COMMITTED explicitly.
All four are skipped locally because no backend is available. On old source the
independent writer backend permits B's capture/handoff/cleanup while A's intent
is invisible; after A resumes both paths have authority, so the authority/native
assertions fail. That is the static expected RED; it was NOT executed here.

M1 positive: `test_lun_startup.py:768`
`ManagedStartupTest.test_direct_managed_metadata_preserves_and_fills_saved_machine`
invokes the actual direct libvirt metadata writer and real DB twice: first with
canonical machine/SCSI/operator metadata present, then with only saved machine
metadata removed. Today's configured machine default deliberately differs.
Canonical metadata and saved topology/XML remain unchanged; only the absent
saved machine value is filled. No Session/default-inference stub supplies the
result. It passed before source changes once the fixture API typo was corrected;
this was missing coverage, not a new proven metadata behavior defect.

Saved logs (all under this ignored SDD directory):

| Log | Exact classification |
| --- | --- |
| `task-5b-fix-red-1.log` | 3 tests: 2 behavioral FAIL (missing Service still admitted LUN/ordinary), 1 fixture ERROR (nonexistent metadata-delete API). Test process failure; shell tail wrapper exit was not test exit. |
| `task-5b-fix-red-2.log` | Exit1,7 tests:2 behavioral FAIL,2 fixture ERROR (CellDatabases manager lookup),2 backend SKIP, metadata positive PASS. |
| `task-5b-fix-red-3.log` | Exit1,3 tests:2 fixture ERROR (testtools assertRaises context-manager misuse),metadata positive PASS. |
| `task-5b-fix-red-4.log` | Exit1,5 tests:2 SQLite BUSY upgrade ERROR,2 backend SKIP,metadata positive PASS. Not an I1 behavioral reproduction. |
| `task-5b-fix-green-1.log` | Exit1,54 tests:50 passed,2 SQLite BUSY ERROR at new barrier,2 skipped. BUSY is now translated to refusal consistently with instance_barrier. |
| `task-5b-fix-green-2.log` | Exit0,57 tests:55 passed,2 backend skipped. |
| `task-5b-fix-publication.log` | Exit0,6 tests:3 passed,3 backend skipped (intermediate selector set). |
| `task-5b-fix-controls.log` | Exit0,4/4: new disjoint/other-host native-entry controls and corrected actual local/remote OVO Service fixtures. |
| `task-5b-fix-covering-1.log` | Exit1,223 tests:217 passed,2 OVO fixture ERROR (missing explicit Service),4 skipped. |
| `task-5b-fix-covering-2.log` | Exit0,225 tests:221 passed,4 skipped,36.628s; source claim-order adjustment occurred during this run, so the later final run is authority for final production. |
| `task-5b-fix-covering-final.log` | **Exit0,225 tests:221 passed,4 backend skipped,37.056s.** Final production code. Exact31-selector argv on first line and in `task-5b-fix-tests.txt`. |
| `task-5b-fix-effects.log` | **Exit0,29 tests:25 passed,4 backend skipped,7.956s.** Latest strengthened full-effect source-publication tests and shared source fixtures. Production unchanged since covering-final. Subsequent edit only shortened a comment for E501. |

Final covering command was run by subprocess argv, preserving each selector:

```sh
.venv/bin/python validation/run-unit.py <each line of task-5b-fix-tests.txt>
```

The31 selectors are the prior exact30-selector Task5b acceptance set plus
`nova.tests.unit.compute.test_lun_owned_connection`. They include the full
source/startup modules, direct DB LUN/ordinary admission, OVO and real serialized
conductor, public ordinary disk/CD-ROM/detach/swap/NIC completion paths, core LUN
connector ownership and named existing unmanaged manager/libvirt controls.
Explicit Service fixtures were added only to affected feature test fixtures;
no global Nova test fixture was changed. Latest changed-fixture command:

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_source_cleanup
```

Backend qualification command, NOT run locally (substitute an authorized empty
local test database; credentials need not be printed):

```sh
NOVA_SOURCE_PUBLICATION_DB='<disposable-mysql-or-postgresql-url>' \
.venv/bin/python validation/run-unit.py \
  nova.tests.unit.compute.test_lun_source_cleanup.SourcePublicationBackendTest
```

No available mysqld/mariadbd/postgres tooling was discovered by root. Denied
Docker/network actions were not repeated. No installation, service startup,
remote DB or escalation was attempted. The four unexecuted backend tests are an
explicit remaining gate for root/reviewer; SQLite does not replace them.

### Static checks, self-review and downstream gates

Final established E/F/W check on ALL12 changed Python paths against exact fix
base3570b02, using unchanged policy/no new ignores:

```sh
PYTHONDONTWRITEBYTECODE=1 \
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages \
.venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5b-fix-style.py
```

`task-5b-fix-style-final.log`: current raw exit0/findings0; baseline raw
exit0/findings0; exact retained0; introduced0. Earlier E501 findings were fixed,
not waived. Policy remains `--isolated --select=E,F,W
--ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731`.
`task-5b-fix-static.log`: all12 paths compiled in-memory with .venv Python3.11;
`git diff --check 3570b02d281497399f7bf86ef7d82e1ef366cbd9` exit0.

Self-review checked each production call site, missing/replaced anchor refusal,
source-versus-target host selection, current-read and absent-row argument,
instance-before-journal lock ordering including the target-resident producer,
claim replay/CAS, Service field preservation, actual OVO access, and the effect
assertions in the rewritten concurrency fixture. It is not independent review.

Environment warning classifications are unchanged: macOS capability shim and
missing storage_client mean Linux syscalls/VSBD cannot run; existing
pbr/distutils, SQLAlchemy/debtcollector, Eventlet and oslo-policy warnings remain.
These outputs are not warning-free, Linux/libvirt/SAN/guest/HA or deployment
qualification. No dependency upgrade or warning mask was introduced.

Tasks5c/e/f/g/h/6/7 remain mandatory and unreleased. In particular actual
migration/HA pre-transfer producers, safe source-file locality, target identity
regeneration, lifecycle bodies, fencing/exclusion and uncertain native outcome
reconciliation are not absorbed by this fix. No feature activation is authorized.

Local fix commit: `db5289075e6009fe8449e74a6999f0adadfc8c1e` (`Fix source snapshot publication exclusion against volume admission`). Tracked worktree clean after commit; full base-to-HEAD whitespace check exit0. Ignored evidence/report files were not force-tracked.
