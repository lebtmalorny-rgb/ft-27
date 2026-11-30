# Task5e1d — actual stopped start and explicit hard reboot

SOURCE RELEASED from accepted whole-c HEAD
dd627dafe4ce5a95b1f0db7a2f5c56847021f6b8 on feature/lun-hotplug.
One sole source writer; accepted c1/c2/c3/c4 final handoffs are supplied. This extracts
the already authorized Task5e1 scope; it does not
replace the required soft reboot/remaining lifecycle units. Local source/tests
and local commit are authorized in this clone only; no push/merge/deployment.

## Read first and required result

Read this brief, task-5e1-brief.md, final c1/c2/c3/c4 handoffs supplied at release,
and task-5e1b-final-handoff.md. Reuse exact accepted fixed interfaces rather than
repeating predecessor broad audits. Implement actual stopped start and explicit
hard reboot through existing API -> compute RPC -> manager -> libvirt routes.
No standalone helper-only positive or guard-only rejection closes this unit.
Historical version numbers in the parent and earlier handoffs are not current
contracts; the accepted c4 handoff at release is the latest version reference.
Before substantial source edits, write the concrete active-domain preparation,
finite effect/settlement and terminal-publication sequence to task-5e1d-work.md
and send root the proposal. Root will resolve concrete representation or ordering
questions; continue independent scoped preparation while a question is pending.

Explicit user power requests retain native semantics. Attach/detach, startup,
recovery, timeout and reconciliation gain no extra power authority. Existing
stop remains accepted and ordinary unmanaged behavior must remain compatible.
The separate e unit owns real soft reboot and settled no-send hard fallback.

## One authority and complete preparation

Use actual LocalPowerSession request/snapshot/claim and purpose-specific DB/OVO
methods. Do not borrow startup admission, fabricate startup-shaped requests,
restore executable authority from a DISPATCHED/UNKNOWN row, or add a generic
phase/state/values engine. Capture immutable intent before task/power effects;
retain one winning owner through wrappers and nested helpers. Revalidate host,
node, cell writer, source run, task and topology/boot/device inputs at exact
boundaries. All external peers stay outside DB transactions.

Extend the finite PreparedGuest/typed materialization machinery only for these
actual local-power producers. Full frontend/firmware/local backend/serial/volume
capability preparation precedes first destructive power, VIF, share, file,
image, attachment or metadata effects. Same-guest materialization, current
WWID/provenance and one-use native invocations remain mandatory. Root/ordinary
volume/CDROM and console/controller identities must survive regeneration.
Known invalid inputs must fail before any otherwise valid first effect.

Current active domain identity and inactive configuration observations must be
bound to this operation. Do not make its prepared guest claim domain absence
before an authorized hard-stop effect actually confirms it. Actual destruction
must settle for the original run before replacement creation; late callbacks
cannot observe or mutate a replacement UUID incarnation as the original.
Every reached native helper requires its exact finite phase and typed output.
Known OFF and acknowledged destroy outcomes remain distinct from UNKNOWN.
No retry or automatic cleanup after entered uncertain create/destroy/connect.

Account existing serial/VIF/share/CPU/file helpers according to their actual
behavior, with the same owner and original resources. Do not silently drop a
managed LUN through bad-volume callbacks or overwrite mutable NVRAM in preflight.
Firmware readiness is fresh c3 qualified evidence, not path/origin equality or
permission-repair work. Unknown external effects retain ownership and resources.

## Desired boot transition and terminal writer

This unit supplies the actual c1 desired-policy consumer and real terminal
publisher. Build the exact current frontend/generated-default map from the one
assembly, call the finite BootTransition with protected captured policy and
bindings, and apply it under this local-power authority. Startup continues to
restore current accepted boot without consuming future policy. Cover explicit
new replacement and clear, consumed historical clear/order, detached historical
selected device, absent legacy intent and fresh protected legacy intent.

Schema1 promotion must use actual distinct qualified post-native live and
persistent observations, tied to current run/owner/revision and unchanged full
layout/associations. Do not create observation proof from the prepared frontend,
adopt(), duplicate one XML read, or synthesize successful terminal fixtures.
Publish the exact validated boot_publication grammar and topology/schema/anchor
atomically with fixed successful vm/power/task/terminal outputs. Retain referenced
policy/publication rows and preserve prior accepted state on uncertain outcome.

Finite clone outputs requiring persistence (vcpu model, default devices,
machine-type metadata) need a concrete fixed successful local-power writer;
no unrestricted Instance.save or generic patch callback. Preserve confirmed CI
and mount child ownership. Exceptions, manager decorators and finally blocks
must not clear task/ownership, discard attachments or falsely finish. New-attach
flags off must still permit the completed-topology lifecycle paths.

## Tests and handoff

