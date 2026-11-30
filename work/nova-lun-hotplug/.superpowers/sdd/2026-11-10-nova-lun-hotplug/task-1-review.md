# Task 1 review — ecadcf1..f0165ef

## Verdicts

- **Specification compliance: changes required.** The implementation covers the requested tables, migration, repository, exceptions and versioned objects. One exact owner/host/task/topology guard requirement is not reliable when the repository joins a session containing previously loaded ORM entities.
- **Code quality: changes required.** One Important finding; no Critical or Minor findings. The fix is small and local to the locking readers.

## Important — locking reads can validate cached instance/topology guards

**Locations:** `nova/db/main/lun_hotplug.py:98-115` (`_instance`, `_topology`), consumed at `nova/db/main/lun_hotplug.py:119-134` (`_locked`).

Both guard readers call `with_for_update()` without `populate_existing()`. SQLAlchemy row locking does not refresh attributes on an entity already present in the session identity map. The operation reader correctly uses both methods at lines 90-91, but the instance and topology readers do not.

**Exact failure:** a caller can enter an outer cell writer transaction and retain an Instance ORM entity whose host/task_state still match the operation. If the database row is subsequently changed through a bulk SQL update with `synchronize_session=False`, the `_instance()` SELECT returns the existing ORM entity with its old attributes. On databases with locking current reads, the same issue applies when that entity was read before another transaction committed a guard change and before the repository acquired its row lock. `_locked()` consequently accepts the cached host/task_state/vm_state. `dispatch()` then updates only the operation revision and commits `DISPATCHED`, despite the current instance guard not matching. An already cached topology entity can likewise conceal a changed `active_operation_id`; dispatch does not perform a topology CAS that would detect it. This violates the required exact guard before dispatch and can grant an effect to an executor whose VM guard has changed.

This is relevant to the repository's real context/session interface: `pick_context_manager_writer` in unchanged `nova/db/main/api.py:195-209` joins the context's writer scope, rather than guaranteeing a fresh session on every call. That decorator was the only existing DB implementation examined to establish this specific risk.

**Evidence:** a focused, ephemeral SQLAlchemy in-memory probe with the checkout's `.venv/bin/python` retained an entity, changed its host through a bulk update, then compared the two reader forms. Output:

```text
{'locked_read_host': 'compute1', 'refreshed_locked_read_host': 'compute2'}
```

This confirms the identity-map behavior; it is not a claim of a new full Nova or production-database test. No previously reported tests were rerun.

**Fix:** add `populate_existing()` to the locking queries in both `_instance()` and `_topology()` (or equivalently force a reliable refresh under the lock). Add focused repository regressions using an outer writer scope with retained stale ORM entities: change host/task_state and separately topology `active_operation_id` via unsynchronized SQL, then assert dispatch raises `LunHotplugConflict` and the phase remains `NOT_SENT`. Also cover an otherwise valid nested admission/claim sequence with a retained Instance so stale task_state cannot cause a false rejection.

## Confirmed by source review

- The repository performs no external effects; normalized request JSON and SHA256 are stored before dispatch and excluded from updates.
- The scoped project/instance/key uniqueness and replay path preserve terminal history; neither new table has an instance FK/cascade.
- Operation CAS, once-only claim, exact executor/generation comparison, additive phase enrollment, irreversible phase transitions and blocking of a second unresolved phase are present.
- Finish rejects unresolved phases, requires coordinator invariant proof for success or failure after confirmed effects, and conditionally releases its own instance task state and topology guard.
- Topology validation rejects duplicate controller IDs, indices, aliases, canonical PCI tuples and SCSI allocation tuples. Resource identifiers cannot be replaced once populated.
- The new objects preserve nested JSON, expose remotable repository methods and reject downconversion below 1.0; existing object definitions are unchanged.
- The migration follows the requested parent revision and matches the new model columns on inspection.

The phase business order and the truth of coordinator-supplied invariant observations were deliberately not treated as repository defects. Recovery ownership, lifecycle/startup integration, API authorization and hardware effects remain later-task scope.

## Verification limits

The task report records 40 passing focused DB/object/schema tests, migration walk and style checks under the documented macOS import shims. Those results were reviewed as reported, not rerun. The existing concurrent tests use fresh contexts and do not exercise a retained stale ORM entity inside an outer writer scope. MySQL/PostgreSQL concurrency, Linux services, real restart/recovery and SAN/libvirt behavior were not verified in this review. They are not additional findings or requests to broaden Task 1.

Only this review artifact was written; implementation and tests were not edited.
