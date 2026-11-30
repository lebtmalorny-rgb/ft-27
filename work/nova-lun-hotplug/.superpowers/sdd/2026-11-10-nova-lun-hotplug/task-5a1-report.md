# Task5a1 — cell admission and receipt foundation

Status: DONE_WITH_CONCERNS; ready for independent review. Base:
`8a95a09af24097c5139bfbf14fdf9798cec7e272` (reviewed Task4b); branch
`feature/lun-hotplug`. Scoped commit: `4faf35e9b38c4f268cb7c48a96290503504b2410`
(`Add cell device admission and immutable mutation receipts`).
Final review HEAD after I1 correction: `7a221ea899e2dd735d7b1734e198238c8319ece9`.
Review range: `8a95a09..7a221ea`.
This is foundation only, not complete Task5a or activation permission.
One implementer; no children, dependency installation, native operations,
remote changes or service restarts. The controller accepted the four bounded
preparation decisions and the OVO naming correction described below.

Commit command: `git commit -m "Add cell device admission and immutable mutation receipts"`
returned exit0;20 files,2176 insertions/25 deletions. `git diff --cached
--check` returned0 before commit. Post-commit `git status --short` is empty.

## Implemented contract and self-review

- One expand migration `c7e5f3b0128d` adds the DB-only BIGINT admission counter
  and retained mutation table with the specified protected JSON, independent
  owner generation/revision, closed_at and compound indexes, without FK/cascade.
  Existing rows and creates receive counter0. Instance OVO is unchanged.
- One real instance compare-and-increment barrier serializes admission, ordinary
  writers and LUN writers. It preserves observable `instances.updated_at`.
  SQLite BUSY/SNAPSHOT becomes a conflict with full transaction rollback; no
  native retry is introduced. Existing generic DB retry decorators remain.
- Exact token/request/project/instance replay precedes mutable admission and
  changes no counter. Managed/lifecycle begin is exclusive. Unmanaged ordinary
  tokens coexist; admitting/completing one does not revoke another. Fresh LUN
  admission rejects retained open/waiting records and retains Task4a checks.
- Fixed flow1 `volume_attach` implements compute BDM reservation, API attachment
  create receipt, exact BDM binding and a final compute attach receipt contract.
  Actual Cinder/libvirt adapters and API/receiver wiring are5a2. `lifecycle_stop`
  is a real fixed ACTIVE -> stopping admission and guarded stopped completion
  requiring its exact power_off receipt; it has no public/native route yet.
  No test-only kind, callbacks or arbitrary ORM-values executor was added.
- Owner handoff, single claim, sealed input/dependency/topology binding,
  once-returned dispatch grant, immutable confirmed result, UNKNOWN retention,
  atomic local result, bounded administrator action receipt and named terminal
  completion are separate contracts. Lost dispatch/claim replies never grant
  native authority. Lost local/final replies are settled by their exact result.
- Controller-approved naming exception: OVO `handoff_owner()` avoids collision
  with the OVO `handoff` field. DB and compute facade remain `handoff()`;
  persisted and serialized data are unchanged. Real conductor tests reproduced
  the original property/method collision before this correction.
- Generic task/vm/host/node/project/hardware changes and destruction share the
  barrier. Active LUN/managed ownership rejects conflicting changes, including
  direct `instance_system_metadata_update` replacement/deletion of `image_*`
  or `hw_*` data. ImageMeta includes non-hw properties such as os_secure_boot;
  these are not classified as observational. Unchanged values and unrelated
  observations remain permitted.
- Actual unmanaged lifecycle/host/hardware changes consume each affected token
  revision and retain `needs_reconciliation/instance_state_changed`. They
  preserve seals, grants, phase results and owner identity. Normal claim,
  handoff, seal, dispatch, local write and finish cannot regain authority after
  the instance returns to its original state (ABA). Exact admin no-inflight
  disposal remains possible. Another ordinary admission does not invalidate it.
