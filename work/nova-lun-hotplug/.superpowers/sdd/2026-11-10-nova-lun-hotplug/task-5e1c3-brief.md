# Task5e1c3 — actual same-host firmware observer and consumer

SOURCE RELEASED from accepted c2 exact BASE
0344133394b3096985c511b830b2ca34db2693ef on feature/lun-hotplug.
One fresh source writer; c2 author and reviewers are idle. Read accepted
 task-5e1c2-final-handoff.md for exact interfaces and evidence boundaries.

## Required result / read first

Read this brief, task-5e1c2-final-handoff.md, task-5e1c-decisions.md, complete
task-5e1c-firmware-profile.md and task-5e1c-boundary-preparation.md section2. Implement the real
finite provider/client/helper and its packaging/provenance producer, and consume
its fresh evidence in the actual PreparedGuest startup path before effects.
Pure validation or a test-injected ready result cannot close this unit.

Selected architecture is observer A alongside libvirt in its actual root/mount/
user namespace. First positive profile local_file_dac_v1 has exact source and
runtime bounds in the accepted profile report. Do not reopen broad observer
options, add a generic privileged service, change live hosts or disable security.
Existing inspected PVS Kolla sources remain read-only; integration artifacts
belong inside this independent clone.

## Finite actual producer

Provide a restricted Unix client/server protocol with exact versioned schema,
bounded message sizes/timeouts, peer credentials, fresh nonce and daemon/observer
incarnation. Requests carry protected operation/owner/revision/instance/domain/
topology/boot bindings, not caller-selected commands, PID/namespace targets or
arbitrary file paths. Derive resource roles from the checked actual domain and
trusted selected firmware descriptor. Return metadata/digests/access outcomes,
not secret file bytes. The Nova owner verifies current authority before/after
observation and before materialization/use; matching echoed input is not itself
authority. Reject replay/stale incarnation/nonce/session/path substitution.

The packaging contains a fixed pre-start supervised libvirt wrapper and observer
association, with pinned readable config, local-files NSS and relevant package/
binary/parser/default provenance. A live pidfile or later qemu.conf hash cannot
retroactively certify loaded configuration. Actual daemon starttime/boot/process/
namespace identity and successful driver initialization bind the manifest.
Configuration/NSS must remain pinned for the supported incarnation and rechecked;
mutation/restart invalidates readiness. No fabricated existing-process adoption.
No wrapper installation, service restart, namespace/mount change or credential
change is executed on this development machine.

Implement the profile's actual checks, not admin booleans: selected nonroot
numeric UID/GID and exact libvirt supplementary-group algorithm; qualified
absence of file-confining LSM/inherited-filter ambiguity; capabilities/exec
identity; source-qualified private /dev namespace equivalence for the exact
canonical regular files outside /dev/proc/sys/scratch; unchanged local-config/
descriptor selection. Unsupported/hidden evidence refuses with a concrete reason.
Keep normal libvirt namespace behavior. No recommendation to disable SELinux,
AppArmor, Landlock or other security to make the profile pass.

Fixed probe runs only for the validated roles under verified prospective QEMU
credentials/groups, with no DAC override. Use actual kernel-supported full-path
lookup and permission checks as specified in the profile, including ancestor
search/ACLs/readonly mounts and NVRAM append/immutable checks. Do not replace this
with root os.access, hand-written mode bits, a caller ready flag or an O_RDWR
probe/repair. Verify all identities before and after. Native helper/syscall
support/ABI must be explicit and unavailable support must refuse. No generic
shell/process/namespace API or unchecked path opening.

The provider may report only current qualified file-access eligibility. It does
not prove future open/lock/I/O, guest boot choice or native settlement. Later d/e
still accounts actual define/create/stop outcomes. Profile qualification cannot
replace fresh per-operation file/owner/incarnation observations.

## Actual supported branches and builder use

- BIOS with no external firmware files: real no-file branch, no invented loader.
- Stateless UEFI: exact current immutable loader/descriptor and required features;
  no fabricated NVRAM/template requirement when none applies.