TDD against actual API/RPC receiver/manager/libvirt paths and real DB/OVO/
conductor with compute SQL disabled. Fake external libvirt/storage/network/
filesystem peers only; no live hosts. Required positives: stopped start and hard
reboot with local root + ordinary disk + LUN, BIOS and c3 same-host UEFI; exact
same controller/device/console addresses and current whole-device WWID.

Required negatives: duplicate/stale owner/generation/revision/RPC; admission in
both orders versus LUN/ordinary mutation; late invalid frontend/firmware with no
first effect; wrong WWID without guest create; stop/destroy/create uncertainty
with no retry/cleanup; losing old callback cannot publish or touch replacement;
failed post-native comparison leaves prior boot/anchor. Test actual successful
publication, policy clear/replacement/historical consumption, schema promotion,
flag-off restoration and relevant ordinary unmanaged paths. Assert no peer call
inside SQL transaction and no conductor call inside unsettled native closure.

Focused red/green, then one affected covering selection and changed-path checks.
Use cached Python3.11/run-unit.py and existing E/F/W profile. Record exact argv,
env, exit, raw outputs, warnings and corrections, not reconstructed success.
No whole Nova suite, dependency installs, native/cloud/power/security actions,
children, push/merge/deploy or feature activation. Local commit only on release.
Write task-5e1d-work.md and full task-5e1d-report.md with body/helper/error matrix,
exact contracts/versions, native-phase evidence, terminal writer, commit/manifest
and remaining e/5e2–4/f/g/h/6/7 gates. Independent whole BASE..HEAD review required.

Root named source check before release: current LibvirtDriver.power_on delegates
to _hard_reboot. The old body destroys before rebuilding, ensures instance_dir,
may recreate backing images, allocates mdevs and reaches _create_guest_with_network
with a special retry. These are distinct concrete effects, not permission to
wrap the entire old function in one opaque native phase. PreparedGuest presently
requires missing domain; d must supply a real active-domain preparation mode
before its authorized destruction, not call the startup absence check afterward
and claim preflight preceded power. Examine/account these exact helpers when
implementing d, preserve ordinary unmanaged behavior and current feature scope.


## Root decisions A/B/C after concrete source check — 2026-11-16

Root read the complete initial work proposal and actual driver._destroy,
destroy/cleanup/_cleanup/_hard_reboot/power_on, Guest.launch/delete_configuration,
driver.suspend, API reboot state gates, guest_plan.validate and c1 BootTransition/
_promote_schema1 bodies. These decisions refine this existing authorized unit.

A. APPROVED finite retained-resource start/HARD implementation. Requested power
semantics require the actual explicit stop/new launch, not reproduction of every
legacy repair side effect. Do not call generic destroy/cleanup/undefine or legacy
recursive _destroy against a replacement. Preserve attachments, existing local
disk/firmware/NVRAM resources and qualified ordinary volume/CDROM/nativeLUKS1/
externalLUKS2 paths; account necessary reconnect/VIF/share/serial/CPU helpers with
finite phases. Known missing backing, unqualified mdev/PMEM or local encrypted
repair must fail before any effect, not silently drop devices or change feature
scope. If this introduces a newly known restore incompatibility that current
first-attach/adoption can accept, identify the exact seam and propagate real
readiness validation before accepting new management; do not leave that mismatch
as a runtime disclaimer. No generic repair engine or permission changes.

IMPORTANT native semantic nuance: old Guest.delete_configuration uses both
VIR_DOMAIN_UNDEFINE_MANAGED_SAVE and VIR_DOMAIN_UNDEFINE_NVRAM. Existing
Guest.launch passes only PAUSED or0 to createWithFlags; libvirt can restore a
managed-save image. Retaining the persistent definition must not turn explicit
HARD from SUSPENDED into memory resume or retain stale boot-policy state.
After original OFF is positively settled and before define/create, use a finite
original-domain managed-save disposition: actual hasManagedSaveImage(0) absence
as no-effect, or exactly one purpose-authorized managedSaveRemove(0) with a fresh
same-original-object absence check and typed confirmation. Bind captured original
connection/domain/config and owner; no arbitrary saved-state path deletion.
Lost/late/unknown removal stops continuation, no retry. Preserve NVRAM exactly;
never RESET_NVRAM or broad undefine. Model HARD suspended/paused explicitly and
test saved-memory disposal, missing-save no-effect, uncertainty and NVRAM retention.
Start retains its requested fresh-start semantics under the same fixed path.

Primary API check performed by root:
https://libvirt.org/html/libvirt-libvirt-domain.html#virDomainCreateWithFlags
and its virDomainCreateFlags definition: FORCE_BOOT discards managed save;
RESET_NVRAM is a distinct destructive flag. We select explicit accounted save
disposition instead of hiding that extra effect in a generic launch/cleanup.
This is source semantics, not a live libvirt/helper qualification claim.

