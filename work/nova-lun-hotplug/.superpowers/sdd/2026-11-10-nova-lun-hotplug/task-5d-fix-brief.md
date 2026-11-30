# Task5d I1 correction — complete protected boot/firmware state

Source release to existing sole author lun_adoption_executor from exact
1c3cd50a62e62c05a92882af29dd296cd96c4b48. Full5d base remains686b8a4.
Read complete task-5d-review.md and original task-5d-brief.md. Root read the full
review: one Important I1; no Critical. Other task-scoped contracts reviewed as
implemented. Known dependency/fixture warnings M1 remain explicitly classified;
do not install/upgrade dependencies or suppress warning policy to hide them.

## Defect and required outcome

The reviewer ran one actual pure-code probe: live OSboot=hd / persistent
OSboot=network is accepted, native digest unchanged, restore keeps the drift.
_snapshot saves only os/type plus devices; loader/NVRAM and per-device boot
state are also not represented completely. Fix the representation AND real
consumers, not only one preview comparison or mock-return test.

Add an explicit versioned canonical protected boot/firmware descriptor to the
new adopted topology contract. Bind it to complete inventory evidence/digest,
validate live/persistent scope consistency with only deliberately qualified
runtime differences, and preserve it or reject unexplained drift in actual
restore/regeneration/target consumers before connections/domain use. Preserve
old schema semantics/strict managed identity; do not reinterpret old schema1
records as if missing boot fields were freshly observed. Unaccepted schema2 can
be completed here before release; no gratuitous wire/version bump unless its
actual object/receiver contract requires one.

Cover OS boot device order, supported firmware/loader attributes, supported
NVRAM identity/configuration and per-device boot order tied to protected stable
frontend/BDM identities. Supported BIOS and ordinary UEFI loader/file-NVRAM
positives are required; do not replace implementation with a blanket UEFI ban.
Unsupported forms may explicitly refuse before eligibility instead of silently
ignoring them. Firmware/NVRAM paths remain internal, never public API/CLI/errors.
No write/repair to native XML, firmware or NVRAM during preview/accept. Mutable
NVRAM contents are not an immutable configuration digest; capture identity and
configuration, not a frozen guest-variable file content. Preserve or refuse
unexplained path/config drift; never assume a source host path is valid on a
new host or silently invent relocation evidence. Actual later migration/source
file producers must supply qualified relocation/ownership when needed.

Retain complete device/controller/boot state without allocating new addresses or
performing a second whole-guest build. Tests must reach actual shared
restore/get_guest_config/target seams where changed, including correct nondefault
boot preservation and zero connection/use on rejected incompatible descriptors.
The saved descriptor must survive publication, OVO serialization and new-attach
flagoff restoration. A later producer cannot excuse failure to save accepted
current boot state now.

## Existing PVS future boot policy boundary

Root bounded source check: nova.compute.pvs_contract explicitly states that
local boot policy never describes current guest XML. pvs_mutation.replace_boot
uses the real boot_order_replace local receipt and InstanceBootDeviceList;
nova.db.main.pvs_mutation writes those future policy rows without native effects.
LibvirtDriver._apply_instance_boot_order later maps device identities from BDI,
sets per-device boot orders and clears guest.os_boot_dev when applied.

Do not treat desired InstanceBootDevice rows or BDM.boot_index alone as proof of
current native boot order, or repurpose that existing local policy action as a
current-domain XML write. Capture actual current boot and preserve the qualified
future-policy contract. If applying an explicitly requested future policy in a
later lifecycle/startup producer needs a separate typed overlay/transition,
identify the exact5e handoff rather than waiving current-boot validation or
permanently banning the supported boot-policy API. In particular, native
per-device order can differ from BDM.boot_index under this existing policy;
validate protected device association and actual boot semantics, not naive
numeric equality. Raise only a concrete unresolved representation/integration
choice to root; no new user mechanism question is needed.

## Focused TDD, final proof and report

Reproduce I1 with focused actual functions, not only a mocked candidate. Add
positive/negative OSboot/loader/NVRAM and per-device cases, digest sensitivity
and semantic normalization where supported, real restore/regeneration controls,
old schema/wire and no-public-path-leak checks. Main covering areas:
- nova/tests/unit/virt/libvirt/test_lun_topology.py
- nova/tests/unit/virt/libvirt/test_lun_hotplug.py
- changed actual builder/startup/target selectors
- adoption API/compute/DB/OVO tests whose saved candidate shape changes.
Use existing runner/cached dependencies, sync-tpool only selected fake-libvirt.
Run focused corrections then one appropriate affected fix matrix; do not repeat
entire438/525 by default. No native/firmware/sysfs execution, cloud, power,
dependencies, children, push/merge/deployment or activation.

Append full I1 correction report to task-5d-report.md with exact new descriptor
fields/schema/versions/consumer matrix, real RED/GREEN/final commands/raw outputs,
all failures/warnings, downstream boot-policy/firmware resource handoff and
qualification limits. Keep task-5d-work.md current. Check changed-path E/F/W,
cached interpreter compile and fix/full diff; local commit authorized. Root
verifies evidence then same independent reviewer reads full correction package.
No5d acceptance/5e release until I1 closure and cross-task dispositions.

## Boot resources and target preparation ordering — root decision

The proposed versioned schema2 machine.boot descriptor is accepted as the
implementation direction. Read-only target compatibility and boot-resource
readiness are separate stages. Do not redefine all UEFI as incompatible.
Same-host supported UEFI restoration needs a real positive; missing destination
resource provenance is a specific held stage, not a permanent UEFI ban.

Qualification must not require a file-preparation effect that itself can run
only after qualification and target ownership. Validate supported boot/firmware
compatibility read-only first, then gate actual target guest/config use on a
protected boot-resource binding. No source-path copying, path equality as
ownership proof, or bare readiness boolean. If current5c has no readiness slot,
name the exact held stage and concrete required extension for5e/f/g/h, including
descriptor/hash/resource fields and the consuming condition. Interim refusal
is a pending producer integration, not completed migration support. Keep this
bounded to existing lifecycle and resource ownership; no generic boot engine.
