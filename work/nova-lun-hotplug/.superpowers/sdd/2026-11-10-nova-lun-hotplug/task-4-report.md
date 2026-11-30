# Task4 preparation — public API and packaged client

Status: PREPARATION ONLY. Source ownership is not released. Task3c3 review and
mandatory Task3d conductor integration precede implementation. Inspected HEAD
was `f40aa49`; final signatures and object hashes must be reread at the supplied
reviewed Task3d base. No source/test edits, suites, dependencies, child agents,
commits or remote cloud actions were performed. This report is the only edit.

## Inspected contracts and implementation choices

- Read Task4 brief first, then Task3c1/3c2/3c3 interface/identity/guard sections,
  Task3d brief and preparation report, local controller/schema/routes/policies,
  compute API, Cinder metadata reads, journal DB/OVOs and cell lookup helpers.
  Task3d plans Operation OVO1.1 with strict rejection of1.0 backport; retain it.
- API maximum is currently2.107. Its create schema permits disk/cdrom, lacks
  disk_bus; controller forwards device_type only. Add2.108 schema and explicitly
  end2.107 schema at2.107. disk_bus is LUN-only, omitted means scsi; disk/cdrom
  must retain their current accepted fields/behavior. Normalize accepted boolean
  forms with strict strutils conversion. Reject non-null tags, non-scsi bus,
  true delete_on_termination and non-null devices outside `/dev/sd[a-z]+` for
  LUN. Canonical attach has exactly version/device_type/disk_bus/
  delete_on_termination/device/tag; canonical detach is exactly `{"version":1}`.
- Preserve POST200 and DELETE202 via ResponseObject headers. Prescribed route
  is `/servers/{server_id}/os-volume_hotplug_operations/{id}` and operation ID
  header `OpenStack-Volume-Hotplug-Operation-ID`, plus Location. Parent clarified
  that these exact spellings are prescribed by the accepted design, and they
  are retained across API/client. POST device may be null until reservation.
- Existing GET/list already expose device_type at2.107. Preserve that behavior;
  gate disk_bus/latest-operation additions at2.108. Use one scoped latest-row
  lookup per request, not one journal query per BDM. Only emit safe operation
  summaries and current attachment type/bus, never raw topology.
- Authorization order: resolve live owning instance and enforce attachment
  policy; normalize UUID key/request; read scoped replay before mutable volume
  status, feature flag, taskstate and compute readiness. Exact replay returns
  the existing operation including terminal history. New admission performs
  actual volume-owner, type UUID, all attached/reserved attachment, encryption,
  multiattach, host compatibility and quota checks before journal creation;
  atomic admit retains its own instance/host/task guard recheck. Replay cannot
  bypass instance/project policy. Supplied UUID keys normalize; absent keys are
  generated once and returned so the caller can preserve the action identity.
- Existing repository has public get_operation/get_topology but replay exists
  only privately inside admit. Add narrow read-only scoped replay and bulk
  latest-operation DB/OVO methods; reuse `_replay` rather than reimplementing or
  weakening mutable admission. Parent explicitly approved this required scope
  extension during preparation, with serialization and scope tests. Reconcile
  OVO method hashes with the actual Task3d base, not this pre-release checkout.
- Prefer returning replay without dispatch. If transport redelivery is needed
  for a lost initial cast, permit only the SAME operation ID while still
  pending/unclaimed with no receiver phase; never reinterpret claimed,
  DISPATCHED, UNKNOWN or terminal state as permission to send. Final behavior
  must use the reviewed Task3d receiver once-only claim and no legacy cleanup.
- DELETE currently reads Cinder and BDM before dispatch. Move managed-history/
  replay selection before those mutable reads, for every microversion. Durable
  allocation determines managed LUN routing. A same-key completed detach must
  work after BDM removal. Unmanaged disk/cdrom retain their legacy path. A LUN
  BDM lacking valid managed topology must fail closed rather than become disk.
