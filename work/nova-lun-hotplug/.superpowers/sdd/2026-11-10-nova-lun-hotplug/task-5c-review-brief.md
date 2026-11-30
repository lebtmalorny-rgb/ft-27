# Task5c scoped review requirements

This is the full Task5c target qualification/regeneration gate, not the final
whole-branch review. Exact task base is
`db5289075e6009fe8449e74a6999f0adadfc8c1e`. Root supplies final HEAD and full task
review-package after reading the completed author report and raw covering
results. This file does not itself release review or the next source task.

Read task-5c-brief.md first, including approved staged destination selection,
then task-5c-startup-handoff.md and complete task-5c-report.md. The saved named
preparation/interface notes identify exact seams where needed; do not repeat a
broad audit of unchanged earlier packages. The report's architecture and claimed
coverage must be judged against actual code.

## Binding global constraints

Verbatim from the plan:

- Hotplug and recovery must not automatically shut down, reboot, reset or pause the VM, or hot-unplug a controller. Explicitly requested lifecycle operations retain their native power semantics.
- A DISPATCHED/UNKNOWN physical effect is never replayed. Preserve transport, BDM and attachment while QEMU may use the disk. Persist intent before effects.
- Preserve existing disk/controller addresses. Feature disabled by default; KVM x86_64, single attach whole FC/iSCSI devices only. No encryption, multiattach, PR, partition/LVM/dm-crypt or arbitrary host path API.
- Old API disk/cdrom semantics remain. Disabling the flag does not disable safe detach, recovery or restoration of existing topology.
- Same-cell lifecycle support and migration target qualification are part of completion. Cross-cell transfer must reject managed topology before effects.
- Source archives and neighboring repositories are read-only inputs. Work only in this independent clone. Local tests do not prove SAN/QEMU/guest or HA acceptance.

The new-LUN backend restrictions above do not remove separately qualified
ordinary disk/CD-ROM or encrypted-device behavior.

Verbatim current design refinement of admission scope:

Для ВМ с сохранённой LUN topology или начатым первым подключением LUN допускается одна операция изменения устройств. Cell DB guard/revision обеспечивает межпроцессное исключение; в этом режиме существующая локальная блокировка `instance.uuid` защищает вычисление адресов и работу libvirt. До появления LUN topology обычные независимые операции над разными устройствами могут выполняться параллельно. Пока хотя бы одна их durable-запись остаётся незавершённой, первое подключение LUN не допускается. Это сохраняет обычную конкуренцию Nova и исключает устаревание первого LUN preflight. Транзакция БД не удерживается на время внешнего вызова. Вход в операцию повторно проверяет `instance.host`, task state и generation непосредственно перед эффектом.

## Concrete task risk lens

Review owned root Placement trait add/remove/preservation and the distinction
between receiving-code capability, NEW-LUN enablement and runtime qualification.
Check authoritative source-cell/instance/owner/topology binding, required trait
before candidate queries, preservation after network request parameter overwrite,
serialization/retries/alternates, and zero tenant flavor/image mutation.

Check the staged single-instance candidate-only scheduler contract: full filters,
weighing and Selection mappings/version/alternates preserved, but no claims,
source allocation transfer, HostState/group consumption or claimed-response
fallback. Old scheduler/compute contracts must refuse instead of dropping
semantics. Actual target qualification must bind cell/root provider/service and
domainless native layout, including forced/direct and alternate destinations.
It must precede source effects. Native storage preparation is a separate owned
phase; compatibility alone is neither a connection grant nor fencing.

Check actual _get_guest_config and pre_live_migration consumers, including early
failure before directory/backend/storage/network effects; immutable complete
frontend before connect; current authorized BDM/attachment/volume/connector/
protocol/target-LUN binding; saved nonempty WWID before connect and actual whole
device WWID afterward. Same WWID at a new host path must succeed. Wrong or unknown
post-connect identity must retain actual effects and prevent domain use without
compensating disconnect/retry. Exact CI-save receipt must not become generic save.

Check one whole-guest build, placeholder replacement, boot/IOMMU/all ordinary
addresses, empty retained controller, NEW-LUN flag off, missing-domain startup and
mixed ordinary-volume restoration. Use genuine winning startup/target native
scope; a source RUNNING check must not be imposed on a domainless destination.
Protected Service->instance->journal publication order and compute-SQL-disabled
OVO/conductor contracts remain required where consumed or extended.

Read the final root clarifications in task-5c-brief.md. Ordinary encrypted
startup uses a bounded distinct CI receipt; target preparation keeps destination
results in its protected receipt without rewriting source BDM/attachment/CI.
The partial pre-live storage stage must not masquerade as full destination-ready
completion. Offloaded unshelve admits only the exact hostless/offloaded state
under a genuine conductor owner, with fixed target delegation; no hostless
compute authority or substitution of the destination into the source instance.
Inspect the actual contracts and their tests, including downstream handoff.

The brief assigns full source lifecycle/cold/live/HA producers to5e/f/g/h. Name
concrete later integration requirements instead of treating a shared consumer or
fixture as their completed workflow. Task5d adopted identity and Task6 recovery
also remain mandatory. Four5b backend tests and nested FC callback liveness are
unexecuted/inconclusive qualification gates, not implied passes from5c tests.

## Method and output

Use the task-reviewer template, separate Spec and Quality verdicts. Read the full
supplied task diff once in bounded chunks; no git diff regeneration or whole
changed-file rereads. Outside-diff checks require a named concrete risk; only a
bounded cut-off function may be reread. No open-ended codebase crawl.

Root verifies author commands/results before dispatch. Do not rerun supplied
suites/style; only a focused probe for a specific unanswered doubt is permitted.
No repeated race loops, dependencies, children, native/cloud/power/deployment
work. Keep warnings, fixture errors, skips and interruptions correctly classified.

Read-only source/index/HEAD/branch. Write only ignored task-5c-review.md, with
clearly IN PROGRESS coverage checkpoints if necessary for daemon recovery, then
complete verdicts, strengths, Critical/Important/Minor file:line findings, named
checks and downstream uncertainties. Root owns acceptance and source release.
