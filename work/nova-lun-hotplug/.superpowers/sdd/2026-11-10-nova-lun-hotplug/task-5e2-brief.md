# Task5e2 — actual local rebuild and rescue/unrescue

PREPARED, NOT SOURCE-RELEASED. Root must supply the accepted whole5e1 BASE and
final interfaces before release. No source work is authorized by this file yet.
This extracts the existing approved Task5e matrix, not additional feature scope.
One source writer; no repeats of predecessor broad audits or tests.

## Read first and required result

Read this brief, task-5e-execution-units.md, relevant rebuild/rescue rows of
task-5e-preparation.md, and the final5e1 handoffs supplied at release. Historical
versions and provisional interfaces in preparations are not current contracts.
Implement actual API -> conductor/RPC -> manager -> libvirt local rebuild from
ACTIVE and STOPPED, rescue with a protected temporary overlay, and unrescue.
Guard-only refusal and standalone helper positives do not close these rows.
Evacuation is the separate5h producer and cannot borrow local rebuild authority.

## Admission and effects under one owner

Use existing cell admission, finite receipt methods, receiver handoff/claim,
one-use native scopes and worker accounting. Preserve the native Nova task
transitions and immutable original host/node/cell/run, VM state, topology/boot,
image/flavor, BDM/attachment and source resources. Atomic admission precedes
proposed instance/image/system_metadata writes and all external effects. Actual
read-only compatibility and complete frontend/resource readiness precede power,
files, images, attachment replacement, shares and connections.

Reuse the accepted PreparedGuest and explicit local-power preparation modes;
do not fabricate startup admission, observed absence or native completion. One
full guest assembly must supply the validated frontend and materialized guest.
The exact required native helpers and remote mutations have finite intents and
protected outputs. No opaque wrapping of the whole legacy lifecycle body, new
workflow engine, arbitrary Instance.save/values map, or retry of DISPATCHED/
UNKNOWN. External peers remain outside SQL transactions; conductor calls remain
outside unsettled native closures. Preserve same-host firmware/NVRAM and current
whole-device WWID with the accepted provider evidence at actual use boundaries.

## Local rebuild

Compatible replacement image/root semantics preserve canonical machine and all
unaffected managed/ordinary device, NIC, controller and console identities.
Reject incompatible image/bus/machine before image/system_metadata changes or
power. `reimage_boot_volume` applies only to the existing root branch, never an
imported non-root LUN. Preserve explicit `preserve_ephemeral` semantics.

Account actual `_rebuild_default_impl` attachment replacement: new attachment
creation/confirmation, original attachment cleanup, protected BDM/CI publication
and subsequent connection cannot exchange source/target identities or lose
references on a partial failure. Reuse the accepted target/source contracts as
appropriate, but local authority is not destination/HA authority. Fresh current
WWID and binding checks must prevent domain use of a wrong LUN. A originally
STOPPED rebuild returns to STOPPED within the same parent invocation, without
admitting a second stop operation or releasing exclusion between child effects.

## Rescue and unrescue

Represent a finite protected temporary rescue disk/boot overlay independently
of the immutable original complete topology and current accepted boot. Preserve
all original addresses; reserve a nonconflicting temporary address using the
existing stable-device rescue machinery. Defaults that select legacy rescue
must select a compatible managed stable mode, not drop BDI or silently omit LUNs.
An explicitly incompatible rescue image/bus/device/machine refuses before power
or rescue image/file creation. Propose the exact overlay grammar and writer in
the work checkpoint before implementation; no generic topology mutation grant.

Unrescue uses protected original layout plus fresh current BDM/attachment/CI/
WWID/backend and firmware validation. Mutable `unrescue.xml` is an input to
verify, never standalone authority to launch stale host paths. Validate the
no-reconnect branch too. Remove only this action's confirmed rescue resources
after successful restoration. Unknown destruction/create/cleanup preserves both
original and rescue references and never starts another restore automatically.
Rescue passwords retain existing secret handling and never enter public status.

## Completion, tests and report

Use fixed successful state/metadata/task and boot-publication writers under the
same operation, with actual qualified native completion and separate live/
persistent observations. Preserve accepted5e1 pending/consumed boot-policy rules;
temporary rescue boot must not consume unrelated future policy. Manager/conductor
error decorators, broad catches, cleanup callbacks and finally blocks may not
clear ownership or publish false success. Feature flags off still permit these
completed-topology lifecycle routes; ordinary unmanaged behavior stays intact.

TDD actual producers/receivers/native-control and real DB/OVO/conductor with
compute SQL disabled; fake only external filesystem/libvirt/storage/network/
image peers. Cover ACTIVE/STOPPED rebuild, root reimage/preserve-ephemeral,
protected attachment replacement, stable rescue default/explicit overlay and
original-layout unrescue, BIOS and qualified same-host UEFI, ordinary root/disk/
CDROM/multiple ephemeral/NIC coexistence, and flag-off positives. Negatives:
admission both orders, stale owner/run/revision/host/RPC, early incompatibility
with zero first effect, wrong WWID, tampered saved XML, conflicting rescue address,
every replacement/cleanup uncertainty boundary, lost reply and late callback.
Assert resource retention, no replay/cleanup after uncertainty, and actual
terminal publication. Do not join separately seeded tests into an unrun chain.

Use the cached exact first-run recorder, focused RED/GREEN, then one affected
cover and changed-path E/F/W/compile/contract/full original unit diff checks.
Preserve all failures, corrections and warnings. No whole Nova suite, installs,
children, real socket/native/cloud/power/security/service work, push/merge/deploy
or feature activation. Local commit only after source release and checks.
Write task-5e2-work.md and full task-5e2-report.md with actual body/helper/error
matrix, overlay and resource identities, exact contracts/versions, commands/raw
evidence, source manifest/commit and remaining5e3/4/f/g/h/6/7 gates. Full original
BASE..HEAD independent review is required before accepting this bounded unit.
