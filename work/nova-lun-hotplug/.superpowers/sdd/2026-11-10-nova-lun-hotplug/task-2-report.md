# Task 2 implementation report

Status: implemented and self-reviewed; independent root review pending.
Commit: `9230ca6` (Add durable libvirt LUN topology planning and regeneration).

## Delivered

- Pure `plan(live_xml, persistent_xml, topology, volume_id, bdm_uuid)` returns a copied topology and allocation. It checks machine/UUID, semantic live/inactive topology, preserved device identities/addresses, all managed controllers and existing allocations. Retains a managed controller or reserves a dedicated virtio-scsi controller using free conventional PCI slots or an empty hotpluggable Q35 root port. Occupancy includes root/CD-ROM, NIC, video, RNG, balloon, normal controllers and recognized USB/serial addresses. Units are bounded to the supported 256-device frontend.
- `apply_config(devices, topology, bdms)` validates volume/BDM identity and restores all four SCSI fields, controller aliases and PCI addresses, including empty controllers. `restore_xml(xml, topology)` restores durable frontend addresses and rejects missing/incompatible devices or collisions. Disk aliases use `make_libvirt_device_alias`; new controller aliases are `ua-<uuid>`.
- `ManagedGuest(topology)` restores topology on every serialization. `_get_guest_config` reads `InstanceLunTopology`; catches only named NotFound. For managed guests it builds once with frontend-only `DeferredVolume` objects, applies topology, assembles all other devices, and serializes for preflight before any volume connection/backend get_config/BDM save. It then connects/configures each BDM once, replaces every placeholder, preserves boot order, restored address, backend cache and IOMMU, reapplies/validates final topology and refuses to return a placeholder. Consoles are assembled once. Unmanaged construction retains its original connection/save ordering.
- Existing device topology is kept in `preserved_devices`. Safe PCI and USB controller descriptors are nested inside `machine.pci_controllers` and `machine.usb_controllers` so the existing DB JSON fields persist them. No top-level descriptor field or backend path is required.
- Semantic identity ignores generated libvirt aliases, runtime interface tap names and auto video memory defaults. Stable user aliases and addresses survive regeneration. Known implicit IDE/SATA/virtio-serial controllers and USB autodetect results are restored. Q35 ICH9 EHCI + three UHCI companions share index but are distinguished by model; exact master relationships, PCI functions and multifunction attributes are preserved when replacing Nova's single autodetect placeholder.
- `release_allocation(topology, volume_id)` is pure and idempotent: removes that allocation and matching preserved disk descriptor while retaining all controllers and other addresses. Task 3 may persist its result only after confirmed native disk absence and attachment cleanup. Task 5 ordinary disk/NIC mutations must likewise maintain preserved descriptors under the shared lifecycle guard. This helper never authorizes physical cleanup.
- #2127196 regression: LUN XML suppresses serial and blockio; ordinary disks retain both. Explicit `disk_info['scsi_address']` works even without the legacy `unit` key; legacy controller-zero behavior is preserved when absent.

## Verification

