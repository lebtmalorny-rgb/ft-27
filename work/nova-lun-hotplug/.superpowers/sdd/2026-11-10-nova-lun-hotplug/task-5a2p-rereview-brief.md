# Task5a2p targeted re-review requirements

This is the combined I1/I2/I3 correction gate after your full PVS review,
not a second broad package review. Read the original task brief, combined
`task-5a2p-fix-brief.md`, your `task-5a2p-review.md`, and the completed
`task-5a2p-fix-report.md`. Root will supply the exact fix HEAD and diff file
after verifying the covering commands/results. Fix base is
`769cd860f6e927acf1e25fca2d8e72baf9dba0da`; full PVS base remains4302e7a.

## Binding constraints

Verbatim from the implementation plan:

- Hotplug and recovery must not automatically shut down, reboot, reset or pause the VM, or hot-unplug a controller. Explicitly requested lifecycle operations retain their native power semantics.
- A DISPATCHED/UNKNOWN physical effect is never replayed. Preserve transport, BDM and attachment while QEMU may use the disk. Persist intent before effects.
- Old API disk/cdrom semantics remain. Disabling the flag does not disable safe detach, recovery or restoration of existing topology.
- Source archives and neighboring repositories are read-only inputs. Work only in this independent clone. Local tests do not prove SAN/QEMU/guest or HA acceptance.

The approved current design specifies the admission scope (verbatim):

Для ВМ с сохранённой LUN topology или начатым первым подключением LUN допускается одна операция изменения устройств. Cell DB guard/revision обеспечивает межпроцессное исключение; в этом режиме существующая локальная блокировка `instance.uuid` защищает вычисление адресов и работу libvirt. До появления LUN topology обычные независимые операции над разными устройствами могут выполняться параллельно. Пока хотя бы одна их durable-запись остаётся незавершённой, первое подключение LUN не допускается. Это сохраняет обычную конкуренцию Nova и исключает устаревание первого LUN preflight. Транзакция БД не удерживается на время внешнего вызова. Вход в операцию повторно проверяет `instance.host`, task state и generation непосредственно перед эффектом.

## Review method and focused questions

Read the supplied fix diff once in bounded chunks. It contains commit/stat
metadata and full context. Do not rerun git state/diff commands or read whole
changed files again; a cut-off function may be read in a bounded range, with
the reason recorded. Outside-diff checks must answer a named concrete risk.
No broad crawl or repeated full-package review. Source/index/HEAD/branch remain
read-only; only the ignored report named below may be written.

Assess I1 operation-specific principal/reference semantics, positive multi-host
allow/reuse, retained same-rule uncertainty and final-deny proof. Assess I2
symmetric exact-resource admission plus actual native/receipt completion in
both independent orders, managed topology exclusion, WAITING/first-LUN and
UNKNOWN non-replay. Assess I3 introduced style closure and any semantic changes
hidden in formatting. Explain any regression discovered in this correction.

Do not rerun the supplied covering suites or style checks. Their exact commands
and outputs will be root-verified before release. A focused probe is allowed
only for a named doubt no existing result answers; no high-count loops or
dependency/native/cloud actions. Treat author rationales as claims to verify.
Review test-output noise and retain explicit baseline/dependency classification.

Write `task-5a2p-rereview.md`, with separate spec compliance and code quality
verdicts, strengths, Critical/Important/Minor findings with file:line evidence,
I1/I2/I3 disposition, checks performed and remaining cross-task uncertainties.
Return concise verdict/findings/report path. Full acceptance belongs to root
after resolving cross-task obligations, not to a successful test count alone.