B. APPROVED finite protected local_power_source receipt and private complete
preparation view for schema1. Actual distinct current source observations and
full protected BDM/NIC/source/owner/revision/cell binding provide current boot;
retain the ORIGINAL schema1 topology/anchor and separate view/source digests.
No generic schema2 writer, borrowed adoption, synthetic native success or changed
desired-policy authority. c1 prepare_boot_overlay explicitly permits a qualified
observed current descriptor for schema1; its original snapshot, NULL/history/
fresh-policy checks remain. Only actual distinct post-native observations and
fixed terminal transaction may promote. A preflight view is not an accepted
topology, executable grant or future native-completion receipt.

C. APPROVED explicit absent-domain local-power mode for accepted complete schema2
with current boot/inventory and valid own admission. Bind qualified actual absence
and connection/source exclusion, recheck before effects/define/create; no destroy
send for absence. A raw missing-domain exception, expired lease or current UUID
absence does not settle an older DISPATCHED/UNKNOWN effect or fenced host. Such
ownership remains blocked by existing durable admission. Schema1 plus missing
source cannot invent its boot before-image and must refuse before effects.

Purpose-specific guest plan validation is required: do not weaken startup's
request/action/ACTIVE-RUNNING-taskNone predicates. Add finite local-power inputs,
plan and firmware source modes for the actual supported existing API states;
paused/suspended are existing explicit HARD states, not permission to introduce
automatic pause. Separate active run from settled OFF/missing observations, keep
same_host_reuse and running attach/adoption predicates exact. No general caller
boolean selecting arbitrary eligibility. Version and old-peer gates follow the
actual new contract; service publication alone is never execution proof.


Named firmware seam: after confirmed replacement definition, persistent XML
contains the approved desired boot, not the original source hash. Distinguish
protected original-source preflight from confirmed replacement-definition/
pre-launch view using the sealed plan and actual typed phase confirmations.
No caller-selected ready/stage flag or fabricated post-native observation; old
effects keep original run binding. Revalidate current eligibility at its actual
consumer without conductor inside an unsettled native closure. If provider
validation imports a new own module, extend c3 mandatory actual-code/artifact
provenance accordingly; do not make newly executed validation code optional.


## Root decision D — topology-free ordinary compatibility

Author found selected() means feature-enabled OR startup_protected. Ordinary
VMs therefore enter local-power admission when the feature is enabled; managed
PreparedGuest correctly refuses snapshot.topology=None. Preserve ordinary
start/HARD behavior, without inventing managed topology or imposing managed
firmware/backend/device constraints on topology-free VMs.

Root read actual API/manager routing, local_power.admit, instance_barrier,
guard_instance_write/_guard_instance_owner, generic instance_update and LUN
admission. Generic instance_write guards active owners, but an established
topology without an active operation does not itself reject the write. A plain
protected-only lookup followed by old task save is not a complete atomic route:
first attach may finish between them. Task-state changes must not erase unknown
physical outcomes and permit a new managed attach while old effects remain.

Retain actual atomic local-power admission/exclusion and use its protected
snapshot.topology=None as the authoritative finite ordinary branch. This is not
permission to manufacture a startup request, reuse managed grants or fabricate
an empty schema2. Keep one winning owner through the actual ordinary body and
fixed successful terminal result; unknown outcomes retain exclusion/resources.
Legacy ordinary hardware semantics remain supported, including cases outside
the managed retained-resource qualification; do not blanket-reject ordinary VMs.

Before implementing that branch, propose the smallest concrete sequence of
legacy helpers, metadata writes and native boundaries in task-5e1d-work.md.
Reuse existing ordinary/startup patterns only where they actually match this
purpose and winning owner. No opaque whole legacy body wrapper hiding peer/RPC/
metadata mutations; no generic unrestricted Instance.save grant. If this needs
another bounded implementation subunit, identify the exact split and interfaces;
ordinary compatibility is still mandatory before whole-d acceptance. Independent
current managed-path checks may continue while this sequence is resolved.

Tests must cover actual ordinary API/RPC/manager/driver start/HARD with feature
on and off, no invented topology, both admission orderings against first LUN,
late/stale delivery, failed/uncertain native completion retaining exclusion and
real conductor/DB boundaries. An ordinary check must not be a managed test with
only its allocation dictionary emptied.


## Root-approved implementation partition

After full ordinary proposal/source review, root accepted d1/d2 split. Exact
bounded current task is task-5e1d1-brief.md (same active author, originalBASE,
report/work/validation paths; no restart). It completes managed start/HARD and
actual publisher, including all ordinary sibling semantics and feature-off
unmanaged behavior. Feature-on topology=None is interim explicit preeffect hold,
not supported success and not whole-d completion. Required d2 ordinary owned
compatibility is PREPARED in task-5e1d2-brief.md for fresh author after d1 review.
Whole-d remains open until actual d2 ordinary bodies/races and full parent-range
review close; only then release e. No user requirement is waived by sequencing.
