# Task 3c3 — durable detach and full coordinator invariant

Read task-3c-brief.md for complete coordinator acceptance and task-3c1-report.md /
task-3c2-report.md for existing interfaces. This unit completes the local attach/detach coordinator; it must
not leave a placeholder detach, terminal proof or cleanup path. Mandatory
Task3d subsequently routes this code through the actual conductor/OVO boundary
with DB access disabled on compute; full Task3 is not complete before3d.

- Extend the real shared executor with detach while preserving the existing
  once-only claim, external UUID lock, versioned phase order, sealed immutable
  intents, revision/host/owner checks, duplicate/RPC behavior and safe errors.
- Resolve the actual managed allocation, authoritative BDM/attachment/CI refs,
  source WWID, disk alias and SCSI tuple. Strictly validate running persistent
  domain and live/config agreement before effects. Ignore the new-attach enable
  flag and type allowlist for an existing safe detach; never waive identity.
- One live disk detach; wait/read actual absence. Then one config detach and
  prove absence. Only after both proofs may transport disconnect run. Require
  complete strict native absence observation after disconnect, then Cinder
  attachment delete/absence proof, BDM destroy/absence proof, allocation plus
  departing preserved descriptor release, and guarded terminal finish. Keep
  all controllers and history.
- If any read is unknown, partial or mismatched, or a native effect response is
  lost, preserve still-needed resources/guard and record a safe state. Never
  equate missing one device_path, an exception, heartbeat or method return with
  complete detachment. Do not use legacy retry/force/exception cleanup.
- Finish success only after the cross-component invariant is independently
  observed. Ensure detach address release and terminal DB updates remain safe
  under a crash/revision conflict; a partial DB result cannot permit a physical
  replay. Expose pure read observation helpers for Task6 without performing
  recovery here or weakening normal ACTIVE/original-host owner checks.
- Extend real-repository/stateful-native tests across every detach phase and
  interruption window. Include live timeout, partial XML, remaining alternate
  path/map, missing Cinder response, protected BDM binding mismatch, feature
  disabled, controller retained, descriptor removed, another operation conflict
  and stale worker after revision change. Re-run combined attach/detach matrix
  and directly affected RPC/manager/DB/Cinder/native selections, object/service
  version checks as appropriate.

Task3 final report must state which concrete native observations establish each
invariant and which ambiguous outcomes remain guarded for admin recovery. Local
tests do not establish Linux/QEMU/SAN or HA qualification. No power operations,
controller unplug, remote deployment or child agents. Commit scoped files and
write task-3c3-report.md with exact API/phase contracts, RED/GREEN commands and
outputs, self-review and later API/lifecycle/recovery requirements.

## Carry forward attach review fixes

Read the final Task3c2 fix section, not only the original report. The attach
review found stale gates when send callbacks or the adapter performed long
reads after the wrapper's guard, and missing durable WWID accepted as initial
discovery. Detach must use the actual mutation-boundary guard hook, after
its pre-send Cinder/native observations, tied to committed dispatch identity/
phase/revision. Keep first physical identity immutable and distinguish it
from later mandatory saved WWID. Reuse the shared fixed primitives; do not
reintroduce check-then-long-read-then-effect or optional saved identity.
The full domain topology readiness check is for stable entry/final boundaries;
intermediate live/config differences are intentional and require exact phase
observations plus real domain UUID/RUNNING checks.

## Detach cleanup completeness (self-review clarification)

Alias/address absence alone is insufficient if an unexplained extra disk can
remain in the same domain. Before effects, validate the complete known durable
frontend set from preserved_devices plus managed controllers/allocations, not
merely a subset; do not adopt unknown devices by taking a fresh snapshot.
Before cleanup, validate each actual scope against its accepted entry snapshot
minus only the departing LUN, including protected backend/source identity of
remaining disks. Reject duplicates/extras/rebound sources/unknown reads before
transport, Cinder or BDM cleanup. Keep semantic runtime-only XML differences
handled, all protected snapshot data internal, and attach behavior unchanged.
This is a same-domain completeness check, not arbitrary host/other-domain use
detection. Add regressions for unknown duplicate at entry and additions/source
changes during pre-disconnect reads, with retained resources and no cleanup.

Support-set consistency: normal unaddressed service nodes emitted by this Nova
(pty/tcp serial with logd, console/channel, graphics, emulator and disabled
devices as applicable) must not be blanket-rejected as unknown hardware. Use
realistic accepted XML fixtures. If the new detach classifier finds a layout
unsupported that old attach preflight ignored, apply the same narrow read-only
support check before new attach effects; do not create an attachment which
cannot be normally detached on the unchanged guest. Preserve the reviewed
attach state machine and ordinary disk/cdrom behavior. Conservative truly
unsupported hardware/layout limits must be explicit in the report.