- Revocation requires admin before replay, canonical action/scope/revision/owner
  identity and a maximum32 non-pruned receipts. DISPATCHED/UNKNOWN refuses it;
  no-effect tokens cancel; confirmed effects/resources stay revoked/open.
  Receipt persistence preserves the exact returned timestamp/result.
- Compute facade uses detached snapshots and ID-only OVO actions through normal
  conductor indirection. No compute SQL fallback. Service70/RPC6.6 and the
  existing Instance OVO fingerprint remain unchanged;71/6.7 belong to5a2.

Self-review checked schema/model agreement, row/lock order, authoritative reload,
request/resource/result immutability, role/host/revision/generation binding,
no-inflight checks, terminal replay, atomic local write/receipt rollback,
observation exceptions, ABA invalidation and safe failure retention. New tests
also found and fixed duplicate BDM-name reservation and numeric grant-generation
substitution. Existing LUN drift tests now use explicitly labelled external-
corruption SQL fixtures; generic supported writes are independently tested to
reject those changes. Legacy list comparisons omit the internal counter, while
new tests assert its real changes and unchanged observable timestamps.

## Verified results and limits

Pre-I1 affected run: **679 run, 667 passed, 12 skipped, exit0**,109.792s.
`task-5a1-final-regressions.log` contains the complete output. The focused
foundation checkpoint was **75/75, exit0** in3.670s
(`task-5a1-green-final-foundation.log`). No failing final test remains.
After the final run, only test formatting changed; AST identity was checked.
The controller explicitly requested no repeat suite for style/docs alone.

The12 skips are11 unavailable optional database checks (six MySQL: could not
connect; five PostgreSQL: no DBAPI installed) and existing
`InstanceSystemMetadataTestCase.test_instance_system_metadata_update_nonexistent`
(`bug1189462`). MySQL/PostgreSQL concurrency or migration behavior is NOT claimed.
Actual separate-connection SQLite WAL tests force both sessions to read the same
counter using barriers/events, then commit the selected winner and exercise the
loser's real stale-snapshot error. They prove both ordinary/LUN orders, no losing
row/task/topology leak, and fresh-session admission of another unmanaged token.
No sleep, same-connection nesting or mock-returned conflict supplies ordering.

Conductor tests use actual ConductorAPI/ConductorManager/OVO serialization with
SQL disabled on compute and a reconstructed server context. They cover compound
returns, ID-only authority despite forged object fields, protected nested JSON,
claim/dispatch/local/final reply loss and one native peer callback outside DB
transactions. The peers are test doubles: no real native/hardware acceptance.

`task-5a1-static.log`: AST parsed all20 changed Python files, no new-file lines
longer than79, and `git diff --check` exit0. `flake8`/`ruff` executables were absent from the venv PATH; the controller
identified an existing cached flake8 outside that venv. The cached-tool follow-up
below supersedes the initial tooling limitation; no package was installed.
No full Nova hacking/pep8 result is claimed.
The initial line-length check is retained as `task-5a1-static-initial.log`.
The macOS capability shim fails real Linux syscalls closed; VSBD is import-only;
existing deprecation warnings remain. Full repository/native/cloud suites were
not run, following the scoped affected-regression instruction.

Required downstream limits: no ordinary API/native routing, offloaded flows,
event producers, nova-manage interface, cleanup executor, share/PCI/cache/
boot-order writer or managed descriptor finalizer is claimed here. Managed
changed-descriptor success explicitly rejects until5a2 supplies its exact
finalizer. Late completion after ABA invalidation remains retained for explicit
settlement; invalidation is not native cancellation/fencing. Unknown remote
work and retained resources are never automatically replayed or cleaned up.
A retained unresolved record after instance destruction remains historical;
this foundation does not recreate an instance or infer native settlement.

## Independent review I1 — shadow schema/archive correction

