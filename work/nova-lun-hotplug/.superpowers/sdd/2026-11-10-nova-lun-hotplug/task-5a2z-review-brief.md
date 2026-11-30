# Final5a2z scoped review requirements

Review the complete final5a2z implementation for spec compliance and quality.
This is a task gate; the whole-branch review follows all mandatory tasks.
Task base is `4a4736572f8a77619e748218c58cd3a89d29f2aa`. Root will supply the
final HEAD and full review-package file only after verifying the completed
author report and covering commands/results. No review release is implied by
the existence of this file.

Read `task-5a2z-brief.md` first, then its native/admin companions and accepted
`task-5a2z-pvs-handoff.md`. The parent `task-5a2-brief.md` supplies the complete
route checklist. Read the completed `task-5a2z-report.md` for claims and exact
test evidence; verify the claims against the diff rather than accepting design
rationales as proof. Earlier package reports are interface evidence, not a
reason to omit shared-control regressions introduced by this task.

## Binding global constraints

Verbatim from the plan:

- Hotplug and recovery must not automatically shut down, reboot, reset or pause the VM, or hot-unplug a controller. Explicitly requested lifecycle operations retain their native power semantics.
- A DISPATCHED/UNKNOWN physical effect is never replayed. Preserve transport, BDM and attachment while QEMU may use the disk. Persist intent before effects.
- Preserve existing disk/controller addresses. Feature disabled by default; KVM x86_64, single attach whole FC/iSCSI devices only. No encryption, multiattach, PR, partition/LVM/dm-crypt or arbitrary host path API.
- Old API disk/cdrom semantics remain. Disabling the flag does not disable safe detach, recovery or restoration of existing topology.
- Same-cell lifecycle support and migration target qualification are part of completion. Cross-cell transfer must reject managed topology before effects.
- Source archives and neighboring repositories are read-only inputs. Work only in this independent clone. Local tests do not prove SAN/QEMU/guest or HA acceptance.

The encryption/multiattach/backend restrictions above describe the new LUN
mode. The ordinary storage contract retains its separately qualified existing
disk/CD-ROM, encrypted and other supported paths as specified in the task brief.

Verbatim current design refinement of admission scope:

Для ВМ с сохранённой LUN topology или начатым первым подключением LUN допускается одна операция изменения устройств. Cell DB guard/revision обеспечивает межпроцессное исключение; в этом режиме существующая локальная блокировка `instance.uuid` защищает вычисление адресов и работу libvirt. До появления LUN topology обычные независимые операции над разными устройствами могут выполняться параллельно. Пока хотя бы одна их durable-запись остаётся незавершённой, первое подключение LUN не допускается. Это сохраняет обычную конкуренцию Nova и исключает устаревание первого LUN preflight. Транзакция БД не удерживается на время внешнего вызова. Вход в операцию повторно проверяет `instance.host`, task state и generation непосредственно перед эффектом.

Verbatim source-release contract:

> Private selector/RPC/service activation remains final5a2z.

The current5a2z brief and13-Nov design refinement bind explicit default-false
`[compute] device_mutation_enabled` independently of NEW-LUN enable_lun_hotplug.
Retained topology/tokens cannot fall through unguarded legacy after disabling a
gate. All-writer upgrade and pre-upgrade queue settlement are rollout
prerequisites; service version alone cannot retroactively grant authority.

## Scope and concrete risk lens

Assess actual public producer→serialized typed receiver→real helper→typed
receipt composition, fixed stored kind/step arguments, sync/cast semantics,
old-version refusal, direct legacy guards and flags/retained-work routing.
WAITING event wake remains a hint followed by atomic admission, never a
fabricated handoff or recovered invocation. Boot replacement is local policy.

Assess actual core LUN connect AND disconnect use of owned FC/iSCSI bodies.
The native scope must originate at winning dispatch, retain exact authority
through nested workers/observation/confirmation, and never come from a saved
DISPATCHED/UNKNOWN record. Shared native control must preserve ordinary
callers, owner-thread RPC restrictions and no yielding/RPC under state locks.
Check exact CI/owner/phase fences, sticky uncertainty, cancellation-recording
failure and explicit transport/selected-device absence before attachment delete.
Caller transport timeout and native-helper cancellation have different meaning.

Assess privileged nova-manage discovery/show and no-inflight disposition:
query/result bounds, exact cell/instance/project/token, safe projection, stable
expected-owner/revision/action-key replay, retained resources, genuinely
all-confirmed completion and honest DISPATCHED/UNKNOWN refusal. No arbitrary
handler/SQL/native plan or second public ordinary-token HTTP client is requested.

Later5b–h/6/7 obligations remain in the plan: report any cross-task requirement
not verifiable from this diff as a named uncertainty for root to resolve.
Scope boundaries do not establish completion of those future tasks or runtime
qualification. Assess any actual gap you find on its merits.

## Review method and output

Read the supplied full task diff file once in bounded chunks; it contains
commit/stat metadata and surrounding context. Do not rerun git state/diff
commands or reread changed files wholesale. Only a cut-off function may be read
in a bounded range, with the reason recorded. Inspect outside-diff code only
for a named concrete risk, one focused check per risk; no broad crawl or
repeat review of unchanged predecessor packages.

The completed author report carries exact covering test/style evidence already
checked by root. Do not rerun those suites or style tools. A focused probe is
permitted only for a named doubt no existing result answers; no repeated race
loops, dependency changes or native/cloud/power actions. Classify test-output
noise explicitly. Interrupted/fixture-only attempts are not completed passes.

Read-only source/index/HEAD/branch. Only the ignored `task-5a2z-review.md` may be
written. No children. Give separate spec-compliance and quality verdicts,
strengths, Critical/Important/Minor findings with file:line evidence, checks
performed and named cross-task uncertainties. Return concise verdict/findings
and report path; root owns final scope acceptance and downstream release.