- Stateful same-host UEFI: existing nonempty raw regular-file NVRAM, reset=false,
  exact accepted loader/template/format/features, owner/access and source binding.
  No copy/create/chown/relabel/overwrite in read-only preflight. Dynamic ownership
  can retain its existing value but future repair cannot establish readiness.

Hash immutable loader/template/descriptor bytes and bind their actual file and
configuration identity. Do not hash mutable NVRAM data or treat its normal
content-write mtime/ctime changes as immutable identity drift. Bind required
device/inode/mount/type/format/ownership/access properties. Respect source-profile
format restrictions; no unqualified network/block/backing-chain NVRAM expansion.

Actual c2 preparation checks readiness before the first VIF/share/storage/serial/
local-backend effect and rechecks before resource materialization/native use.
Its actual serialization consumes approved firmware subtree/format/template/SMM
data, not an unrelated cached loader selection or a matching pathname. Preserve
current accepted boot and firmware/origin; startup does not apply future policy.
Owner/resource/config drift refuses without automatic cleanup or repair.

If exact supported firmware representation is absent from existing config
classes, add the smallest concrete format-preservation extension with roundtrip
tests; do not silently drop fields or bypass the actual builder. c2's BIOS
positive and current existing-domain/target-staging/stop compatibility remain.
Same-host UEFI positive through the real provider/client/consumer with external
kernel/libvirt peers faked is required for source acceptance; source fake tests
remain explicitly different from real Linux/native qualification.

## Packaging, tests and report

Provide install/build/run integration artifacts for the selected libvirt-side
observer, fixed socket directory/ownership, supervisor/provenance inputs and
Nova client configuration. Disabled by default and unqualified deployments must
remain closed. No deployment or host-security modifications in this task.
Document actual dependencies and compilation/runtime checks that cannot be run
locally; do not claim a Linux helper compiled/executed from macOS syntax tests.
Do not install dependencies or retry previously denied Docker/network actions.

TDD with actual protocol/schema/client/provider/consumer control flow, fake only
external process/kernel/libvirt/filesystem peers. Positive BIOS/stateless/stateful
cases; missing/wrong inode/path/loader/config/namespace/UID/group/ACL/mount/LSM/
daemon/NSS/nonce/owner, unsupported format/syscall and mutable-NVRAM-content
controls. Assert no resource write/repair/privileged arbitrary command, no first
builder effect after refusal, immutable caller data and exact final serialization.
Exercise controlled helper exit/timeout and invalidate stale replies rather than
inventing observations. No trial VM or real native/host privilege action.

Use cached local tests, focused red/green then one affected cover, changed-path
checks and exact argv/env/exit/raw logs. No whole Nova suite, children, push/merge/
deploy. Write work checkpoint and full task-5e1c3-report.md with actual producer/
consumer wiring, exact profile/protocol/provenance, source manifest/commit,
commands/results/limitations and remaining d/e obligations. Local commit only
after source release. Independent full BASE..HEAD review required.
task-7-firmware-qualification.md remains a mandatory UNRUN runtime gate until
actual separately authorized qualification; whole-feature acceptance is not c3.

## Concrete c2 integration checks identified by root before release

Current PreparedGuest.check calls observe freshly and compares its result with
the sealed plan evidence. A real protocol must use fresh nonces on each round
trip, so do not compare transient nonce/time/request bytes as immutable resource
identity. Validate every new reply's nonce/incarnation/authority first, then
compare its finite qualified resource/config/principal projection to the sealed
plan. Do not reuse an initial response to avoid the fresh-observation requirement.
Mutable NVRAM content/normal timestamp changes likewise are not that projection.

