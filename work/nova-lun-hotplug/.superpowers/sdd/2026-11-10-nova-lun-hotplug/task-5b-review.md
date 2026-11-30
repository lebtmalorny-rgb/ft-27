# Task5b independent review — 3907da9..3570b02

## Spec Compliance

- ❌ Issues found: the original-source exclusion contract has a concurrent snapshot-publication gap (I1). The bounded startup, periodic admission and existing-snapshot source consumer are otherwise implemented within the assigned Task5b boundary.
- ⚠️ This is a task gate, not whole-feature acceptance. Tasks5c/e/f/g/h/6 remain mandatory; neither deferred-action admission nor protected producer fixtures prove their native lifecycle/migration bodies.
- Reviewed base `3907da947711f514b7fd375f9e8aba90bad868f7` through head `3570b02d281497399f7bf86ef7d82e1ef366cbd9`.

## Strengths

- `nova/db/main/startup.py:70`, `:185`, `:362`; `nova/compute/lun_startup.py:90`: coherent instance-barrier admission and fixed dispatch/confirm/finish methods precede construction of the live native invocation. Duplicate phases and unresolved effects cannot authorize a second physical send. The typed CI writer changes only permitted local connection fields and binds the result to the admitted BDM/attachment and WWID.
- `nova/compute/lun_startup.py:126`, `:218`, `:353`, `:456`: the actual early metadata writer and existing-domain startup use retained canonical data. Managed startup checks both XML scopes and connection receipts, observes RUNNING after start, and retains user STOPPED/PAUSED and host-boot configuration eligibility. `nova/tests/unit/compute/test_lun_startup.py:766` and adjacent managed controls exercise the actual manager/driver route with NEW-LUN disabled, rather than only an admission mock.
- `nova/compute/lun_startup.py:470`; `nova/db/main/startup.py:430`; `nova/virt/libvirt/volume/mount.py:164`: reconnect reconstructs current mount references and all pending children before host_up. Later confirmed umount removes the historical mount; UNKNOWN remains exclusion evidence. Actual share/status and history controls are at `nova/tests/unit/compute/test_lun_startup.py:785`, `:902`, `:909`.
- `nova/compute/manager.py:12080`; `nova/compute/lun_startup.py:524`: power_update admission is outside task-reverting exception decorators. Other named periodic/event guards precede native/state effects; observation-only power cache updates remain permitted. The actual UNKNOWN receiver matrix is `nova/tests/unit/compute/test_lun_startup.py:533`; completed-topology admission at `:1059` is correctly distinguished from deferred native completion.
- `nova/db/main/lun_source_cleanup.py:59`, `:185`, `:364`, `:433`; `nova/compute/lun_source_cleanup.py:23`: protected capture, independent retirement/handoff receipts, source identity, exact phase grants and original CI survive target BDM rewrites and instance deletion. The source consumer never substitutes target BDI, powers off a guest or declares migration success. Directory-bearing snapshots remain unfinished before effects, as explicitly allowed by the source-files handoff.
- `nova/objects/device_mutation.py:323`; `nova/tests/unit/compute/test_lun_source_cleanup.py:586`: new purpose-specific methods use OVO/conductor indirection, with SQL-disabled consumer coverage and the object contract raised to1.8. The retained deleted-row backstop has an actual direct-receiver test at `nova/tests/unit/compute/test_lun_source_cleanup.py:606`.

## Issues

### Critical

- None established.

### Important

**I1 — A source snapshot inserted after the admission scan is outside the exclusion protocol.**

