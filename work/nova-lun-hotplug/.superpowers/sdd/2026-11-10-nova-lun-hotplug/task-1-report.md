# Task 1 report

Commit: `f0165ef` — Persist cell LUN topology and hotplug operation journal.

Implemented two cell tables (migration `b6d4e2a9017c` after `485227e1f6a1`), transactional repository, registered 1.0 versioned objects, named conflict/not-found/unsupported exceptions, and real SQLite-backed DB/object tests. There are no external effects in the repository and no FK/cascade from VM deletion to either new table.

## Verification

All commands executed from `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`.

- RED: `.venv/bin/python validation/run-unit.py nova.tests.unit.db.main.test_lun_hotplug`: 16 errors because the new repository did not exist (console output).
- RED: same runner with DB and object modules: 22 tests, 5 errors for unimplemented canonical PCI/supplemental topology/object behavior; `/tmp/lun-task1-red2.log`.
- Behavioral RED: `... nova.tests.unit.db.main.test_lun_hotplug.LunHotplugTest.test_partial_confirmed_effect_cannot_finish_failed_without_proof`: one real `assertRaises` failure; `/tmp/lun-task1-red3.log`.
- Behavioral RED: old invariant proof and duplicate stable controller ID regressions, plus concurrent tests: 4 tests, 2 real assertion failures; `/tmp/lun-task1-red4.log`.
- GREEN command below: **40 passed**, `/tmp/lun-task1-final.log` (2.163 seconds). Includes real file SQLite concurrent identical admission/revision races, fresh-session committed reread, immutable intent/resources, ownership/task/host guards, irreversible phase transitions, terminal proof, deletion-retained history, unique topology addresses, local/remoted objects, nested serialization/downconversion rejection, SQLite model comparison, full migration walk, object version hashes and no-new-soft-delete check.

```sh
.venv/bin/python validation/run-unit.py \
  nova.tests.unit.db.main.test_lun_hotplug \
  nova.tests.unit.objects.test_lun_hotplug \
  nova.tests.unit.db.main.test_migrations.TestModelsSyncSQLite \
  nova.tests.unit.db.main.test_migrations.TestMigrationsWalkSQLite \
  nova.tests.unit.objects.test_objects.TestObjectVersions \
  nova.tests.unit.db.test_models
```

`flake8` passed for all five new Python modules (`/tmp/lun-task1-style-final.log`, empty). Checking the existing modified modules exposed the pre-existing `nova/exception.py:2719 E303` blank-line issue; it was left untouched. Two new model line-length issues found in that check were corrected. `git diff --cached --check` passed before commit. Other intermediate failures (timestamp JSON handling, test fixture datetime normalization, missing migration hook/hash entries) were corrected before the final green run.

The parent-supplied macOS unit runner shims imports of Linux capability symbols and missing VSBD `storage_client`; actual capability calls fail closed, and no storage functions are supplied. DB, Nova fixtures, migrations, SQLAlchemy and SQLite are real. These are scoped local unit/schema results, not Linux, SAN, MySQL/PostgreSQL, service restart or hardware/runtime acceptance. No complete Nova-suite claim is made.

## Consumer contract snapshot

Repository: `nova.db.main.lun_hotplug`.

