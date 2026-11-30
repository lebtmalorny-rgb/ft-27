# Task 3c1 — observation/readiness and strict compute contract

This is the first of three sequential units of Task3c. The complete Task3c
requirements remain in task-3c-brief.md, but this unit owns only the concrete
native observation/readiness primitives, disabled configuration/capability,
read-only preflight RPC and the requested HTTP401 regression. Do not implement
an incomplete/stub execute handler. The actual execute RPC and coordinator are
wired in 3c2/3c3. No public tenant feature is exposed yet.

## Scope

- Add a strict read-only whole-host transport observation sufficient to reason
  about connect/disconnect outcomes. A saved device_path disappearing is not
  proof that alternate FC/iSCSI paths or a multipath map are gone. Do not rely
  on os-brick helpers which rescan/login, mutate state or hide read errors.
- Inventory current SCSI devices and relevant block/mapper devices against the
  sealed original normalized target/LUN authorization and saved WWID. Distinguish
  CONNECTED, ABSENT, MISMATCH and UNKNOWN. Wrong WWID on an expected target/LUN,
  or the same WWID on an unauthorized supported-transport path, is not absence.
  A retained matching multipath map even with no slaves is still present.
- ABSENT requires complete stable inventory with no relevant device/map;
  incomplete/unreadable relevant metadata, disappearing devices, inconsistent
  second reads, missing required sysfs interfaces or exceeded scan bounds mean
  UNKNOWN. Recognized unrelated non-SCSI/local devices must not be mistaken for
  the LUN. Keep scan size and response sizes bounded, return only safe metadata.
  No block-data I/O, rescan, login/logout, sysfs writes or new mutating ioctl.
- Mere CONNECTED inventory does not prove a safe attach. A connected source
  additionally passes the existing whole-device inspector with the protected
  path, complete original allowlist and saved WWID. Expose precise adapter
  signatures so the next coordinator can use observations without effects.
- Add read-only readiness/detach preflight as needed: actual UUID, KVM x86_64,
  RUNNING, persistent domain, consistent live/inactive disk descriptors,
  canonical machine and protected BDM/connection references. Preserve the
  authorized_paths versus observed paths distinction. Domain disappearance or
  read errors never silently imply a device is absent.
- Add default-disabled new-attach configuration, empty allowed volume-type UUID
  list, real driver capability and strict versioned read-only compute preflight.
  New RPC minor 6.6, service version70. Unsupported driver/version fails rather
  than downconverts. Default-disabled new attach must not disable restoration,
  safe detach, read-only observation or recovery of durable existing topology.
- Execute handler/actual admission state handling remains 3c2/3c3; do not expose
  a placeholder path pretending to run the workflow. Public API remains Task4.
- Close Task3a minor coverage with real HTTP401 peer/refresh-capable auth tests:
  all four once mutations one request/no refresh; legacy behavior unchanged.
  Existing commit49312ea and its13-test evidence may be retained in this unit.

## Tests and delivery

TDD on actual helper behavior with realistic temporary sysfs layouts plus
native/HTTP doubles. Cover alternate path names, absent saved path with a live
alternate, empty-but-present mapper, wrong/changed identities, incomplete reads,
changed scans, actual full absence, and connect observation requiring whole-
device proof. Readiness and RPC tests must assert zero native effects, strict
version/capability gates and default configuration. Run covering tests plus
directly affected selections once after meaningful changes; no native acceptance
claim. Local validation harness/provenance from prior units applies.

Work only in this clone. No children, remote deployment or native host mutation.
Commit scoped files and write task-3c1-report.md beside this brief (move/rename
the interim task-3c report into it if needed). Report exact APIs, safe observation
meaning, RED/GREEN commands and outputs, files/commits, review of limits and
the next executor's obligations. Parent dispatch base is d983931, so the report
and review cover all unit commits including49312ea. Return concise status.

## Following units (not this scope)

- 3c2: real durable attach executor, sealed versioned phase flow, BDM/Cinder/
  native effects and failure matrix, execute RPC handler.
- 3c3: real detach executor, final cross-component invariants and combined
  attach/detach interruption matrix. Task3 is not complete until this passes.
