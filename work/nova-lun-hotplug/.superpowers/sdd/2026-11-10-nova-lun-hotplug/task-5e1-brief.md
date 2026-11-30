# Task5e1 — actual local stop/start and reboot integration

SOURCE RELEASE from accepted Task5d HEAD
1fe710bb5484e12afa41972f48d04e196bdafcef on feature/lun-hotplug.
Local source/test edits and commit are authorized for the sole released author.
Read this first, then task-5e-execution-units.md and the local power/admission/
layout portions of task-5e-preparation.md. That preparation has historical line
numbers and contracts; use current symbols and accepted reports. This unit is
part of the mandatory full5e matrix, not a replacement for rebuild/rescue/shelve/
unshelve/delete or5f/g/h/6/7. Existing source clone/branch remains isolated.

## Required result and scope

Positive managed stop (including already off), stopped start, soft reboot,
settled soft→hard fallback and explicit hard reboot through the actual existing
API→RPC→manager→libvirt routes. Use current durable cell admission, protected
journal/OVO/conductor, one-use native scope and worker accounting. Integrate
purpose-specific task/metadata/BDM/mount/config writes and catch/finally wrappers;
a guard-only refusal or standalone new engine is not complete support.

Explicit user lifecycle requests retain their requested power semantics.
Hotplug, recovery, restart, timeout and reconciliation gain no power authority.
Unknown/unsettled soft attempt cannot trigger hard fallback. A later RUNNING
observation cannot turn an unknown reboot into success. Preserve source domain
identity/run generation through stop and any recreation, and prohibit delayed
old callbacks from overwriting current state or using a replacement domain.

## Existing accepted contracts to consume

Read task-5d-final-handoff.md for exact accepted interfaces/versions and limits.
Current service74/computeRPC6.10/scheduler4.6/OVO1.11+Topology1.1; extend only
where this actual new contract requires, with strict old-peer tests.
5b startup/source capture/cleanup final report,5c target/regeneration final
appendices,5d boot/association/real-conductor final correction handoff are the
interfaces. Read only relevant sections; do not repeat whole predecessor audits.
Existing no-op Service publication anchor and instance/journal ordering remain;
no external I/O inside DB transactions. SQLite does not prove backend row locks.

Wire fixed local lifecycle kinds and immutable request before first task write
or effect, then actual receiver claim under host UUID exclusion. The old
lifecycle_stop foundation placeholder must align with POWERING_OFF. Carry one
invocation through nested helpers; no fabricated ordinary token, generic state/
values patch or executable scope reconstructed from stored DISPATCHED/UNKNOWN.
All effectful continuations must use winning authority and confirmed outputs.

Compatibility validation must precede mount, power, image/metadata or attachment
changes. Regeneration preserves full controller/device addresses, saved canonical
machine and whole-LUN WWID, including same-WWID new path. Existing ordinary
volume/CDROM/nativeLUKS1/externalLUKS2 qualified behavior stays separate from new
LUN restrictions. Invalid/incompatible inputs refuse before first effect; a
wrongWWID after connection preserves uncertainty/resources and prevents use.
Managed controllers are never hot-unplugged. Newattach flagoff still permits
restoration and all required completed-topology lifecycle routes.

## Current boot and future PVS policy

Consume final schema1/schema2 boot semantics, strict volume and qualified local
BDM associations. Actual saved boot is distinct from requested future PVS policy.
This unit must implement a finite explicit lifecycle boot transition bound to
current topology/descriptor and actual desired policy revision/receipt plus
exact device/BDM identities. If no standalone policy revision exists, identify
and use/extend the existing protected local receipt generation; do not invent
caller-authoritative policy version or silently infer current order from BDM
boot_index. Preserve existing policy-clearing semantics where supported; do not
confuse an explicit clear with no pending change or add a new public clear API.
Final accepted descriptor changes only
under the actual lifecycle completion transaction, preserving other fields.

Same-host BIOS/UEFI positives remain required. Source origin equality describes
accepted configuration, not arbitrary firmware file ownership. Actual file/
configuration use needs qualified same-host readiness where consumed; preserve
mutable NVRAM contents and do not copy/overwrite them during read-only preflight.
Cross-host resource producer is5e3/f/g/h; do not redefine all UEFI unsupported or
claim migration support here. Any exact shared readiness extension needed for
this local unit must be concrete and consumed by the actual builder.

## Actual native/body and error requirements

Existing soft reboot calls shutdown/launch and can fallback to hard. Establish
accounted settlement before fallback, retaining no-duplicate-send guarantees.
Hard reboot/start destroy then rebuild/config/connect/create: preserve all
protected resources and account each reachable helper under the same owner.
Bad-volumes callbacks cannot silently remove a managed LUN to make boot succeed.
Stop retains its LUN attachment; post-power share deactivation/umount uses actual
PVS child authority and acknowledged results. Pending shared umount prevents
reuse through the existing mount manager. Do not weaken PVS principal gates.