Final fresh command (exit 0):

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py $(cat .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-2-driver-selection.txt) nova.tests.unit.virt.libvirt.test_config nova.tests.unit.virt.libvirt.volume.test_volume nova.tests.unit.virt.libvirt.test_lun_topology
```

**415/415 passed:** 129 selected driver tests, entire config module 234, entire base-volume module 17, topology module 35. Final log copied to `task-2-final-focused.log`; original `/tmp/lun-task2-final-focused.log`. Standard/Q35 guest, managed missing NIC/incompatible saved disk (zero connects/config/save), compatible LUN (exactly one connect/config/save), final disk source/address/boot/cache, one console assembly, empty controller retention and image metadata preservation are covered.

Earlier broad AST selection produced two loader errors for method names replaced by DDT; corrected selection uses the generated names and passes. Two existing socket-dependent tests remain unverified in this sandbox:

- `test_get_guest_config_serial_console_through_flavor`
- `test_get_guest_config_serial_console_image_and_flavor`

Both fail with `SocketPortRangeExhaustedException` after localhost bind returns EPERM across configured ports. `/tmp/lun-task2-driver-regression.log` retains evidence; no serial production fix or claim of successful bind was added. These two are excluded from the final selected run.

`git diff --check` passed. Cached existing flake8 E/F/W checks passed for new files and added/changed lines using repository whitespace ignores. Full-file checks expose only a pre-existing long line in driver boot-order code. No dependency installation or production environment adaptation was performed. Full tox/project suite and complete hacking plugin validation were not run; validation is scoped to affected modules/selections.

RED evidence preserved: prior `/tmp/lun-task2-{planner,controller,apply,missing,port,restore,safety,semantic}-red.log`; resumed missing behavior regressions `/tmp/lun-task2-{resume,address,driver,normal,release,space,runtime,portsemantic,implicit,usbgroup}-red.log`. Corrected fixture errors preceded meaningful RED runs; final GREEN evidence above.

## Limits and cross-task contracts

- Local macOS unit runner has import-only Linux capability/VSBD shims. Explicit synchronous tpool mode bypasses forbidden eventlet localhost sockets only for fake I/O. No scheduling/asynchronous libvirt, Linux, QEMU, guest, FC/iSCSI, SAN or HA acceptance proof.
- Conservative support: KVM x86_64 explicit pc-i440fx-/pc-q35- machine names; known direct PCI/drive/USB/ISA/virtio-serial addresses and stable recognized identities. Unknown addressed devices (including passthrough), unknown address classes, ambiguous duplicate devices or unsupported USB groups are rejected. Only the known complete four-member ICH9 companion group is accepted for shared USB index. No arbitrary USB grouping support is claimed.
- Existing unmanaged controllers are not opportunistically adopted; planner creates a dedicated controller. No power actions, autostart, controller hot-unplug or host storage effects are added here.
- Planner, release helper and restoration are frontend operations. Coordinator journal dispatch/fencing/cleanup, admission/lifecycle guards and migration target qualification belong to subsequent tasks.
- Libvirt companion-controller and shared-index semantics verified against the primary documentation: https://libvirt.org/formatdomain.html#controllers . The documentation describes matching index, master startport and distinct PCI functions; no hardware acceptance is inferred.


## Review fix round 1 — allocation identity and PCI semantics

Review: `task-2-review.md`, Important findings 1 and 2. Both reproduced and addressed; independent re-review pending. Fix commit: `0211bbd` (Reject managed LUN identity and PCI multifunction drift).

Changed only `nova/virt/libvirt/lun_topology.py` and `nova/tests/unit/virt/libvirt/test_lun_topology.py`.

1. Existing allocations now require the matched device to remain `device="lun"`, target bus `scsi`, and its controller index to name a managed topology controller, as well as matching alias and the full numeric SCSI tuple. Regressions use the topology returned by the initial plan; they do not add a preserved descriptor for the newly attached disk. Thus protection works immediately after first attachment.
2. Numeric `_address` coordinates remain the occupancy key. New `_semantic_address` equality retains PCI `multifunction`, normalizes omitted multifunction to the documented `off` default, and rejects unsupported attributes/child extensions instead of silently dropping them. Ordinary device equality, saved PCI/USB controller descriptor equality, and newly materialized managed controller comparison all use semantic addresses. A dedicated managed controller must match its planned default multifunction state. Occupancy still treats equal numeric BDFs as one slot regardless of differing multifunction flags.

Added 11 focused topology regressions: device/bus/controller drift after the initial plan, multifunction mismatch on ordinary devices and controller descriptors, compatible omitted/off defaults for both, unsupported attribute/extension rejection, managed-controller default drift, and unchanged duplicate-BDF occupancy detection. PCI default source: [libvirt device-address documentation](https://libvirt.org/formatdomain.html#device-addresses), verified 2026-11-11. No new runtime or hardware acceptance claim.

Meaningful RED evidence:

- `task-2-fix1-red.log`: topology module 44 tests, **7 expected assertion failures** for missing protections (remaining existing/default-equivalence tests passed), process exit 1. Command: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.virt.libvirt.test_lun_topology`.
- `task-2-fix1-controller-red.log`: newly materialized managed-controller multifunction drift regression, **1 expected assertion failure**, process exit 1. At RED time its name was `test_new_managed_controller_multifunction_matches_planned_default`; shortened afterward to `test_new_controller_multifunction_matches_planned_default` for style.

Final fresh GREEN (process exit 0):

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py $(cat .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-2-driver-selection.txt) nova.tests.unit.virt.libvirt.test_config nova.tests.unit.virt.libvirt.volume.test_volume nova.tests.unit.virt.libvirt.test_lun_topology
```

`task-2-fix1-focused-green.log`: **426/426 passed**, comprising 129 selected driver, 234 config, 17 volume and 46 topology tests. No unrelated broader suite was run for this fix round.

The reviewer's original independent probes also pass unchanged:

```sh
PYTHONPATH=/tmp PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py task2_review_probe
```

`task-2-fix1-review-probes.log`: **2/2 passed**, process exit 0. All source logs remain under `/tmp/lun-task2-fix1-*.log` and copies accompany this report.

`git diff --check` passed. Cached flake8 E/F/W checks for both entire changed files passed (repository whitespace ignores; command below), output `task-2-fix1-style.log` is empty. No dependency installation, native I/O or serial-console changes. Earlier sandbox socket, synchronous tpool, macOS shims and Linux/QEMU/SAN qualification limits continue to apply.

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/virt/libvirt/lun_topology.py nova/tests/unit/virt/libvirt/test_lun_topology.py
```


### Correction to review-fix style verification

