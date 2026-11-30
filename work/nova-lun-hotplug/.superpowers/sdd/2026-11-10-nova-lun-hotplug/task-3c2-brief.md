# Task 3c2 — durable attach executor

Read task-3c-brief.md for the shared coordinator requirements and
task-3c1-report.md for the now-implemented observation/readiness/config/RPC
interfaces. This unit implements the actual attach half; 3c3 adds detach and the
combined acceptance matrix. Do not silently skip shared correctness properties.

- Implement the real compute executor, external UUID process lock, durable
  once-only owner claim, versioned ordered phase flow, strict immutable native
  intents and safe failure status. Wire the execute RPC/manager handler only
  when it executes this actual code. Duplicate delivery/restart observes the
  saved operation and never replays claimed effects.
- Implement attach end to end: strict admission rechecks/readiness; pure plan;
  immutable BDM identity/name and durable topology reservation; native BDM and
  Cinder attachment; live then config controller only if new; Cinder update;
  connect/strict physical proof; protected connection_info save before QEMU;
  live then config LUN; Cinder complete; complete independent invariant proof;
  guarded terminal finish. Retain reusable empty controllers.
- Use existing native/Cinder once methods, never legacy implicit cleanup. A
  request failure before any effect can finish failed with no phantom reserved
  device/controller. After uncertain effects, keep resources and guard with
  safe reason. Record/read identities after lost create responses; never create
  another resource blindly or reset phases to NOT_SENT.
- Each native device intent's connection_ref must match the authoritative
  protected BDM/operation identities and hash before invocation. Preserve the
  original Cinder-authorized target/LUN set independently of physical observed
  paths. Protocol/WWID validation is mandatory even for an allowed type UUID.
- Do not hold a DB transaction open across native calls: dispatch must commit
  before the call. Each later guard check uses fresh durable state. New config
  flag/default/capability from 3c1 applies to new attach only; existing operation
  observation stays possible when disabled.
- Add stateful Cinder/native fakes plus real SQLite repository/BDMs. Exercise
  success, controller reuse, ownership/state/project/version/gate rejection,
  and interruption before dispatch, between dispatch/send, after effect/lost
  response, and before confirmation at every attach effect. A restarted/new
  executor must issue no second effect, power call or unsafe cleanup. Assert
  resource state, not only mock call sequence.
- Preserve the public parent execute signature/phase helpers so 3c3 adds detach
  without duplicating the safety loop. An unsupported kind must fail before
  effects; do not add a fake-success detach implementation. API exposure is
  later Task4; this intermediate unit is not a complete feature delivery.

Use Task3a/3b/c1 reports as exact interface contracts, integration-notes.md for
source-backed traps, and the established test runner/provenance. No child
agents, dependency installs or host/cloud effects. Run meaningful RED/GREEN and
directly affected regressions, commit scoped files and write task-3c2-report.md
with exact APIs/flow/intents, results/logs, self-review and outstanding detach
integration. Return concise status/commits/test results/concerns.

## Admission request contract for the following API unit

Define and document one canonical internal request shape in this unit; Task4
will normalize the HTTP volumeAttachment into it. Required fixed values are
device_type=lun, disk_bus=scsi, delete_on_termination=false, with volume ID
already fixed by the journal. Preserve any accepted device/tag intent exactly
rather than silently changing it; reject unsupported metadata before effects.
The executor must not accept a client-supplied connection_info, host path, native
intent, proof bit, BDM identity or attachment identity as authority. Pure
allocation/name selection may use manager helpers, without reserve decorators.

The later recovery unit needs separate pure observers and reusable sealed-phase
execution, but implement no automatic recovery or ownership takeover here. An
external lock excludes cooperative old executors only while held; it cannot
settle outstanding libvirt/Cinder/os-brick requests. A point-in-time match or
absence must not erase evidence of an unsubmitted-versus-delayed ambiguity.

Cinder attachment shape warning: the existing _translate_attachment_ref moves
status/instance/timestamps into connection_info once backend connection data
exists; reserved attachment records retain them at top level. Use a strict
normalization that preserves actual attachment identity/provenance, and feed
real translated records into stateful tests. Raw API-shaped fake records alone
would miss this integration boundary.

Native CI preparation also replaces only the safe metadata part of legacy
DriverVolumeBlockDevice._volume_attach: it normally adds serial=volume UUID
when absent, because get_volume_id prefers data.volume_id then serial. Ensure
the authoritative attachment/BDM UUID agrees with any backend-supplied volume
identity before adding a missing Nova reference, and seal/hash the prepared CI
at the correct stage. Keeping internal serial identity is compatible with the
existing LUN XML suppression; do not copy the legacy attach/complete exception
cleanup. Cover a backend response without data.volume_id.
