# Bounded absent-CPU producer source note — libvirt 10.0.0

Root source audit, 2026-11-16. No native call was executed.

- [qemu_driver.c](https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_driver.c), qemuConnectDomainXMLToNative5747–5801: unregistered object, parse INACTIVE|ABI_UPDATE, PRETEND preparation and command string. No command execution.
- [qemu_process.c](https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_process.c), Init5216+, PrepareDomain6101+, Pretend7669+: PRETEND bypasses domain ID/state/start hook and label/NUMA placement. Preparation still traverses storage, hostdev, network, secrets, firmware and external-device handlers, so a full guest XML is forbidden for this producer. Monitor preparation2878 only builds an in-memory path.
- [qemu_domain.c](https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_domain.c), SetPrivatePaths1638 builds strings; MasterKeyCreate614 generates memory-only random bytes (despite its stale comment describing file storage); private destructor1755 frees that key, not file removal.
- [qemu_extdevice.c](https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_extdevice.c), PrepareDomain87 traverses TPM/video/filesystem device lists.
- [qemu_firmware.c](https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_firmware.c), FillDomain1661 returns early when there is no automatic firmware selection and no loader.

## Released finite route

Construct a NEW minimal query XML from the selected exact emulator/architecture/
canonical machine/virt-type tuple and minimal required memory/vCPU values. Never
copy the actual guest definition into this query. No storage, NICs, hostdevs,
filesystem shares, video/graphics/audio, TPM, secret references, firmware/loader/
NVRAM, launch security, NUMA/hugepages/memory backing, qemu namespaces/custom
commands/environment or other external devices. Fixed operation-derived query
name/UUID avoids collision with an existing domain. Validate the entire allowed
input shape before calling domainXMLToNative('qemu-argv', xml, 0).

The output is not executable authority. Never execute, log, persist or send its
command string over the application RPC/journal. Parse only the unambiguous
CPU default model and explicitly qualified CPU properties into typed evidence,
bound to the exact input/capability tuple. Missing/duplicate CPU arguments,
unknown properties or ambiguous syntax refuse rather than guessing. Do not
silently discard CPU properties or replace requested topology/NUMA/cache/
maxphysaddr/features. Preserve explicit requests and existing canonical-source
retention path; use this producer only for genuinely unresolved default CPU.

Qualification is bounded to audited source/native profile. Capability lookup
may refresh libvirt internal capabilities; this audit does not claim a universal
side-effect-free API for arbitrary input/version. No guest definition, guest
start, storage/network/host-device setup, label change or external helper start
is authorized by the minimal query. Native profile and actual returned command
shape remain UNRUN gates. Tests must use exact external fake libvirt leaf, actual
producer/parser and complete target consumer, including input injection and
capability/default-model drift.