Review in `task-5a1-review.md` correctly found that the initial expansion changed
`instances` without `shadow_instances`. The ordinary archiver copies all live
model columns into the reflected shadow table, so the initial migration caused
`KeyError: device_admission_generation`. Earlier model/live-column checks did
not cover this maintenance path. This is a corrected foundation defect, not
work deferred to5a2. Fix base: `cff3db63025e95038c4ac1e1b4323099effa7d95`.

The same expand migration now adds BIGINT NOT NULL/default0 to both live and
shadow instances. No archiver implementation, token-history retention rule,
model authority or ordinary API behavior was changed. Tests now seed both
pre-upgrade live and already archived rows and verify their default0 after
migration, type/nullability and omitted-column inserts. The real archiver
regression uses normal create/lifecycle/delete writes, preserves counter3 for
that deleted instance and counter0 for a legacy/default row, leaves the live
row untouched and verifies the next archive pass is a no-op.

TDD evidence: `task-5a1-i1-red.log`, exit1,2run: one missing-shadow-column
assertion and the actual archive KeyError, both before the migration fix. That
failed archive also emitted a teardown greenlet-finalization diagnostic; the
GREEN run did not. `task-5a1-i1-green.log`, exit0, **8 passed,0 skipped**,1.898s:
SQLite model sync/walk, new archive regression and existing two-table/before
archive selections. Exact commands:

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.db.main.test_migrations.TestMigrationsWalkSQLite.test_walk_versions nova.tests.unit.db.main.test_api.ArchiveTestCase.test_archive_instances_preserves_device_admission_counter > .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a1-i1-red.log 2>&1
.venv/bin/python validation/run-unit.py nova.tests.unit.db.main.test_migrations.TestModelsSyncSQLite nova.tests.unit.db.main.test_migrations.TestMigrationsWalkSQLite nova.tests.unit.db.main.test_api.ArchiveTestCase.test_archive_instances_preserves_device_admission_counter nova.tests.unit.db.main.test_api.ArchiveTestCase.test_archive_deleted_rows_2_tables nova.tests.unit.db.main.test_api.ArchiveTestCase.test_archive_deleted_rows_before > .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a1-i1-green.log 2>&1
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/db/main/migrations/versions/c7e5f3b0128d_add_device_mutation_receipts.py nova/tests/unit/db/main/test_migrations.py nova/tests/unit/db/main/test_api.py > .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a1-i1-style.log 2>&1
```

Cached style exited1 solely for unchanged `test_api.py` E501 lines6073 and6345
(previous cff3db6 lines6073 and6304). `task-5a1-i1-static.log` records the exact
baseline comparison, zero introduced findings, AST parsing of all3 changed
files and `git diff --check` exit0. M1 deprecation warnings remain disclosed;
no dependency or unrelated warning cleanup. No full/device/conductor suite
rerun was warranted by a shadow-only schema fix with unchanged live schema and
runtime logic. MySQL/PostgreSQL and native/hardware limits remain unchanged.
Scoped correction commit: `7a221ea899e2dd735d7b1734e198238c8319ece9`, created by
`git commit -m "Mirror device admission counter into instance archive schema"`
(exit0;3 files,67 insertions/19 deletions). Post-commit working tree is clean.
Ready for independent re-review.

## Cached-flake8 follow-up before independent review

Controller run `task-5a1-style-controller.log` exited1 with eight introduced
style/unused-import findings and three unchanged baseline findings. Fixed only
introduced E501/W503/E306/E303 formatting and removed the unused
`from nova.objects import base` in the new conductor test. Six files changed;
no unrelated baseline cleanup or production behavior change.

`task-5a1-style-ast.log` proves AST equivalence for formatting, allowing exactly
that one unused import removal. `task-5a1-style-focused.log`:37/37 conductor/
object tests passed, exit0,2.064s. No full suite was repeated. Exact command:

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_conductor nova.tests.unit.objects.test_device_mutation > .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a1-style-focused.log 2>&1
```

