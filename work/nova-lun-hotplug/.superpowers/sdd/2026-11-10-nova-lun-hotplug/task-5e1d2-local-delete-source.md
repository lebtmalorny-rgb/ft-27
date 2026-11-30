# Read-only source inventory for the pending API local-delete row

Read 2026-11-19 from the active Nova working source. No implementation or delete
effect is released by this note. Sole author is implementing the already released
collector-to-discover handoff first. This inventory avoids repeating that later
source lookup; it is not a complete delete/recovery design or runtime evidence.

## Current entry and reached effects

- `nova/compute/api.py:2429` `_delete` is reached by soft_delete, delete and
  force_delete. Public state/lock decorators perform legacy in-memory checks;
  they do not publish a durable native owner.
- `_delete` has effects BEFORE `_local_delete`: unscheduled/build-request
  destruction and volume cleanup (`_delete_while_booting:2347`,
  `_attempt_delete_of_buildrequest:2409`); shelved snapshot `image_api.delete`;
  `instance.update/save` without expected_task_state; optional confirm-resize
  RPC; allocation and mapping cleanup in early return paths.
- The host service liveness decision at approximately2556-2580 chooses local
  deletion when compute is down or missing. It is not physical fencing and
  cannot settle a late compute/native effect.
- The only production direct `_local_delete` caller found is `_delete:2599`,
  inside target_cell. `_local_delete:2687` itself is also called directly by
  unit tests and currently has no native ownership/admission check.
- `_local_delete` order: notification context -> network deallocate ->
  `_local_cleanup_bdm_volumes` -> Cyborg ARQ cleanup -> Placement allocation
  delete -> local callback -> instance.destroy.
- `_local_cleanup_bdm_volumes:2643` performs Cinder attachment_delete when an
  attachment ID exists, otherwise terminate_connection using stashed connector
  and detach; optional volume delete_on_termination; then BDM.destroy. It catches
  volume cleanup exceptions and continues, including to BDM destruction.
- Local `_do_delete` / `_do_soft_delete` update VM/task/terminated state, save,
  then mark instance mapping queued for deletion. `_local_delete_cleanup:2392`
  separately deletes Placement allocation and updates mapping.
- `_local_cleanup_bdm_volumes` is also called from build-request deletion and
  the legacy shelved-offloaded detach body at5346. The latter already selects
  storage_mutation.detach_offloaded or calls reject_untracked. Do not treat
  this shared helper as exclusive to local delete.

## Existing protection and its limits

- DB `instance_destroy` calls `device_mutation.guard_instance_write` at
  `nova/db/main/api.py:1328`; updates do so at2380, with metadata guard after it.
- `device_mutation.guard_instance_write:125` is a DB backstop. Managed topology,
  local-power, adoption and startup active ownership conflicts; other ordinary
  active records can be invalidated as needs_reconciliation by `_invalidate`.
  This prevents future authority, not physical settlement or safe cleanup after
  a previously dispatched effect.
- `require_legacy_unprotected:341` is expressly a current classification, not
  lifetime admission. It checks per-instance ordinary NVMe pending projection
  (including historical records whose projection remains pending) and open
  mutation rows. `storage_mutation.reject_untracked:40` also rejects managed
  topology and feature-enabled untracked routing. Neither is by itself an
  admission spanning later external calls.
- Consequently a new check solely inside `_local_delete`, or solely on final
  Instance/BDM destruction, is too late to cover preceding image/network/Cinder/
  Placement effects. A check-then-legacy-save pattern also does not arbitrate a
  concurrent first-LUN admission. Exact entry ownership and same-host incoming
  use/exclusion must be designed with the existing matrix; no service-down or
  task-state boolean may be interpreted as fencing.
- Build/cell0, shelved-offloaded, resized and remote-compute paths have separate
  existing semantics. Inventory them explicitly rather than silently narrowing
  ordinary compatibility or implementing full later Task5e4 delete work here.

## Existing tests to reuse where appropriate

Actual path is `nova/tests/unit/compute/test_api.py` (not test_compute_api.py).
Direct local-delete cases are around1399-1472: deleted Cinder volume still
destroys BDM/instance, notifications, network cleanup, and ARQ cleanup. Shared
cleanup tests around1474-1585 cover stashed connectors, attachment IDs and absent
host. These legacy mock positives do not prove current durable ownership or
source fencing. New controls should use actual repository state for refusal
before the first reached external effect, including actual public `_delete`
entry, while preserving authorized legacy positive paths with no protected use.

## Existing BuildRequest winner and deferred lifetime admission

Additional root read 2026-11-19, still source-only. BuildRequest._destroy_in_db
in nova/objects/build_request.py212 uses an actual API-DB DELETE and raises
BuildRequestNotFound when no row was deleted. Modern conductor
schedule_and_build_instances1799-1830 maps the instance to its cell, calls
_delete_build_request, and only the successful winner proceeds to ARQ creation
and build_and_run_instance. The losing helper2000-2058 cleans its just-created
Instance/BDM/tags and returns False. API _attempt_delete_of_buildrequest invokes
its own volume cleanup only after successful BuildRequest.destroy.

Legacy conductor build_instances850-867 has the same winner boundary on its
first attempt, but its reschedule branch bypasses that boundary and calls
_validate_existing_attachment_ids, which can create a Cinder attachment. Thus
mere BuildRequest/mapping absence is not a general source-retirement proof.
No new BuildRequest hook is part of the released early mapped-cell refusal.

Prepared task-5e4-brief.md already requires finite delete/restore kinds using
the existing instance barrier before image/resize/task effects; exact original
source and per-resource bindings; one API/conductor/native owner; and receipt-
bound final retirement. Reuse that required admission design when closing the
remaining lifetime race, rather than adding a second deletion journal. Its
positive source-down path depends on actual5h/6 source exclusion and effect
settlement; RESIZED delete depends on actual5f confirmation/source cleanup.
Those producer dependencies remain open, as do the recorded nested UUID-lock
and test_destroy_timed_out regressions in task-5e4-open-regressions.md.
