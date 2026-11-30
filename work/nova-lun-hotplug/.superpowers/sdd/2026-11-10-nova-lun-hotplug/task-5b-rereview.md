# Task5b I1 + M1 independent re-review

## Spec Compliance

- ✅ Source fix compliant with the bounded I1/M1 brief. I1 is closed by the common publication protocol and current-read changes; M1 is closed by the actual managed metadata-writer positive control. No new source defect established in this fix batch.
- ⚠️ Four independent-row-writer backend tests remain unexecuted. This source verdict is not a backend execution pass or release decision. Root owns disposition of that explicit evidence gate and the later integration gates.
- Exact range: `3570b02d281497399f7bf86ef7d82e1ef366cbd9` → `db5289075e6009fe8449e74a6999f0adadfc8c1e`.

## Strengths and finding closure

- **I1 — closed in source.** `nova/db/main/lun_source_cleanup.py:59` acquires the current host/binary Service anchor inside the transaction. Both LUN admission (`nova/db/main/lun_hotplug.py:380`) and ordinary volume admission (`nova/db/main/device_mutation.py:401`) acquire it before their instance lock and source scan. Capture (`nova/db/main/lun_source_cleanup.py:112`) acquires the same anchor before publication. Thus an admission paused after the empty scan still excludes a new capture until its intent commits or rolls back; the formerly absent row cannot be published through that window.
- `nova/db/main/lun_source_cleanup.py:552` uses populated locking source-row reads; `_proof` at `:221` similarly reads current instance/producer/operation/BDM state. These address the earlier consistent-read/ORM-state concern, rather than relying on an additional plain absence query. A captured row may permit admission, but its claim (`:412`) must subsequently see the committed intent or BDM. Running/UNKNOWN state continues to exclude conflicting new local work.
- `nova/db/main/lun_source_cleanup.py:59` locks by the current host/binary/deleted predicate, not a remembered Service ID; missing/ambiguous anchors refuse. `nova/db/main/models.py:139` supplies the relevant host/binary/deleted uniqueness, and the existing `nova/db/main/api.py:375` service deletion writes the same row. An in-flight successful holder therefore excludes replacement until commit; a replacement client must still current-read durable source records. The real-row replacement/refusal controls are `nova/tests/unit/compute/test_lun_source_cleanup.py:43`, `:53`, `:69`, `:83`.
- The anchor explicitly self-assigns updated_at as well as report_count, preserving timestamp/admin/liveness data rather than creating a heartbeat. The whole persisted Service-row comparison at `nova/tests/unit/compute/test_lun_source_cleanup.py:144` includes nondefault operator flags and timestamps across admission, capture and actual cleanup. Host drift after choosing an anchor is checked against the freshly locked parent/Instance and tested at `:114`.
- `_proof` (`nova/db/main/lun_source_cleanup.py:221`) obtains source-local Instances plus the retained producer Instance even after it resides on the target, ordered before producer/operation journals and BDMs. Claim does not first hold the source-row write lock; its final revision/owner CAS rejects a stale initial read. Source dispatch/confirm/finish retain that instance-before-journal proof order; UNKNOWN does not acquire a later instance lock. No native I/O runs inside those transactions.
- `nova/tests/unit/compute/test_lun_source_cleanup.py:892` exercises the full competing path: paused real admission versus capture, protected producer handoff, actual consumer claim/dispatch and native peer. It asserts a single winning intent/task and no losing cleanup owner/grant/effect. This is materially stronger than a capture-only or mocked claim assertion. The original source-first/admission-first controls remain, and disjoint local and other-host admissions actually proceed inside the disconnect callback (`:725`, `:770`), including a no-active-DB-transaction assertion.
- **M1 — closed.** `nova/tests/unit/compute/test_lun_startup.py:768` calls the actual direct metadata writer against real DB state twice, preserving existing canonical machine/SCSI/operator metadata and then restoring only the missing saved machine value while today's machine default differs. It compares persisted metadata, the caller object, saved topology, XML and zero native effects; no Session/default-inference stub supplies the positive result.

## Issues

### Critical

- None established.

### Important

- None established in the reviewed fix source.

### Minor

- No new finding. The previously disclosed environment/dependency warnings remain qualification limitations; the evidence is not warning-free or Linux/SAN qualification.

## Checks performed

- Read `task-5b-fix-brief.md`, the complete appended I1/M1 author report from line269, and the complete supplied fix package once in bounded consecutive chunks, lines1–1394. Earlier complete Task5b review/global constraints remain applicable.
- Named outside-diff checks only: Service uniqueness and deletion/update behavior for replacement/timestamp assumptions (`nova/db/main/models.py:139`; `nova/db/main/api.py:375`, `:565`), and the accepted journal `_row`/`_cas` for freshness and stale-claim CAS (`nova/db/main/device_mutation.py:43`, `:245`). No broad predecessor re-audit.
- No suite/style rerun, dependency changes, native/cloud/power actions, children, git/index/HEAD mutation or source writes. Only this ignored report was written.
- Used root-verified execution evidence: final covering run225 total/221 passed/4 backend skips in37.056s; strengthened source fixture run29 total/25 passed/4 backend skips in7.956s. Production was unchanged between those runs. Root also verified all12 changed paths compile, current/base E/F/W findings0, clean full-fix whitespace check and exact HEAD/parent/tree. Prior fixture failures, SQLite BUSY failures and interrupted/intermediate attempts are not counted as final passes.

## Remaining evidence and integration gates

- **Independent-row-writer gate:** execute all four `SourcePublicationBackendTest` selectors (`nova/tests/unit/compute/test_lun_source_cleanup.py:1009`) on authorized disposable MySQL/MariaDB REPEATABLE READ and PostgreSQL READ COMMITTED environments as applicable to supported backends. The two inherited tests cover full competing authority paths; `prior_read_view` at `:1019` covers stale read views for ordinary and LUN admission. Inspect real lock waiting/order, current-read behavior, and failure/rollback outcomes. These were skipped locally; expected old-source RED and fixed-source GREEN on those backends are static expectations, not recorded executions. SQLite's global-writer serialization/refusal is separately useful evidence and cannot replace this gate.
- **Integration contract:** later capture producers must enter the documented public OVO/DB boundary before transfer and without already holding a caller instance/journal lock that reverses Service → instance → journal ordering. They must not infer executor authority or storage retirement from the Service anchor, a recreated service or an expired lease.
- **Unchanged mandatory tasks:**5c storage/XML regeneration and destination identity;5e actual lifecycle/umount/delete bodies;5f/g/h real pre-transfer capture, retirement/handoff and positive cold/live/evacuation flows; protected source-file locality and positive file cleanup;Task6 uncertain-effect/generation/exclusion handling;Task7 final integration/qualification. Masakari→Ironic/etcd and Linux/QEMU/SAN/guest/HA acceptance remain unproven. No feature activation is implied by this re-review.

## Assessment

**Task quality: Approved for this source fix batch.**

The shared transaction-local publication anchor closes the missing-row race while current locking reads and preserved instance-first proof ordering address stale views and lock inversions. I1/M1 have no remaining source finding; backend execution and later-task evidence remain explicit unresolved gates for root, not claimed successes.