Exact cached style command (same20 changed Python files), exit1 solely for the
three unchanged baseline lines listed below; output is retained in
`task-5a1-style-followup.log`:

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/compute/device_mutation_contract.py nova/compute/device_mutation_repository.py nova/db/main/api.py nova/db/main/device_mutation.py nova/db/main/lun_hotplug.py nova/db/main/migrations/versions/c7e5f3b0128d_add_device_mutation_receipts.py nova/db/main/models.py nova/exception.py nova/objects/__init__.py nova/objects/device_mutation.py nova/tests/unit/compute/test_device_mutation_conductor.py nova/tests/unit/compute/test_device_mutation_contract.py nova/tests/unit/compute/test_lun_hotplug.py nova/tests/unit/db/main/test_api.py nova/tests/unit/db/main/test_device_mutation.py nova/tests/unit/db/main/test_device_mutation_concurrency.py nova/tests/unit/db/main/test_lun_hotplug.py nova/tests/unit/db/main/test_migrations.py nova/tests/unit/objects/test_device_mutation.py nova/tests/unit/objects/test_objects.py > .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a1-style-followup.log 2>&1
```

- `nova/exception.py:2719`, E303: unchanged blank lines before
  RuntimeSshKeyUpdateConflict; identical location/context at base8a95a09.
- `nova/tests/unit/db/main/test_api.py:6073`, E501: unchanged archive table
  exclusion list, baseline line6071.
- `nova/tests/unit/db/main/test_api.py:6304`, E501: unchanged skip_tables list,
  baseline line6302.

`task-5a1-style-baseline.log` records comparison with `git show
8a95a09:<file>`: zero introduced findings, three verified unchanged findings;
checker exit0 and `git diff --check` exit0. Follow-up commit:
`cff3db63025e95038c4ac1e1b4323099effa7d95` (`Fix introduced device mutation style findings`),
created with `git commit -m "Fix introduced device mutation style findings"`,
exit0;6 files,11 insertions/8 deletions. Post-commit working tree is clean.

## Exact test commands and retained development evidence

All commands ran from this checkout with the existing environment. For the
following ledger, the exact invocation is `.venv/bin/python
validation/run-unit.py` followed by the listed arguments, with stdout/stderr
redirected to `.superpowers/sdd/2026-11-10-nova-lun-hotplug/<log>` using
`> <log-path> 2>&1`. No pip/install or alternate runner was used.

The primary reproducible final command was:

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.db.main.test_device_mutation nova.tests.unit.db.main.test_device_mutation_concurrency nova.tests.unit.compute.test_device_mutation_contract nova.tests.unit.compute.test_device_mutation_conductor nova.tests.unit.objects.test_device_mutation nova.tests.unit.db.main.test_migrations nova.tests.unit.objects.test_objects nova.tests.unit.objects.test_service nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.objects.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_conductor nova.tests.unit.db.main.test_api.InstanceTestCase nova.tests.unit.db.main.test_api.InstanceDestroyConstraints nova.tests.unit.db.main.test_api.InstanceSystemMetadataTestCase nova.tests.unit.compute.test_lun_hotplug nova.tests.unit.api.openstack.compute.test_lun_hotplug > .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a1-final-regressions.log 2>&1
```

The following aliases are only report shorthand for exact test argument strings:

- D = `nova.tests.unit.db.main.test_device_mutation`
- C = `nova.tests.unit.compute.test_device_mutation_conductor`
- R = `nova.tests.unit.db.main.test_device_mutation_concurrency`
- P = `nova.tests.unit.compute.test_device_mutation_contract`
- O = `nova.tests.unit.objects.test_device_mutation`
- I = `nova.tests.unit.db.main.test_api.InstanceTestCase`
- L = `nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.objects.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_conductor`
- V = `nova.tests.unit.objects.test_objects`
- S = `nova.tests.unit.objects.test_service`
- J = `nova.tests.unit.db.main.test_api.InstanceDestroyConstraints nova.tests.unit.db.main.test_api.InstanceSystemMetadataTestCase`
- M = `nova.tests.unit.db.main.test_migrations.TestModelsSyncSQLite nova.tests.unit.db.main.test_migrations.TestMigrationsWalkSQLite`
- A = `nova.tests.unit.compute.test_lun_hotplug nova.tests.unit.api.openstack.compute.test_lun_hotplug`

