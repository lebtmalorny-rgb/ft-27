# Task5e1c2 — one prepared guest and actual startup materialization

SOURCE RELEASED after accepted c1. Exact BASE
32301989bb10fecb2c4fd1bded2bc4c8d186c570 on feature/lun-hotplug.
One fresh source writer; all prior authors/reviewers are idle.

## Read first / required result

Read this brief, task-5e1c1-final-handoff.md, task-5e1b-final-handoff.md,
task-5e1c-decisions.md (including actual c2 authority), and complete
task-5e1c2-materialization-preparation.md. Earlier c-boundary report section1 is
the concrete pure-builder inventory. Do not repeat predecessor whole audits.

Implement one effects-free full guest assembly and real fixed startup/resume
materialization on the same object. Full frontend compatibility must precede
VIF plug/share mounts, volume connection, local imagebackend constructors or
disk.info writes, and serial allocation. No second whole guest assembly, no
placeholder exposed as executable XML. Actual missing-domain startup positive
is required; a pure class with no production consumer cannot close this unit.

## Fixed preparation and authority

PreparedGuest is a finite private local object: copied assembly inputs, one
guest, volume/localdisk/serial slots, source/topology/input binding, current boot
or explicitly authorized c1 transition, firmware-evidence slot, finite clone
outputs. It grants no power/phase authority and has no arbitrary callback/values
registry or public wire constructor. Validate through private frontend XML;
ordinary XML serialization refuses until complete materialization/validation.

Clone nested vCPU model, disk mapping, relevant metadata/default fields before
assembly. Consume protected raw NUMA with pure current-schema reconstruction;
cloning an Instance is not permission to invoke legacy lazy migration writes.
Retain only exact finite outputs: vcpu_model, default_ephemeral_device,
default_swap_device, machine-type metadata, mapping units and confirmed volume
info. Apply them in memory to the real owned Instance/operation BDI only after
confirmed materialization and current check. No arbitrary instance.save or
fabricated separate metadata owner. d/e owns any required fixed DB publication.

Startup inputs and one sealed guest plan are purpose-specific OVO/DB methods
under actual existing startup owner/Instance barrier. Capture finite local BDM/
image/flavor/default/boot identity in addition to existing current connection
bindings. Validate all DB relationships and local configuration capabilities
before first effect; a supplied digest/ready boolean is not evidence. Reject a
different second plan or plan/action/owner/revision substitution.

Add exactly the materialization phase families needed by the sealed plan:
guest_disk:<slot>, guest_serial:<slot>. Keep connect:<bdm_uuid> and its current
attachment/CI/provenance/WWID semantics. Every planned slot is typed, finite and
derived from admitted instance/config, not an arbitrary file/port request.
Use existing NativeControl/Invocation accounting, purpose-specific dispatch/
confirm/unknown and joined-worker semantics. Owner/conductor calls stay outside
native closures. No transaction across filesystem/allocator/libvirt peers.

guest_disk executes one actual selected backend constructor plus libvirt_info,
including existing disk.info behavior, then returns exact typed slot/backend/
resource/frontend identity. It does not grant image creation/download/resize.
Preparation must extract a constructor-free read-only format/backend projection:
Flat can be raw or qcow2, so the class name is not format evidence. Validate
cached and uncached formats and RBD config-drive Flat fallback as a finite
supported choice; do not run constructors as preflight. Compare constructed
output again, preserving frontend address/order/IOMMU and backend identity.

guest_serial reserves one endpoint with actual serial allocator, confirmed slot,
listen host/range and allocator-process incarnation. The result is a process-
local reservation, not a held socket or guarantee QEMU can bind. Construct full
saved console target/class/model/address before allocating endpoints. Existing
domain shortcut must not omit frontend nodes or imply reservation ownership.
No arbitrary endpoint release/retry/automatic cleanup on uncertainty; a new
process cannot replay or consume an old process-local reservation as current.

Replace only resolved fields/slots on the same guest and revalidate complete
frontend/config before returning ready XML. Resume dispatch requires all plan
slots confirmed and current plan/object identity; finish requires confirmed real
resume when materialization was used. Known materialization is not power success
or applied-policy publication. Failure after entering a constructor/allocation
is accounted uncertainty, not a no-effect preflight failure.

## Actual production callers and compatibility

Wire all existing missing-domain startup chains described in the preparation:
initialize -> _resume, resume -> _resume, and direct driver_resume fallback.
Restructure their current early VIF/share operations so pure complete preflight
runs first. Preserve existing-domain validate/restore behavior, no-resume cases
and unmanaged legacy semantics; startup admission alone cannot justify creating
a domain. Actual _create_guest stays under resume invocation, not disk phase.

Managed _get_guest_config may be a thin prepare+materialize compatibility wrapper
only for an actually capable admitted session. Reject an incapable whole plan
before its first otherwise-valid connect. isinstance(Session) alone is not
authority. TargetSession retains existing target volume staging/PreparedVolumes;
complete target guest belongs5e3/f/g/h. LocalPowerSession remains stop-only until
d/e supplies real input/plan/grants and terminal writes. No fake startup admission.

Startup restores accepted current boot without consuming pending future PVS
policy or changing its anchor. Shared builder may accept a c1 BootTransition
only under the later actual admitted local-power plan; do not forge its snapshot.
Preserve c1 anchor through topology-only operations. d/e applies and publishes
desired boot with real lifecycle success. Schema1 is not assumed BIOS.

Provide the concrete observer-consumption seam for c3: BIOS no-file is a real
positive now; file-based UEFI requires actual qualified evidence before effects.
c3 must supply that real producer before wholec acceptance. Matching origin,
Nova/root access or an injected success boolean is not readiness; permanent
all-UEFI refusal cannot close wholec. No provider packaging in this c2 unit.

## Verification/report

TDD with real startup/OVO/DB/conductor and actual driver builder/materializer,
fake only external filesystem/libvirt/allocator peers. Cover late invalid
frontend with zero effects and unchanged caller inputs; localroot+serial+LUN
positive one assembly/one constructor/one allocation; slot-by-slot partial
failure and no replay; wrong action/owner/config/plan before first connect;
Flat raw/qcow2 cached/uncached disk.info and config-drive choice; existing-domain
startup, no-resume and actual target staging positives; stop cannot borrow phases.
Test clone outputs are in-memory until exact real writer publishes them, and
pending boot policy is not applied by startup. Preserve ordinary encrypted/NFS/
RBD/CDROM frontend semantics and accepted current WWID/provenance checks.

Use cached Python3.11/run-unit.py, focused red/green then one affected covering
selection, changed-path E/F/W/compile/diff. No whole Nova, installs, native host/
cloud/power/security actions, children, push/merge/deploy. Preserve raw commands,
failures/corrections/warnings and native limitations. Record work checkpoint and
full task-5e1c2-report.md with exact interfaces/versions/body matrix/evidence/
manifest/commit, plus explicit d/e and c3 dependencies. Local commit authorized
only upon release; independent full BASE..HEAD review required.
