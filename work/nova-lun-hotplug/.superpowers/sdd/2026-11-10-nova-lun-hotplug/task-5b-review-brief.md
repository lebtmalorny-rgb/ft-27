# Task5b scoped review requirements

Review the complete startup, bypass-admission and protected source-cleanup
consumer implementation for spec compliance and quality. This is one task gate;
the whole-branch review follows all mandatory tasks. Exact task base is
`3907da947711f514b7fd375f9e8aba90bad868f7`. Root supplies final HEAD and the full
review-package file only after checking the completed author report. This file
does not release a review or the next implementer by itself.

Read `task-5b-brief.md` first, including its root dispositions, then
`task-5b-wire-handoff.md` and the completed `task-5b-report.md`. The brief's named
companion files provide concrete interfaces if needed. Verify report claims
against the supplied diff, rather than accepting explanations as proof.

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

Check the early metadata writer and direct callers, and mount reconstruction
before `_set_host_enabled`/`host_up`, including retained pending effects across
process death. Check coherent fresh authority, no first-LUN versus unmanaged
startup TOCTOU, immutable canonical frontend, and successful running/configured
host-boot startup with NEW-LUN flag off. Check user STOPPED/PAUSED eligibility.

Check every named periodic/event bypass in the brief before its first effect or
state reset, including exception/decorator paths. The brief assigns full later
lifecycle/migration bodies to5e/f/g/h and generalized regeneration to5c: identify
their exact handoff obligations and any actual5b gaps, without treating an
admission-only test as proof of a deferred native body.

Check original-source snapshot capture, generation/action/host identity, retained
post-delete evidence, exact claim/dispatch/confirm receipts, and target isolation.
Check source-retirement and target-handoff evidence are distinct from a stored
snapshot or lease. Check local resource exclusion against new attach in both
orders, lifetime through UNKNOWN, lock ordering and the distinction between
same-host overlap and qualified different-host reuse. No DB transaction may span
native I/O; no saved DISPATCHED/UNKNOWN record may reconstruct effect authority.
Read the concrete source-files boundary at the end of the brief and its named
handoff; check actual refusal/completion semantics and report the downstream
positive producer/file-cleanup obligation explicitly.

Check OVO/conductor indirection with compute SQL disabled, typed writer binding,
current versus historical mount references, and all changed contract versions.
Assess named positive and negative tests and affected regressions against real
consumer behavior. Record precise downstream integration/qualification items as
uncertainties for root to resolve; scope boundaries are not runtime proof.

## Review method and output

Follow the task-reviewer template. Read the complete supplied task diff once in
bounded chunks; it contains commit/stat metadata and surrounding context. Do
not rerun git diff/state commands or reread changed files wholesale. Only read a
bounded cut-off function if needed, recording why. Inspect outside-diff code
only for a named concrete risk, one focused check per risk; no broad crawl.

The author report carries exact covering test/style evidence checked by root.
Do not rerun these suites or style tools. A focused probe is permitted only for
a named doubt no existing result answers. No repeated race loops, dependency
changes, native/cloud/power actions, or child agents. Classify output noise and
interrupted/fixture-failed attempts accurately.

Read-only source/index/HEAD/branch. Write only ignored `task-5b-review.md`.
Give separate spec-compliance and quality verdicts, concrete strengths,
Critical/Important/Minor findings with file:line evidence, checks performed, and
named cross-task uncertainties. Return concise verdict/findings and report path.