| Log (prefix task-5a1-) | Exact arguments using aliases above | Exit/result |
| --- | --- | --- |
| red1.log | D |1;12run,11 failures/1 missing-exception error; missing barrier |
| green1.log | D |0;12pass |
| red2.log | D C |1;36run,16 failures; missing OVO |
| green2.log | D C |1;36run,10 errors; OVO handoff field collision |
| green2b.log | D C |0;36pass |
| red3.log | D R |1;24run,2 failures/3 fixture errors; metadata/type gaps, WAL setup |
| red3b.log | R D.DeviceMutationTest.test_direct_hardware_metadata_writer_cannot_bypass_guard D.DeviceMutationTest.test_owner_and_revision_types_are_exact |1;5run,2 failures/3 deprecated fixture-access errors |
| green3.log | D R C |1;45run,3 real SQLite locked errors; translated to conflict |
| green3b.log | R |1;3run,1 assertion inspecting implicit exception context; corrected fixture inspection |
| regression1.log | R O M V S L I J |1;365run,5 failures/4 errors/1skip; fingerprint, timestamp/counter comparison and old drift fixtures |
| red4.log | D.DeviceMutationTest.test_second_reservation_cannot_reuse_existing_device_name D.DeviceMutationTest.test_grant_type_substitution_is_rejected |1;2failures; actual reservation/type bugs |
| regression2.log | D R C O L I J V |1;340run,4 failures/1skip; cancellation timestamp and3 counter comparisons |
| regression3.log | D.DeviceMutationTest.test_old_sealed_local_writer_cannot_run_after_revoke I.test_instance_get_all_by_filters_deleted I.test_instance_get_all_by_filters_deleted_and_soft_deleted I.test_instance_get_all_by_filters_deleted_no_soft_deleted A |1;233run,8 failures/25 errors; additional old compute drift fixtures |
| red5.log | P D.DeviceMutationTest.test_project_rebinding_is_not_an_observational_update |1;4run,1 failure/1 error; project guard and malformed phase |
| red6-aba.log | D.DeviceMutationTest.test_lifecycle_aba_cannot_restore_old_unmanaged_authority D.DeviceMutationTest.test_host_aba_preserves_unresolved_grant_without_new_authority D.DeviceMutationTest.test_hardware_aba_invalidates_but_observations_do_not |1;3failures; real ABA gap |
| green-final-foundation.log | D R P C O |0;75pass |
| final-regressions.log | full command above |0;679run,667pass/12skip |

All failed intermediate runs are retained rather than presented as passing
validation. Source corrections followed observed failures; after final green,
remaining test formatting was checked for exact AST equivalence. The report
and logs remain in the ignored local `.superpowers/sdd` evidence directory.

---

# Historical preparation record

Status: PREPARATION ONLY; source ownership has NOT been released. Inspected
HEAD `64a5151644bb31ba661baf81e8c8678c8d821d34`, branch `feature/lun-hotplug`.
Task4b currently has staged files under `tools/lun-hotplug-client/`; these were
not changed. This report is the only preparation write. No source/test edits,
suites, dependency installs, child agents, commits or remote/native actions.
No passing-test or runtime claim is made here.

Read Task5a1, Task5a, Task5a2, Task6 preparation and the current Task4a report;
inspected only their immediate DB/OVO/conductor integration boundary. This is
the foundation for5a2, not admission integration completion or an activation
gate. Administrator commands, trusted-event producers/admission and managed
descriptor completion remain5a2, along with actual ordinary API/native routes.
Boot-order/share/PCI/cache/descriptor writers will be added with those consumers.