- `admit(context, instance_uuid, project_id, volume_id, kind, request, idempotency_key, host, task_state)` returns `(operation_dict, replay_bool)`. Kinds: `attach`/`detach`. Original intent is canonical JSON with SHA256; same project/instance/key and request/kind/volume replays the original record before current-instance admission checks, even after terminal completion or deletion. Changed intent conflicts. New operation `id` is generated internally. Nonempty reserved task state is required; expected instance task state is `None`.
- `get_operation(context, operation_id)` and `get_topology(context, instance_uuid)` return detached dictionaries with nested JSON decoded. `created_at`/`updated_at` are datetime values.
- `claim(context, operation_id, expected_revision, host, executor_id)` claims once, sets `generation=1` and status `running`. No expiry, transfer or automatic takeover exists.
- Owner is exactly `{'host': <host>, 'executor_id': <executor>, 'generation': 1}`. All claimed-operation mutations require that owner. Every mutation requires ACTIVE VM, original host/task state and matching topology active-operation guard. Separate explicit fenced-recovery methods are needed later for host/generation transfer or non-ACTIVE reconciliation; do not weaken these methods for that purpose.
- `update(context, operation_id, expected_revision, changes, topology=None, owner=None)` permits only status/current-phase, additive `NOT_SENT` phase enrollment, safe reason code, observations and once-populated `bdm_uuid`/`attachment_id`/`recovery_of`. Immutable intent and owner cannot change. Existing phase states cannot be changed here. Topology writes require its current `revision`, `instance_uuid` and `active_operation_id`; operation and topology CAS commit together.
- `dispatch(context, operation_id, expected_revision, phase, owner)` atomically permits `NOT_SENT -> DISPATCHED` only, with no other unresolved phase. `confirm(..., phase, owner, observations=None)` allows `DISPATCHED/UNKNOWN -> CONFIRMED`; `unknown(...)` allows `DISPATCHED -> UNKNOWN`. Dispatch and uncertainty invalidate any prior `invariant_verified` assertion. No transition resets to `NOT_SENT`.
- `finish(context, operation_id, expected_revision, status, owner=None, reason_code=None)` accepts only terminal `succeeded`/`failed`, with no `DISPATCHED`/`UNKNOWN`. Success and failure after any confirmed external effect additionally require persisted `observations.invariant_verified is True`. This is trusted **internal coordinator output after full domain/BDM/Cinder reconciliation or compensation, never tenant request data**. Pre-effect failure can finish without claim/proof. Finish releases only its own task state/topology guard.
- Stored statuses: `pending`, `running`, `needs_reconciliation`, `succeeded`, `failed`. Phase states: `NOT_SENT`, `DISPATCHED`, `CONFIRMED`, `UNKNOWN`. `LunHotplugConflict` has code 409; `LunHotplugNotFound` is a distinct 404; unsupported input uses `LunHotplugUnsupported`.

Topology schema version 1:

```python
{
    'instance_uuid': '<uuid>', 'schema_version': 1, 'revision': 1,
    'active_operation_id': '<operation uuid or None>',
    'controllers': [{
        'id': '<stable uuid>', 'alias': 'scsi0', 'index': 0,
        'model': 'virtio-scsi', 'managed': True,  # False means adopted
        'pci_address': {'domain': 0, 'bus': 0, 'slot': 5, 'function': 0},
        # pci_address may be None before assignment.
    }],
    'allocations': {'<volume uuid>': {
        'bdm_uuid': '<uuid>', 'volume_id': '<same volume uuid>',
        'alias': 'lun0', 'controller': 0, 'bus': 0, 'target': 0, 'unit': 1,
    }},
    'machine': None,  # persisted JSON; planner defines concrete content
    'preserved_devices': [],  # persisted JSON descriptor list
    'created_at': '<datetime>', 'updated_at': '<datetime or None>',
}
```

Stable controller IDs/indices/aliases/non-null PCI tuples and allocation SCSI tuples/aliases must be unique. PCI components are integers with domain/bus/slot/function bounds 65535/255/31/7. Supplemental fields within controller/allocation descriptors are retained. Initial topology has empty controller/allocation/device collections and `machine=None`.

Objects: `InstanceLunTopology.get_by_instance_uuid`; `VolumeHotplugOperation.admit` returns `(object, replay)` and `get_by_id` reads it. Instance methods `claim`, `update`, `dispatch`, `confirm`, `unknown`, `finish` have repository arguments minus context/id and refresh the object in place. Both support `dict(obj)` and nested primitive round trips. Downconversion below 1.0 raises instead of losing journal data.

Remaining scope: explicit recovery ownership methods and lifecycle/startup integration are later tasks. Phase business ordering and the truth of external invariant observations belong to the coordinator; this repository enforces durable transitions and exclusion, not external reconciliation.

## Fix round 1 — stale ORM guard refresh

Root took over after interrupting the implementation worker when it had not progressed past its RED run. Added populate_existing() to the locked Instance and topology readers. Four regression tests use retained ORM entities in an outer writer scope, with unsynchronized bulk writes for changed host, task state and topology owner; valid nested admission/claim also refreshes successfully.

Fresh RED: the four new test methods via validation/run-unit.py, 3 assertion failures +1 expected stale-state conflict error, `fix1-red.log` in this plan workspace. GREEN: the same six-module scoped suite listed above, **44 tests passed**, `fix1-green.log`. Style-only formatting corrected afterward; final flake8/diff check recorded in command output. No repository interfaces changed.
