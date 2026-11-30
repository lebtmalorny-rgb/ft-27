## Task 4: Public API and client

**Files:** schemas/volumes.py, volumes.py, API version history/max, routes.py, new operation controller/schema/policy, compute/api.py adapters, CLI tools and API/unit tests.
**Interfaces:** PVS microversion 2.108 accepts `device_type=lun` and omitted/scsi bus only, rejects delete_on_termination true. Existing POST 200/DELETE202 return operation header and Location. GET operation is side-effect free, project+instance authorization and sanitization; attachment GET/list include type/bus/latest operation. Idempotency key UUID replay even after completion; changed request conflict. Delete chooses managed LUN path from stored topology regardless microversion. CLI extension uses normal endpoints with preserved key and `--wait`; no fallback disk. Request quota/policy/volume owner check before journal; old compute rejected.
- [ ] Tests first for versions/bus/flags, old disk/cdrom behavior, headers, history after detach, crossproject and crossinstance lookup, repeated key conflict and safe oldversion detach.
- [ ] Implement controller/schema/routes/policy/views and compute API; use returned operation in HTTP response without synchronous physical waits.
- [ ] Provide installable OSC plugin or clearly packaged CLI wrapping existing add/remove volume contracts and operation polling; tests with HTTP transport doubles, no real cloud access.
- [ ] Run relevant API/policy/client tests and commit.


## Integration supplement

- Read Task3c1/3c2/3c3 reports for the final execute/preflight/config/RPC signatures before
  implementing API admission. Use new real type-UUID Cinder read, and check all
  attachments, including reservations. Existing create only forwards
  device_type; new disk_bus handling must remain LUN-scoped so ordinary disk/
  cdrom does not gain an unspecified bus matrix.
- The spec allows an absent Idempotency-Key: generate one internally. A supplied
  key must be a UUID; normalize it and the request (omitted scsi/default false
  is equivalent to explicit values). Lookup replay BEFORE mutable Cinder status,
  feature-enable and taskstate checks, after authorization. Exact replay returns
  original operation; do not re-dispatch blindly. Atomic admission still rechecks.
  Transport redelivery of the SAME operation ID may be used only while the
  durable row is still pending/unclaimed with no receiver phase. The receiver's
  once-only claim must make a race/duplicate harmless. Once any receiver phase
  exists, return its recorded operation and use explicit recovery; never replay
  native effects to compensate for an uncertain API/RPC response.
- Existing boolean parameter schema accepts multiple forms. Normalize explicitly
  so the string false is not treated as true or an unvalidated truthy value.
- Keep default 200 POST and 202 DELETE. New-operation headers include ID+Location.
  POST response may have device None until compute reserves it. No physical waits
  in API. Old-microversion DELETE detects managed volume using durable state and
  invokes safe new path; replay after BDM removal must use history before BDM get.
- Preserve LUN delete-on-termination=false on attachment UPDATE too, regardless
  of request microversion; a later update must not bypass the creation guard.
  Volume swap/replacement of a managed LUN cannot use the legacy path and change
  its identity behind durable topology. Reject that unsupported path before
  effects; a journaled LUN replacement workflow is outside this task.
- GET shows only an explicit safe allowlist: operation/volume IDs, kind, status,
  phase, safe reason_code and timestamp/revision needed by clients. Never expose
  request/intent/connection-info/observations wholesale, hostpaths or secrets.
- Tenant history requires live owning instance and policy; after deletion only
  admin can read. InstanceMapping eventually disappears during archive: support
  explicit admin read-only cell scatter (handling unavailable cells distinctly)
  or a retained index, not an assumption that the ordinary instance lookup will
  always work. Verify server_id and operation_id relationship in every path.
- GET/list attachment new fields are microversion-gated. Latest operation lookup
  should avoid accidental cross-instance/project rows and unnecessary per-BDM
  queries where one scoped repository lookup suffices.
- CLI may be a clearly packaged standalone extension wrapping standard server
  add/remove volume requests with normal OpenStack auth/catalog/endpoints. Keep
  one key for one action across retries and --wait the operation, not just volume
  status. Reject unsupported microversion instead of silently issuing disk.
- Cover schema/version/policy/headers, terminal replay and reserved attachments,
  old-version safe detach, orphan admin-only history, secret sanitization and
  HTTP transport doubles. Earlier untouched API volume module baseline374passed.
- No remote cloud mutation. Local .venv/validation/run-unit.py provenance applies.
  Commit scoped files, full report task-4-report.md beside brief, no child agents.

Protected journal detail: the current attach executor seals exact connector,
serialized connection_info and protected device XML in internal native_intents.
Those may contain secrets or host paths. Never serialize the OVO/row wholesale
for API/audit/logging; explicit safe view projection applies to every status,
error and replay response. Add a sanitization case with nested secret fields
in actual native_intents, not merely unused observations.

Current executor request contracts (check final reports before use): attach
requires exactly version=1, device_type=lun, disk_bus=scsi,
delete_on_termination=false, device=null or exact /dev/sd[a-z]+, and tag=null.
Non-null tags are explicitly unsupported for new LUN mode; do not silently
discard them or change ordinary disk/cdrom tags. Detach's approved canonical
shape is only {"version": 1}; resource identities come from protected durable
state, never DELETE body fields. HTTP defaults normalize to these shapes.

Required read APIs: Task4 may add narrow read-only methods in db/main/lun_hotplug.py and objects/lun_hotplug.py for scoped replay lookup before mutable checks and bulk latest operations by instance/project/volume. Reuse normalized canonical request/conflict semantics; do not make writer admission checks optional. Verify real serialization, cross-project/instance boundaries and terminal history. Coordinate OVO hashes against reviewed Task3d1.1 base; unreleased snapshots are not deployment contracts.