## Current source evidence

- `nova/db/main/lun_hotplug.py:admit` looks up exact scoped replay before live
  admission, then locks instance/topology and conditionally writes task_state.
  It has no shared ordinary-admission generation or sparse-token check.
  `_instance`/`_locked` refresh ORM state but rely on `FOR UPDATE`; SQLite does
  not implement that row lock. Its existing finish already owns exact task and
  topology release and must not be replaced by an ordinary finish shortcut.
- `nova/db/main/api.py:_instance_update` uses `update_on_match` and existing
  bounded retry handling. It currently has no active-LUN/managed-token
  backstop for arbitrary task/vm/host/hardware updates. `instance_destroy`
  likewise performs soft/hard destruction without this admission barrier.
- `InstanceLunTopology` and `VolumeHotplugOperation` intentionally have no
  instance FK. The current expand head is `b6d4e2a9017c`. The new table must
  likewise retain terminal receipts after instance deletion/archival.
- `nova/objects/lun_hotplug.py` preserves nested JSON using `_JSONValue` and
  returns OVOs from remotable class methods. The compute repository sends
  ID-only action objects and returns detached dictionaries. Reuse these
  patterns, not object-local request/phase state as authority.
- `nova/tests/unit/compute/test_lun_hotplug_conductor.py:ConductorWire` replaces
  transport only: actual ConductorAPI, ConductorManager, OVO serializer and
  repository execute, with compute `DISABLE_DB_ACCESS=True`. Its boundary hooks
  can lose committed responses or redeliver exact wire payloads.
- `ConcurrentLunHotplugTest` uses file-backed SQLite and separate worker
  contexts. New tests must additionally force both transactions to read the
  same generation and exercise stale snapshots, rather than treating start
  simultaneity alone as ordering proof.
- Service70/RPC6.6 are current.71/6.7 remain reserved for the real5a2 receiver;
  this foundation must leave advertised compute capability unchanged.
- Existing LUN tests deliberately modify host/task_state through generic
  instance updates to test later rejection. Once the new backstop is present,
  normal writes should reject there. Any continued stale/corrupted-state test
  must label direct SQL as test-only external corruption, not a valid bypass.

## Bounded source plan after explicit release

1. Recheck reviewed4b HEAD, clean source ownership, migration head and version
   slots. Read applicable TDD/verification skills. Use the existing `.venv` and
   `validation/run-unit.py`; do not alter dependencies or native services.
2. Add one expand migration and matching model: internal BIGINT generation
   default0, complete `InstanceDeviceMutation` row from the brief, terminal
   `closed_at`, compound indexes and no cascade/FK. Keep generation outside
   Instance OVO/public data. Generic updates reject an explicit generation
   assignment. Migration checks cover an existing row receiving default0 and
   insertion/deserialization omitting the column.
3. Add pure `nova/compute/device_mutation_contract.py`: canonical JSON/digests,
   bounded reason/action data, fixed kind/flow1 role/phase/dependency/handoff
   definitions, exact resource/result validators. Caller-supplied flow or
   arbitrary handlers are never executable. Implement only concrete minimal
   volume reservation/binding and instance/receipt cases needed by foundation
   tests; consumer-specific writers are not placeholders pretending success.
4. Add `nova/db/main/device_mutation.py`: caller-owned instance compare-and-
   increment barrier, fresh authoritative reads, scoped replay, admission,
   ownership, sealed phases, one-time grants, immutable results, local atomic
   writes, no-inflight revocation and named terminal completion. Every overlap
   follows instance write -> topology -> mutation UUID order -> LUN operation.
   Any CAS loss or SQLite busy aborts the whole transaction; retry, if used,
   starts a fresh side-effect-free transaction within existing bounded rules.