- Evidence: `nova/db/main/lun_source_cleanup.py:509` scans only already-visible source rows; at `:528` an empty result returns without acquiring any common reservation. `capture` independently inserts its first protected row at `:172`, under a different instance's parent authority. `claim` (`:364`) and `dispatch` (`:433`) check only the operations/BDMs visible to `_proof` (`:185`). LUN/ordinary callers invoke this scan before publishing their own admission record (`nova/db/main/lun_hotplug.py:380`; `nova/db/main/device_mutation.py:394`).
- Concrete interleaving: admission A for another local VM passes its source-row scan while no matching snapshot exists, then pauses before committing its durable intent. Source producer B captures its original references, completes the protected retirement/handoff and claims/dispatches cleanup; its queries cannot see A's uncommitted intent. A resumes and commits without checking the newly captured/running source row. Both operations now possess authority, so A can connect while B disconnects the overlapping local resource. No arbitrary mutation or fabricated cleanup grant is needed; B uses the required later producer sequence. Distinct unknown volume identity is explicitly not accepted as proof of disjoint storage, so single-attach volume rules do not settle this local-resource race.
- This is a static concurrency defect, not a claimed reproduced SAN/MySQL failure. It applies to a backend permitting concurrent writers on different instance rows. InnoDB REPEATABLE READ additionally keeps ordinary SELECTs on their initial snapshot; a later plain refresh/scan is not generally a fresh-view remedy. [MySQL transaction isolation documentation](https://dev.mysql.com/doc/refman/8.4/en/innodb-transaction-isolation-levels.html).
- Required fix: make new snapshot publication participate in the same durable exclusion protocol as local admission, or add a rigorously ordered fresh check before granting native volume effects that also handles this publication interleaving. Preserve scoped concurrency, deterministic lock order and no transaction over native I/O; do not merely add another unprotected absence query.
- Required regression: pause a real independent admission transaction after its source scan and before publication, then capture/claim/dispatch a new protected snapshot from another instance, release admission, and prove that one caller loses before native I/O and without leaked task/token. Cover LUN and ordinary entry paths on a backend that permits the overlap, plus the already-existing snapshot orders. `nova/tests/unit/compute/test_lun_source_cleanup.py:312`, `:354`, `:534` currently use a snapshot created first and committed sequential calls; they cannot expose this race. The author correctly disclaims MySQL multi-process qualification, but that disclaimer does not complete the assigned exclusion guarantee.

### Minor

- `nova/tests/unit/compute/test_lun_startup.py:210` covers early metadata refusal, but the diff does not add the requested direct positive completed-managed metadata-writer control. Add a real-DB case preserving existing canonical metadata and filling only a missing saved machine value, with today's defaults deliberately different. The legacy libvirt metadata regressions stub the new Session (`nova/tests/unit/virt/libvirt/test_driver.py:23989`), so they do not supply this control.
- Validation output is not pristine: the author reports macOS syscall/VSBD availability and pbr/distutils, SQLAlchemy, Eventlet and oslo-policy warnings. These are environment/pre-existing limitations, not an established introduced code defect; do not describe the covering run as warning-free or as Linux/storage qualification.

## Checks performed and limits

- Read binding review brief, Task5b requirements/root dispositions, wire handoff, complete author report, source-files handoff and task-reviewer template.
- Read the complete supplied package exactly once in consecutive bounded chunks, lines1–5238. No diff regeneration, whole changed-file rereads, git state commands, dependency changes, child agents or native/cloud/power actions.
- Named bounded follow-ups: (1) metadata's Optional-return inference tail and configured property list, to check strict writer compatibility; no additional defect established; (2) accepted NativeAdapter connection intent/execute/observe, to check original connection binding; (3) existing mount get_state/host_down, to check reconnect ordering; (4) accepted journal instance barrier/binding/grant helpers, to check fresh authorization and replay behavior; (5) DB engine setup and installed oslo_db isolation configuration for the source-publication concurrency risk. No explicit isolation override was found in those checked setup paths.
- One non-executing SQL compilation probe checked whether the source-row UPDATE is truly a physical no-op: SQLAlchemy emits `updated_at` as well as revision. Therefore unchanged revision alone is **not** reported as a defect. I1 concerns an entirely absent/new row, not that discarded hypothesis.
- No suites/style rerun. Root supplied verified exact30-selector evidence:183/183,19.040s;19-path in-memory compilation/style0; full-range whitespace check clean. Prior failed/fixture-error/interrupted attempts remain separate from that final result. No concurrent MySQL or native SAN reproduction was attempted in this review.

## Named downstream uncertainties

- **5c:** `nova/compute/lun_startup.py:306`/`:353` and `nova/db/main/startup.py:185`/`:294` are the existing-domain/typed-CI seam. Missing-domain XML, ordinary-volume regeneration and destination identity remain required positives; the ordinary descriptor-finish controls establish preserved frontend followed by running startup, not full reconnect for those devices.
- **5e:** `nova/compute/lun_startup.py:485` leaves fixed admitted actions open for their owning lifecycle receiver. Implement actual stop/delete/reclaim/timeout/power-update bodies with exact receipts and task semantics, including real umount producers and mount history enumeration. Admission-only tests cannot release these actions as complete.
- **5f/g/h:** `nova/db/main/lun_source_cleanup.py:59`/`:185` needs actual pre-transfer capture and protected source-retire/target-handoff producers, trusted source host/node/executor generation, connector/exclusion evidence, and positive cold/live/evacuation flows. I1 must be fixed in the common protocol before those producers are accepted. The captured connector is evidence, not independently demonstrated current initiator qualification.
- **5e/f/g/h source files:** directory snapshots intentionally stop at `nova/db/main/lun_source_cleanup.py:383`; add protected resource-bound locality evidence and positive safe file cleanup per `task-5-source-files-handoff.md`. Stored path/device, raw shared-storage probes and absent local files are not such evidence. The current positive domain/CI consumer is not complete migration cleanup.
- **Task6/5h:** trusted generation/exclusion disposition, Masakari→Ironic/etcd integration and remote effect retirement remain unproven. The retained FC nested-callback liveness limitation is not resolved by cancellation or child-process exit tests. Local source/unit results do not establish Linux/QEMU/SAN/guest/HA readiness.

## Assessment

**Task quality: Needs fixes.**

The startup/receipt split and bounded source consumer are well structured and substantively tested. The new snapshot-publication race prevents accepting the claimed durable source/local-admission exclusion; fix I1 and add its true overlap regression before the Task5b gate, retaining all later integration gates.