The actual c2 positive has a MISSING domain. The observer must not require a
currently existing libvirt domain for every supported startup, or fabricate an
existing one from the prepared XML. Resolve the exact protected accepted source
boot/operation binding through a real finite authoritative producer. The Unix
request cannot gain file authority merely by echoing caller-supplied topology,
paths or their hashes. A narrowly scoped read-only conductor/OVO lookup under
the current operation/owner, using actual service authentication, is within this
task if needed; no generic data lookup or new arbitrary resource authorization.
Existing-domain versus absent-domain evidence must be explicit and tested.
Report the chosen actual producer/consumer chain and required deployment inputs;
no dependency installation, secret creation/exposure or host actions here.

## Execution at release

Use superpowers:test-driven-development and the existing isolated clone. Exact
command/env/cwd/exit recorder begins with FIRST new test; fake external socket/
process/kernel/libvirt peers explicitly. Do not repeat the historical accidental
real-bind test. Focused red/green then one affected cover, not whole Nova. Existing
macOS shims/sync-tpool and warnings must stay disclosed. Linux native helper
compilation/execution unavailable here is an explicit unrun check, not a fake
success. No dependency install, deployment, service restart, host namespace/
credential/security change, real native syscall/socket tests, push or merge.

Before source work, write a short work checkpoint of the concrete module/helper/
packaging and protected-input chain chosen within the fixed profile. Raise a
specific authority/build/representation conflict to root if it prevents the
required actual positive; continue independent work. Do not reopen the broad
observer selection or silently replace actual provider with stubs. Local source/
tests/packaging and local commit are authorized. No child agents.

Record exact syscall/build/protocol and module responsibilities in the full
report, with actual production call chain and positive source tests. Scope stays
c3 same-host firmware. The separately recorded initial-first-attach boot producer/
capability gate follows c3 before wholec acceptance; do not silently claim c3
closes that API chain or expand into d/e power publication. All feature flags
remain disabled by default.

## Root implementation clarifications during c3

Approved finite dedicated observer conductor lookup under actual current
operation/owner/instance/admitted host+node/cell writer. Verify observer's own
pinned daemon/host identity against protected fields; echoed host/hash is not
authority. Current operation revision can be fresh per request while normal
phase advances are excluded from immutable resource projection. Check before/
after observation; no DB transaction spans protocol/native peers and no conductor
call enters an unsettled native closure. Dedicated service credentials/config
are documented deployment inputs, not secrets to create/read/expose here.

Concrete source-cell seam identified during actual integration: ordinary
startup._admit previously persisted source_cell_uuid only for offloaded flows.
Persist the existing optional field for the actually verified startup/resume
file-firmware admission branch below; file-firmware lookup requires that
protected captured value. Preserve existing offloaded capture and BIOS/legacy
behavior. The later remote-path disposition supersedes the initial proposal to
capture on every context containing cell_uuid. Captured context UUID alone is not
proof of the actual serving DB. Bind fresh authoritative InstanceMapping and
HostMapping to the serving manager/engine, fresh mapping URL independently of
UUID-only CELL_CACHE, and actual writer bind. Existing exact source reference:
nova/db/main/lun_target.py _serving_cell/_cell_writer. Reuse a narrow suitable
proof or implement its fixed firmware equivalent; no fabricated target receipt,
generic rerouting or API reads inside the cell writer transaction. Never log
credential-bearing URLs. Actual SQL-disabled conductor positive, same-UUID
mapping change/wrong-serving-engine negatives and missing captured-cell refusal
must exercise the lookup. This makes the existing cell-writer obligation
concrete; it does not authorize a global startup/DB routing rewrite.

Actual remote admission clarification: RequestContext.to_dict/ConductorWire
does not carry cell_uuid. For startup/resume with protected file-firmware
topology, a finite read-only pre-admission probe may select fresh mapping and
actual serving-engine verification before the existing writer. Keep the original
manager, check its actual writer bind, and revalidate classification/basis under
the admission barrier so a changed topology/host cannot promote an unverified
branch to file-firmware authority. Capture cell from the verified mapping in
the existing request field. Independently repeat verification at firmware
lookup. The protocol may derive cell from the protected record when transport
omits context metadata. Require actual remote admission -> captured source cell
-> lookup positive without fixture-seeding source_cell_uuid, plus stale mapping/
engine/classification refusals. BIOS/no-files/legacy remain compatible; no generic
RequestContext wire or routing rewrite and no API reads inside writer TX.

