# Task5d scoped independent review

Full Task5d adoption gate, not final whole-branch review. Exact task base:
686b8a4281557f9bbc688ac6223a2b4dcfa9f232. Root supplies final HEAD and full task
review package after reading complete author report/raw covering evidence.

Read task-5d-brief.md first (current source release and approved decisions), then
complete task-5d-report.md. Saved preparation is a seam map with historical
baseline numbers, not current authority. Latest5c final report appendices and
closure are bounded interface evidence where needed, not an invitation to redo
its full review. The new task's report rationale must be checked against code.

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

## Adoption-specific risk lens

The public administrator preview/accept/status family extends this local
unreleased PVS2.108. Preview is read-only and safe; no caller XML/path/WWID/host
supplies authority. Admin policy and exact instance/project authorization apply
before inventory reads and replay. Missing DB/native/Cinder evidence must not
become an empty eligible inventory. API/errors/CLI/status never leak protected
CI/connector/secret/rawXML/hostpaths or raw exceptions.

Acceptance requires the unchanged versioned inventory digest, expected topology
revision (null absent is distinct from0) and stable UUID action key. Acquire
exclusive durable lun_adopt admission before recollection, including before
any topology exists; do not create empty topology just to lock. Preserve the
pre-admission generation snapshot so own barrier increments do not invalidate
the digest, while stale host/ABA/revision and concurrent writers remain excluded.
One atomic topology+terminal receipt publication, no transaction over reads.
Exact replays return the same identity, no redispatch; conflicting keys refuse.
Read-only abandoned-owner disposal must block late publication under the real
current-owner barrier, not invent settlement for unrelated physical effects.

All eligible legacy LUNs on the instance are accepted together, including full
controller occupancy, ordinary/root/CD-ROM/NIC/PCI/USB/machine/boot state.
No plan-as-new-allocation, new slot/controller, address/alias/BDM-mode rewrite,
connect/rescan/repair or native/Cinder/Neutron/power mutation. Actual readonly
local connector observation must use accepted selectedFC/iSCSI path; generic
all-protocol discovery can create NVMe identity files and is not a safe reader.
Unique protected current BDM/volume/attachment, protocol/target-LUN/connector and
whole-device WWID are required. Missing/ambiguous attachment, unsupported type,
encryption/multiattach, DOTtrue or invalid frontend is ineligible without repair.
New-attach flagoff does not forbid valid adoption; changed admission type policy
must not strand later detach/restore of already managed volumes.

Schema2's explicitly adopted identity must bind stable BDM/volume/frontend target
and exact SCSI tuple/controller index/model/PCI. Generated aliases are invocation
observations only; genuine user aliases preserved. Schema1 strict managed
ua-UUID identity must remain strict. Inspect every affected concrete selector,
restore/planner/pre-live/config/observation/release consumer touched by the new
representation; exact old object/receiver shapes reject instead of losing it.
Live-only or changed generated alias is distinct from actual address/identity
drift. Existing managed allocations remain unchanged when adopting remaining
legacy ones. Root adoption does not grant root detach at any route/version.

Verify real HTTPpreview→samekeyaccept→atomicreceipt→safestatus→first normaldurable
detach positive and CLI command/strictLocation handling. No adoption-specific
replacement detach engine or implicit adoption in old DELETE routes. Positive
flagoff restoration and shared controller occupancy must exercise actual consumers.
Conductor/OVO JSON with compute SQL disabled, old peer refusal, real-session races
against disk/NIC/lifecycle/firstLUN/adoption and late RPC/publication all matter.
Do not confuse mocked inventory fixtures with runtime/SAN acceptance.

5e-h full lifecycle/migration/HA producer integration, Task6 public recovery and
Task7 combined/runtime qualification remain later mandatory work. Task5d owns
its own narrow readonly disposal/publication contract now. The four earlier
backend skips and nestedFC callback uncertainty are not passes; acceptedPVS
principal/LUNextension limits remain. Name any real shared-contract gap now,
without treating a later fixture/proposed producer as already implemented.

## Method and output

Use /Users/dmitry/.agents/skills/superpowers/subagent-driven-development/task-reviewer-prompt.md.
Read full supplied diff once in bounded consecutive chunks. No diff regeneration
or whole changed-file rereads. Outside-diff reads require a concrete named risk
or bounded cut-off function; record the reason. No open-ended repository crawl.
No supplied-suite/style reruns. A specific unanswered code doubt permits one
focused probe, never broad/repeated race loops or dependencies/native actions.
Source/index/HEAD/branch read-only; no child agents. Write only ignored
task-5d-review.md, saving IN PROGRESS chunk coverage if needed for interruption.
Final report: separate Spec/Quality verdicts, strengths, Critical/Important/Minor
file:line findings, named checks and cross-task uncertainties. Root controls
acceptance and subsequent source release.
