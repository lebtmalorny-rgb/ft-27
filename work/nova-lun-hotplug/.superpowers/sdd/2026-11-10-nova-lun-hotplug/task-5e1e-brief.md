# Task5e1e — actual soft reboot and complete local-power integration

PREPARED, NOT SOURCE-RELEASED. Depends on accepted whole-c and d. Root supplies
their final handoffs and exact accepted BASE before release. One source writer;
this is the remaining already authorized Task5e1 row, not a new power API or
permission for hotplug/recovery to reboot a VM.

## Read first and actual result

Read this brief, task-5e1-brief.md including its root-resolved soft-fallback
section, final b/c1/c2/c3/c4/d handoffs and task-5e1b-decisions.md. Existing
historical version numbers in the parent brief are not current contracts;
consume the accepted handoffs. Do not repeat prior broad source audits.

Implement actual requested soft reboot through API -> RPC -> compute manager ->
libvirt, preserving the one admitted local-power owner. Complete the supported
soft success and genuine settled/no-send fallback rows using actual native
producers and the existing qualified runtime profile. A later RUNNING state,
elapsed timeout, mock False or arbitrary libvirt error does not prove success
or permit fallback. Hard fallback remains part of the explicit reboot request;
attach/detach, startup, timeout and administrative recovery gain no power rights.

## Preparation, settlement and reuse

Use the actual immutable local-power request and fixed DB/OVO methods, fresh
protected source run/host/node/task/topology/boot/BDM/network inputs and actual
PreparedGuest. Complete known capability/frontend/firmware/resource preparation
before the first power, network, share, file, serial or storage effect. Preserve
ordinary device semantics, same controller/disk/console addresses, current LUN
WWID and mutable NVRAM. No independent second full guest assembly, caller-ready
flag, invented startup admission or authority restored from journal UNKNOWN.

Current Guest.shutdown uses an unflagged libvirt shutdown and may prefer QGA.
The approved finite no-send branch requires fresh actual live XML proving ACPI
disabled AND no configured QGA channel, bound to the current owner/original
run, before ANY shutdown call. Seal that exact no-effect decision and enter the
accepted d hard path under the SAME operation/owner. ACPI absence alone is
insufficient; do not globally alter Guest.shutdown or disable a working agent.

When a shutdown is sent, account it exactly once under the original native
invocation. A returned send is not completion of a delayed guest action. Require
the qualified actual inactive/raw-SHUTOFF outcome for the original QEMU I/O
lifetime and the accepted lifecycle-policy/no-respawn/exclusion conditions.
Account actual on_poweroff behavior. Timeout, late outcome, lost response,
replacement connection/domain or unjoined helper keeps UNKNOWN and blocks hard
fallback/retry/cleanup. A replacement domain with the same UUID cannot be used
as evidence for or targeted by the old invocation.

After a positively settled soft stop, reuse the d fixed preparation and
materialization/native-create/terminal-publication machinery with explicit
purpose-specific authority. Keep reached effects as their finite phases and
typed outputs, not one opaque wrapper around the legacy soft-reboot body.
Revalidate after stop and before native use; a fresh access observation cannot
settle an earlier uncertain effect. Preserve attachments/CI and pending share
ownership; no bad-volume removal of a managed LUN or automatic NVRAM repair.

## Terminal state and boot semantics

Use the real d successful terminal writer and c1 boot transition rules for the
requested lifecycle. Persist accepted boot/schema/consumed-policy anchor and
fixed instance outputs atomically only after actual qualified native completion
and separate live/persistent observations. Startup still restores current boot
without consuming future policy. Pending replacement/clear, already consumed
historical clear/order and retained history after detach keep their accepted
semantics. Unknown outcomes preserve previous accepted boot, metadata and
ownership; manager exception/decorator/finally paths must not falsely finish.

## Tests, closure and remaining boundaries

TDD actual API/RPC/manager/driver/native-control and real DB/OVO/conductor with
compute SQL disabled; only external libvirt/kernel/storage/network/filesystem
peers are faked. Required positives: soft reboot and fresh no-method/no-send
fallback, local root plus ordinary disk/CDROM plus LUN, BIOS and same-host UEFI,
feature flag off, actual boot-policy publication, and ordinary unmanaged paths.
Negatives: ACPI or QGA available but unobserved request, timeout/late action,
wrong run/host/owner/revision, duplicate request, late callback after replacement,
known incompatible firmware/frontend before effects, wrong WWID after connect,
and failed post-native comparison. Assert exact single send, no hard fallback
after send uncertainty, no cleanup/replay and no SQL transaction across peers
or conductor call inside an unsettled native closure.

Run focused red/green then one affected local-power integration cover that
connects accepted stop/start/hard with new soft rows; do not repeat unrelated
predecessor suites. Exact first-run recorder, raw logs, changed-path E/F/W/
compile, original unit diff and actual changed contract version checks required.
Use existing cached environment; no installs, real socket/native/cloud/power/
security/service operations, children, push/merge/deploy or flag activation.
Write task-5e1e-work.md and full task-5e1e-report.md with exact effect/settlement
matrix, versions, commands/results, source manifest/commit and limitations.
Local commit only at release; full original BASE..HEAD independent review.

Whole5e1 closure requires all b/c/d/e actual rows and no unresolved in-unit
Critical/Important finding. The recorded original delete/terminate regressions
remain mandatory5e4/final, not passed by a stop-only substitute. Other5e2–4/f/g/h/
6 code and7 native/backend/all-writer qualification remain separately required.
No claim of SAN/QEMU/guest/HA readiness follows from the local fakes.