Remote continuation clarification: serialized context also omits cell_uuid on
later startup calls. Do not weaken _locked's equality check to allow absent
context. Use a finite purpose-specific verified writer wrapper for the actual
startup/resume file-firmware journal methods reached by this chain: guest_inputs,
prepare_guest, check, connection, dispatch, confirm, unknown, finish and
firmware_inputs, with admission separately verified. Enumerate actual consumers
in the report. Only protected captured startup/resume file-firmware records
select this verification path; existing target wrappers and other action/
BIOS/legacy semantics stay. Verify mapping/manager before TX and bind plus
unchanged record/classification under barrier. No caller-authored cell proof,
generic phase/DB engine or global context serialization. Require complete
SQL-disabled remote UEFI phase progression from actual remote admission and
stale mapping/engine refusal with unchanged record, plus BIOS/target/stop
controls. Uncertain native effects must retain their durable DISPATCHED/UNKNOWN
state if later authority verification fails; no forced cleanup or completion.

Descriptor historical filename is not captured by prior machine.boot. Exact
unique current match over pinned descriptors using accepted loader/template/
formats/features/arch/machine is allowed as CURRENT qualified selection, not
historical descriptor identity proof. Ambiguous matching refuses. Builder consumes
its actual SMM requirement; existing-domain conflicting feature state refuses.
Missing-domain observations must remain explicit about available evidence.

Named source representation defect: current config.LibvirtConfigGuestFeatureSMM
uses root='smm' then appends another <smm state='on'> child. Driver uses it for a
requires-smm firmware. Root verified official primary XML docs on2026-11-15:
https://libvirt.org/formatdomain.html#hypervisor-features (smm example and entry)
show one <smm state='on'> with optional tseg child. Narrow serializer correction
and meaningful actual guest/roundtrip test plus affected ordinary control are
authorized if author confirms. No broad config rewrite, workaround by cached
loader selection, TSEG guessing or native action. Preserve source/runtime limits.

Root primary version check2026-11-15: libvirt v10.0.0 domain_conf.c
virDomainLoaderDefParseXMLNvram handles template and format but not templateFormat;
the matching domaincommon.rng also lacks templateFormat. Official
https://libvirt.org/formatdomain.html#bios-bootloader documents templateFormat
since10.10.0. Loader/NVRAM format themselves exist since9.2 and in v10.0 source.
Therefore the selected10.0 native profile must refuse an explicit templateFormat
instead of certifying an attribute this daemon cannot preserve. Its normal raw
template positive derives format from the pinned descriptor and omits that XML
attribute. Generic config serialization may still preserve supported vocabulary
for other consumers; it is not qualification of newer libvirt here. Add the
targeted profile-version negative and report exact supported XML. No implicit
attribute stripping, runtime profile upgrade or native version claim.

Named retained-domain consumer gap in current source: startup.prepare_resume
returns immediately when validate_existing finds a retained domain;
materialize_resume calls restore_connections and driver_resume then invokes
createWithFlags for an inactive domain, bypassing the PreparedGuest firmware
observer. A standalone observer existing-domain test cannot establish actual
use qualification. Wire finite retained-inactive firmware observation under
actual protected guest_inputs/owner before VIF/share/connect effects, and fresh
stable revalidation before native resume dispatch. No fake absent domain or
invented PreparedGuest, no conductor inside unsettled native closure. A narrow
private evidence carrier is allowed; it supplies no independent effect rights.
Preserve already-running observation-only semantics. Require actual driver_resume
retained-inactive UEFI positive and permission/config-drift refusals before
VIF/connect/create, plus retained BIOS controls. This is part of the same c3
actual-before-use firmware requirement, not a later power-unit waiver.