5. Insert that shared barrier in fresh LUN admission before topology/token
   decisions, preserving exact replay first and every Task4a policy/feature/
   capacity check. Open, uncertain, revoked-held and waiting tokens block fresh
   LUN admission. Managed ordinary/lifecycle begin is exclusive. Unmanaged
   ordinary tokens may coexist without comparing their admission generation
   against the instance's later counter during effect authorization.
6. Add `_instance_update`/`instance_destroy` backstop using the same barrier
   for ownership-affecting changes. Protected task/vm/host/node/hardware writes
   reject active LUN/managed ownership without exact consumed authority.
   Observational power_state/progress/cache/time updates remain supported.
   A sparse unmanaged token alone does not globally block ordinary lifecycle;
   changed host/task state instead invalidates its future effect authority.
   Purpose-specific authorized local instance transitions live in the new
   repository; do not add a reusable admin/bypass boolean to generic updates.
7. Add `nova/objects/device_mutation.py`, registration and fingerprint, plus
   `nova/compute/device_mutation_repository.py`. Implement the exact brief's
   keyword-oriented method contract with ID-only action transport and detached
   snapshots/typed compound responses. Reload every row; validate token scope,
   current owner/revision, host/state, phase/grant and immutable request/results.
   No direct compute SQL, generic callbacks, new compute RPC or service bump.

The implementation must distinguish these receipts explicitly: claim identity
(no repeat send authority); dispatch grant (returned only to its winner);
phase result (immutable output plus seal/grant/revision/owner binding); local
result (same transaction as its mutation); administrator action result (bounded
keyed replay); terminal completion (named immutable result). A revision alone
proves none of these. API timeout cannot revoke compute ownership. Confirmed
resources keep revoked tokens open until explicit cleanup; UNKNOWN never resets.

## TDD and acceptance plan

Each group begins with focused failing tests and a retained RED log, followed
by the smallest implementation and GREEN log. New test files are planned at
`nova/tests/unit/db/main/test_device_mutation.py`,
`nova/tests/unit/objects/test_device_mutation.py`,
`nova/tests/unit/compute/test_device_mutation_contract.py` and
`nova/tests/unit/compute/test_device_mutation_conductor.py`. Existing LUN DB,
migration, object fingerprint and scoped instance regression tests are extended
only where the new shared barrier changes their contract.

1. Schema/default/retention and canonical scoped replay. Same token with
   changed project/instance/kind/request fails. Exact replay never increments
   admission generation, including after terminal completion.
2. Real DB admission in both scheduled orders: ordinary then first LUN; first
   LUN then ordinary; two unmanaged tokens; managed exclusivity; absent
   topology. Assert exact winning rows/counter and zero losing token/task/
   topology leaks. Complete each unmanaged token independently.
3. Deterministic independent-session overlap: events/barriers at pre-CAS reads
   ensure both read g. One commits, the other conflicts or retries from fresh
   state. Separate connections with file SQLite/WAL exercise real BUSY or
   BUSY_SNAPSHOT. Never translate busy to success. Fault after generation/token
   insertion must roll back every write. No sleeps or mock-returned conflicts.
4. Dispatch/revoke order in both directions; native-return-before-confirm
   still excludes revoke; confirmed prefix with no-send suffix may revoke;
   confirmed retained resources produce revoked/open, not cancelled. Exercise
   API owner, queued handoff, matching receiver claim, duplicate late claim,
   stable administrator action replay and changed-action/revision rejection.
5. Authority substitution matrix: host/role/id/generation/revision, phase,
   seal/hash/resource, missing predecessor result and changed output. Required
   result absent blocks continuation. UNKNOWN retains seals/grants/results.
6. Minimal real BDM local mutation plus named receipt roll back together;
   duplicate delivery and queued old writer cannot reapply after revocation.
   Lost reply is settled by exact result read, not by a second write or revision
   inference. Finish retains one exact completion and rejects altered replay.