- UPDATE must forbid setting delete_on_termination true for managed LUN before
  bdm.save. Reject managed-LUN swap/replacement before `_update_volume_regular`
  or `_update_volume_swap` can make effects, regardless microversion. Add a
  compute API guard as well so alternate callers cannot bypass controller logic.

## Read-only history and safe views

Tenant GET requires a live owning instance, project-aware reader policy and
exact operation.instance_uuid/server_id/project match. Existing compute get
targets context via InstanceMapping; instance-actions read_deleted behavior is
not sufficient after that mapping is archived. Add an explicit admin-only
orphan-history policy and read-only scatter using existing cell helpers when
the live owning instance/mapping is absent. Catch named operation-not-found
inside the cell callback; treat unavailable/error/timeout cells distinctly
from a complete404 search. Verify server/operation binding again on every
result, reject ambiguous duplicate findings, and return a safe503 when absence
cannot be established. No tenant scatter, mutation, recovery or native read.

The shared view must whitelist operation ID, volume ID, kind, status, phase,
safe reason_code, revision and client-needed timestamps. Do not expose project,
host, request, idempotency material, phases, observations, native_intents or
OVO primitives wholesale. Test nested secrets and paths in actual protected
native_intents on new, replay, terminal and status responses. Error mapping
must use safe fixed reasons, never raw native exception bodies or payloads.

## Capacity integration found during preparation

`max_disk_devices_to_attach` is owning-compute configuration. The pure device
helper calls compute.utils.check_max_disk_devices_to_attach, but current LUN
preflight returns only version/machine/new_attach_enabled/allowed_volume_type_ids;
executor device reservation occurs after admission. Task4 requires quota before
journal. Add a read-only owning-compute capacity check to preflight or return
strict capacity data consumed before admit, preserving executor recheck. API
local CONF alone is not proof of the owning host's configured limit. This
requires narrow manager/RPC/contract tests in addition to the file-list outline;
parent explicitly approved it with strict response validation and the fresh
executor recheck retained. No extra Cinder volume creation quota is implied by an
attachment of an existing volume.

## Client choice and sequential scope

Recommend two sequential implementation/review units after Task3d release:

1. Task4a API/admission/history/schema/policy/DB+OVO read adapters and complete
   HTTP/controller/policy/scope/serialization regression matrix.
2. Task4b packaged CLI, transport-double tests, public usage and2.108 fork
   contract documentation against the frozen Task4a response/header shapes.

Parent approved this sequential split during preparation. It changes neither
acceptance nor the requirement to finish all Task4. Task3d is now the sole source
writer from f40aa49; Task4 remains read-only pending its reviewed handoff.
Prefer a small separately packaged CLI under tools rather than modifying OSC's
own add/remove command registration inside the Nova service package. It can
use keystoneauth1 loading/session/Adapter (already present here) for normal
OS_* auth, TLS, catalog compute endpoint, region and interface options. Accept
explicit server/volume UUIDs; send standard server attachment POST/DELETE,
discover/require2.108 with no disk fallback. Generate/print one UUID key before
the first request, allow an explicit reusable key and retain it for bounded
transport retries. `--wait` polls the returned operation route until terminal
success/failure; needs_reconciliation and timeout are explicit non-success,
not volume-status polling. Do not follow an arbitrary cross-origin Location
with credentials. Client tests use HTTP transport doubles, never a real cloud.

The local .venv exposes Keystone's auth/session/adapter argparse loaders; no
dependency installation is needed for preparation or tests. A standalone
package can declare its existing Keystone dependency for later installation.

## Remaining gates

Await reviewed Task3c3/Task3d base and explicit source release. Reread final
facade/OVO/preflight signatures before writing tests. Then meaningful RED/GREEN,
focused API/policy/client and required integration checks using existing
`.venv`/`validation/run-unit.py`, scoped commits and independent review remain.
Earlier reported API baseline374 is prior evidence only, not a run performed
here. Lifecycle/recovery/native hardware qualification remains later work.