Actual manager task-state transitions, saved power/vm state, shelved metadata
side effects reached by generic helpers, error decorators and final device
metadata writes must not clear ownership or falsely finish after uncertainty.
Use fixed permitted local mutations and atomic receipt finish, preserving
unrelated unmanaged behavior and ordinary independent-device concurrency.

## Meaningful proof, review and report

Tests first against actual producers/receivers and real DB/OVO/conductor with
compute SQL disabled; native/network/storage peers remain fakes. Cover each
positive power row, both admission orders vs LUN and ordinary changes, duplicate/
stale host-generation/revision/RPC requests, early compatibility refusal,
wrongWWID/no launch, settled fallback vs unknown/no fallback, startup/error
bypasses, explicit future policy including clear, schema2 local-root and UEFI,
flagoff and unaffected ordinary paths. Assert no DB TX at external peer calls.
Do not run the whole Nova suite or unrelated predecessor matrices.

Use existing cached runner/dependencies and exact warning classifications.
Record every actual failure, correction and final covering command/raw result.
Changed-path E/F/W/compile/diff and actual object/service/RPC compatibility checks
where contracts change. No native/cloud/power commands, dependencies, children,
push/merge/deploy/activation. Local commit authorized only at source release.

Write task-5e1-report.md and current task-5e1-work.md; report exact interfaces,
producer/receiver/body matrix, local evidence, downstream handoffs/qualification
limits and complete manifest/commit. If the unit has one concrete representation
or existing native boundary that prevents progress, send that to root with
source evidence; do not waive a required success case or broaden into a generic
workflow engine. Root reads report then independent reviewer examines full unit
from its recorded BASE; no unit or whole5e acceptance by author alone.

Execution provenance: use validation/run-unit.py, cached Python3.11 and existing
flake8 profile; no installs or repeated denied Docker/network attempts. Existing
selected fake-libvirt may use NOVA_UNIT_SYNC_TPOOL=1, never native proof. Final
report task-5e1-report.md, checkpoint task-5e1-work.md, local commits only. One
source writer; no child agents. Read existing sourcefiles handoff when an actual
local helper reaches resource deletion; do not broaden into5e3/5e4 producers.

## Root-resolved shared session and soft-fallback boundaries

Author found startup.connect_volume requires Session and startup-specific request
layout. Root approves fixed LocalPowerSession subclass with explicit topology/
bindings/source-binding accessors in affected shared consumers. Its action/native
invocation must use purpose-specific lifecycle OVO/DB guards/grants, never startup
admission/resume or a fabricated startup-shaped request. Capture authoritative
snapshot atomically under existing barrier BEFORE own task/generation changes,
store fixed protected action_receipts; retain generic begin/handoff/claim ownership.
Cover accessor consumers and existing startup/target/ordinary crypto controls;
no arbitrary values-map/phase-engine or authority from restored UNKNOWN records.

Sent-but-unobserved shutdown remains UNKNOWN/no fallback. NativeControl worker
return does not settle a delayed guest ACPI/agent action. Required positive soft
fallback may use a genuine PRE-SEND unsupported/no-effect decision under the same
admitted request, with shutdown never called; not a mocked False or arbitrary
libvirt error. Preserve normal default shutdown selection when a method may exist.

Root checked local Guest.shutdown -> unflagged domain.shutdown and driver soft
loop, and these primary sources:
- https://libvirt.org/html/libvirt-libvirt-domain.html#virDomainShutdown
- https://libvirt.org/html/libvirt-libvirt-domain.html#virDomainShutdownFlags
- https://libvirt.org/formatdomain.html#hypervisor-features
- https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_driver.c
  (qemuDomainShutdownFlags1707-1762, agent preference then ACPI).

API returns when request is issued; defaults can select an agent. Root-approved
bounded no-send policy for selected KVM/x86: fresh protected live XML proves ACPI
disabled AND no configured QEMU guest-agent channel (stronger no-channel allowed),
before ANY shutdown call. Omitted togglable ACPI is off per domain-format docs.
Record explicit no-effect decision bound to actual instance/domain identity and
current owner, then execute authorized hard path. Absence of ACPI alone does not
qualify if an agent may exist. Test no-method positive and ACPI/agent-present
unobserved request -> UNKNOWN/no fallback. Account actual on_poweroff behavior
when proving soft success; no elapsed-wait/RUNNING inference. Source-profile
qualification is not installed native-host proof; preserve Task7 version/runtime
gate, no global Guest.shutdown policy change or generic cancellation mechanism.