The preceding claim that `task-2-fix1-style.log` was empty/passing was incorrect: that preserved log contains E501 for the 80-character line in `test_lun_topology.py:452`. The earlier shell command ended with `git diff --check`, so its overall exit 0 did not establish flake8 success. The failed style log remains unchanged as evidence.

Wrapped the assignment across two lines without behavioral changes. Re-ran the exact cached flake8 E/F/W command above as the final shell command, capturing its own exit status: **exit 0**. New `/tmp/lun-task2-fix1-style-green.log` and accompanying `task-2-fix1-style-green.log` are verified empty. Whitespace-fix commit: `67fe26c`. No behavior-test rerun was needed for this line wrap; the previously recorded 426/426 and 2/2 behavior results remain unchanged.


## Canonical machine alias integration fix

New integration gap from the final `integration-notes.md` entry, on base `1c960b4`: ordinary x86 metadata often omits a machine type or stores `pc`/`q35`, whereas libvirt assigns a canonical version and the durable topology intentionally requires exact equality. Managed regeneration previously emitted the alias and failed that equality gate. Fix commit: `dd45f57` (Pin managed LUN guest regeneration to its canonical machine).

Changed only `nova/virt/libvirt/driver.py` and `nova/tests/unit/virt/libvirt/test_driver.py`.

Managed generation now validates explicit image machine requests against the durable canonical type. Exact canonical types and matching known family aliases (`pc` for `pc-i440fx-*`, `q35` for `pc-q35-*`) are accepted. Explicit different versions, incompatible families and unknown aliases reject with `LunHotplugConflict` before connecting volumes. An absent image property uses the durable canonical value directly, so a changed target-host default cannot silently select a new machine version or family. A deep copy of image metadata receives the canonical property; caller image metadata and instance system metadata remain unchanged. The existing `_configure_guest_by_virt_type` host-capability check therefore validates the actual saved canonical type before volume storage construction/connections. Unsupported saved versions fail with `InvalidMachineType`; the pure XML equality check is unchanged.

Narrow backend consistency extension requested by root: `_get_volume_config(self, instance, connection_info, disk_info, image_meta=None)` accepts the same copied/pinned image metadata used for full guest preflight. Managed deferred replacement passes that override, preventing its later SEV/machine constraint evaluation from consulting a different target-host default after connecting. Existing callers omitting it retain `instance.image_meta` behavior. Task 3b may pass its preflight-validated pinned metadata through this optional argument. No broader SEV architecture change was made.

Coverage includes default/pc/q35 alias generation, Q35 with no explicit image machine despite the ordinary pc host default, changed target default version, explicit version/family rejection, unsupported saved target version with zero connect/backend-config/BDM-save calls, canonical XML and unchanged metadata. The Q35 fixture materializes a retained root port to model the already assigned domain topology rather than relying on the current configured port count. The backend test uses the real SEV/machine constraint: pinned Q35 metadata enables virtio IOMMU, while the unchanged legacy instance metadata with default pc still fails its original machine constraint. Managed tests also verify that the backend receives a distinct copied metadata object containing the saved canonical type.

Meaningful RED/GREEN evidence (copies accompany this report; originals `/tmp/lun-task2-machine-*.log`):

- `task-2-machine-red.log`: 8 machine tests, process exit 1; five missing-behavior errors were canonical topology conflicts for supported pc/default/q35 aliases, a changed target default and unsupported saved target. Existing explicit family/version rejection cases passed. Corrected the synthetic Q35 fixture before recording this meaningful RED run.
- `task-2-machine-green.log`: corresponding initial 8 cases passed, process exit 0.
- `task-2-machine-sev-red.log`: managed caller failed the pinned-metadata propagation assertion and direct backend test failed with the missing optional `image_meta` argument (1 failure/1 error, exit 1).
- `task-2-machine-sev-green.log`: both corresponding tests passed, process exit 0.

Final fresh affected-regression command, process exit 0:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py $(cat .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-2-machine-driver-selection.txt) nova.tests.unit.virt.libvirt.test_lun_topology
```

`task-2-machine-regression-green.log`: **187/187 passed**, comprising 141 selected driver tests (the previous 129, nine machine cases, one pinned-SEV backend case and two legacy volume configuration cases) and all 46 topology tests. No unrelated broad suite was run. Test environment and earlier serial socket/macOS/synchronous-tpool/Linux/QEMU/SAN limitations continue to apply.

`git diff --check` passed. The cached E/F/W command on both complete changed files returned exit 1 with exactly one **unchanged baseline** E501 in driver boot-order code (`task-2-machine-style-final-raw.log`, current line 6222); it is not claimed as a full-file style pass. A separate check matched style findings against the actual added/changed diff lines and returned exit 0 with no introduced findings (`task-2-machine-style-changed-green.log`). The earlier raw style log with two new long lines is retained as `task-2-machine-style.log`; those lines were wrapped before final validation.

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/virt/libvirt/driver.py nova/tests/unit/virt/libvirt/test_driver.py
```