7. Actual conductor serialization/DB isolation: deeply nested protected JSON,
   tuple/list/OVO responses, fabricated local object content, missing object
   contract, dispatch reply loss (zero caller sends), local/final response loss,
   late compute completion after API timeout. Assert native peer callbacks
   execute with no DB transaction and no compute SQL authority.
8. Generic arbitrary task reset, vm/host/node/hardware update and destroy reject
   active LUN/managed ownership even without expected_task_state. Observational
   saves succeed. Unmanaged baseline lifecycle still works and stale token
   sends fail. Instance OVO fingerprint/backports remain unchanged.

Planned commands below are NOT executed preparation evidence. Exact class names
and log paths will be filled at implementation; use shell redirection directly
so the runner's exit status remains visible. Logs live beside this report.

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.db.main.test_device_mutation
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_contract nova.tests.unit.objects.test_device_mutation nova.tests.unit.compute.test_device_mutation_conductor
.venv/bin/python validation/run-unit.py nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.objects.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_conductor
.venv/bin/python validation/run-unit.py nova.tests.unit.db.main.test_migrations.TestModelsSyncSQLite nova.tests.unit.db.main.test_migrations.TestMigrationsWalkSQLite nova.tests.unit.objects.test_objects nova.tests.unit.objects.test_service
git diff --check
```

Select the additional existing instance DB/OVO and LUN compute/API regressions
from actual changed behavior. Run database-specific existing infrastructure only
if already available; an opportunistic skip is not PostgreSQL/MySQL evidence.
The macOS runner's capability shim and optional unavailable VSBD import stub
are unit-only limitations. No Linux/native, cloud, SAN or hardware acceptance.
Retain exact commands, exits, selected counts, skips and logs in this report,
then provide a scoped commit for independent review after ownership release.

## Concrete decisions/questions for controller before implementation

These do not change the accepted5a2 boundary or request premature source release.

1. The brief fixes signatures but not the exact request/phase payloads for the
   minimal5a1 local case. Proposed smallest real contract: ordinary volume attach
   with `reserve_bdm` local receipt, API attachment-create native receipt and
   `bind_attachment` local receipt. Handoff names match5a2. Other consumer kinds
   gain exact phase/writer validators alongside5a2, not permissive wildcard
   handlers. A fixed lifecycle kind/task transition can test managed instance
   authority without wiring its public lifecycle route. Confirm this bounded
   initial set or provide the preferred exact local example.
2. Managed descriptor finalization is explicitly5a2. In5a1, managed success
   requiring a changed descriptor must reject until that concrete completion
   writer exists; test no-effect cancellation and receipt-only/unmanaged
   completion positives now. No generic `invariant_verified=True` substitutes
   for missing descriptor semantics. Confirm this interpretation.
3. The exact owner-revocation API allows an `action_key` but has no separate
   action payload parameter. Proposed canonical receipt identity binds fixed
   action `revoke_no_inflight`, token/project/instance, expected revision and
   expected owner; admin context is required before replay lookup. A bounded
   fixed map (e.g.32 entries) rejects overflow instead of pruning old receipts.
   Final capacity is an internal implementation constant, not a public option.
4. Reusing current `LunHotplugConflict/Unsupported/NotFound` avoids an unrelated
   exception-file expansion but gives ordinary internals a LUN-specific error
   name. Prefer narrowly named device-mutation exceptions in `nova/exception.py`
   if that small addition to the bounded file list is acceptable; public
   mappings remain5a2. No new tenant error payload is proposed.

Current risks: portable stale-snapshot behavior and authoritative reloads;
avoiding accidental global unmanaged serialization; exact local receipt/result
validation; rejecting protected generic instance writes without breaking ordinary
observational saves; keeping the foundation unadvertised before all5a2 consumers.
These are implementation/test obligations, not established blockers. Awaiting
explicit source ownership release after reviewed Task4b.
