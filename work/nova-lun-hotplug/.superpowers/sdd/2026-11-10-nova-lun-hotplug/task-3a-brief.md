# Task 3a — immutable native phase intent and single-attempt Cinder calls

This is the first sequential unit of Task 3. It supplies the journal and
Cinder contracts used by the later adapter and coordinator; it does not expose
the feature to tenants yet. Work only in this checkout.

## Requirements

1. Extend `nova/db/main/lun_hotplug.py` and the corresponding cell model,
   migration and versioned object with immutable per-phase native intent.
   Each intent is internal canonical JSON plus SHA256, keyed by phase name.
   Sealing is allowed only for a registered NOT_SENT phase, with the same
   revision/owner/instance/topology guard as other writes. An exactly repeated
   seal may be accepted; a different payload for the same phase must conflict.
   Dispatch must reject an unsealed phase. Once sealed, no ordinary update,
   serialization or phase transition may remove or replace an intent.
2. Native intent is separate from the immutable client request and mutable
   observations. It records precise effect arguments or immutable references
   plus hashes. Later consumers will include domain/BDM/attachment identities,
   alias/address and connection-info/XML hashes. Do not add credentials to
   topology or any public response. This task defines a generic trusted
   internal JSON contract, not tenant-supplied effect arguments.
3. Preserve all prior journal properties: one active operation, atomic CAS,
   immutable resource IDs, no physical replay of DISPATCHED/UNKNOWN, no lease
   takeover, guarded release only after proven invariants. Exercise real
   SQLite DB, nested serialization and schema migration/model matching.
4. Add scoped Cinder APIs for new LUN consumers: volume read at microversion
   3.63 with the actual `volume_type_id` UUID, encrypted/multiattach/status,
   owning project and attachments; and single-attempt attachment create,
   update, complete and delete. Name APIs clearly and document return shapes
   in the report. Preserve existing API behavior including legacy retries.
5. Single-attempt means one native mutating request even after 500/504 or a
   connection timeout: bypass existing retrying decorators and disable
   cinderclient/keystoneauth connect/status-code retries for this path. Keep
   read-only discovery/authentication separate. Do not catch unknown results
   as absence, and do not log request credentials or unsafe exception bodies
   in these new methods. Existing legacy error behavior is unchanged.
6. Use existing error translations and attachment result normalization where
   safe. Prefer a small shared request body helper or scoped wrapper, avoid
   copying all legacy API methods. Do not weaken validation to accommodate
   a misleading legacy `volume_type_id` that is actually a name.
7. TDD: first observe meaningful failures for unsealed dispatch, rebind/removal,
   serialization and single-attempt behavior. Tests must exercise actual retry
   boundary and assert mutation call counts/results after 500/504 and timeout;
   test unchanged legacy retry behavior and UUID-vs-name reads. Run all added
   tests plus directly affected DB/object/migration/Cinder regression modules.

## Existing interfaces and environment

- `get_operation` / `get_topology` return dicts or raise LunHotplugNotFound.
- Owner is exactly host/executor_id/generation. `update` currently permits
  additive NOT_SENT phases. `dispatch`/`confirm`/`unknown` perform transitions.
- Object versions are new/unreleased 1.0 in this branch. If changing their
  version/compatibility, justify the result and update version tests. There are
  no released users of the new migration; choose a coherent migration strategy
  and run schema/model tests rather than leaving schema drift.
- Legacy `_untranslate_volume_summary_view` mislabels `vol.volume_type` as
  volume_type_id; do not alter that legacy behavior as part of this task.
- `cinderclient()` factory currently sets CONF.cinder.http_retries. The local
  installed client uses keystoneauth SessionClient; inspect its actual keyword
  contract when adding zero-retry support and verify construction in tests.
- Local validation: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python
  validation/run-unit.py MODULES`. See validation/README.md for provenance and
  explicit macOS import shims. No Linux/storage/runtime acceptance is available.
- No remote deployment, source archive modification or source-repo edits.

## Delivery

Implement tests first; use focused red/green then the affected regression set
once. Commit only task-owned files. Full report at
`.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-3a-report.md`: exact APIs,
files/commits, red/green commands and results, relevant logs, self-review,
remaining consumer contracts and environment limits. Return only status,
commits, one-line tests and concerns. No child agents.
