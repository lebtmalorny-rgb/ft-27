# Task5e1c3 independent bounded review

## Spec Compliance

- ❌ **Issues found.** The actual c3 producer/client and both startup consumers are implemented, but c3 cannot be accepted yet: the general XML parser now rejects valid non-profile SMM configurations (I1), root-side resource inspection opens an unchecked object before proving its type (I2), and required running-code provenance is incomplete (I3, I4). These are defects in this task, not requests to implement c4 or d/e.
- Scope: BASE `0344133394b3096985c511b830b2ca34db2693ef` through HEAD `f5475f41769c4210d50b82d7705dff26c1f79104`, one commit, 43 paths. Read the entire supplied 5,115-line / 300,627-byte original-range review package sequentially. No diff section was accepted from truncated output. Requirements, root clarifications, c2 handoff, decisions, complete selected firmware profile, relevant boundary section and full author report were read.
- ⚠ **Not whole-branch acceptance.** Initial-first-attach boot/capability and failed-placeholder work remains c4; actual requested power/native settlement and terminal boot/anchor publication remain d/e. Same-cell lifecycle beyond these startup paths, destination/migration qualification, cross-cell rejection, recovery and HA remain their later owners. This diff does not establish those requirements.

## Strengths

- The Unix request is finite and contains no caller paths, commands, PID or namespace targets. Framing has a byte limit and receive deadline, duplicate keys are rejected, numeric peer credentials are checked before protected lookup, and fresh nonce/PID/incarnation verification precedes stable projection: `nova/virt/libvirt/firmware_protocol.py:34-117`, `firmware_transport.py:22-58`.
- The protected producer is real OVO/DB code, not echoed request authority. Fresh InstanceMapping/HostMapping and actual serving URL/engine checks precede the writer, and the exact writer bind is checked inside it: `nova/db/main/firmware.py:20-71`. The finite continuation wrapper is restricted by captured action/topology and compares the record again: `firmware.py:95-124`. The reused strict owner/current-operation/storage/guest-input barrier is unchanged in purpose: `nova/db/main/startup.py:215-249`.
- Actual missing-domain and retained-inactive consumers are present. PreparedGuest uses approved firmware fields and final XML checks; the retained carrier captures guest inputs and rechecks outside the native closure, while the closure only validates the bound carrier: `nova/virt/libvirt/lun_firmware.py:140-241`, `nova/compute/lun_startup.py:115-119,496-529,557-569`, `nova/virt/libvirt/driver.py:7595-7600`, `nova/compute/guest_plan.py:224`. The tests exercise SQL-disabled ConductorWire, real provider/client/builder control flow and retained pre-dispatch drift, rather than injecting a ready reply: `nova/tests/unit/virt/libvirt/test_lun_firmware_startup.py:325-351`.
- Mutable NVRAM size and normal timestamps are excluded from immutable identity, but ownership/access/inode/mount and nonempty checks remain; immutable resources are hashed. Stateless roles omit NVRAM/template. The selected libvirt 10.0 profile refuses newer `templateFormat`: `nova/virt/libvirt/firmware_host.py:156-160`, `firmware_observer.py:24-49,209-247`.
- The fixed C helper actually drops IDs/groups/capabilities before full-path lookup, uses `openat2`/`statx`/`statmount`/`faccessat2`, has no shell or general process service, and does not use a root DAC result as permission proof: `tools/lun-firmware-observer/probe.c:54-105,131-205`. This is source inspection, not compilation or execution proof.
- The author distinguishes fake-peer source evidence from Linux qualification, retains failed runs and cover corrections, and keeps the feature disabled by default: `nova/conf/libvirt.py:44-47`, `validation/task-5e1c3/results-table.md:73-85`, `task-5e1c3-report.md:293-331`.

## Issues

### Critical (Must Fix)

None established within the bounded c3 review.

### Important (Should Fix)

#### I1 — Profile-only SMM refusal leaks into the general guest XML parser

**Location:** `nova/virt/libvirt/config.py:3411-3415`; affected existing callers `nova/virt/libvirt/guest.py:361-368,438-443`.

`LibvirtConfigGuest.parse_dom` now raises unless every SMM element is exactly an empty `<smm state="on"/>`. Valid ordinary configurations such as `<smm state="off"/>`, omitted state, or SMM with a TSEG child therefore fail even when no managed topology or firmware observer is enabled. The tagged libvirt 10.0 schema permits these forms: [domaincommon.rng, SMM grammar](https://github.com/libvirt/libvirt/blob/v10.0.0/src/conf/schemas/domaincommon.rng#L6595-L6606).

This is an actual compatibility regression: `Guest.get_config()` now raises on those domains, and `Guest.get_all_devices()` catches that parser error and returns an empty device list. The c3 restriction on custom SMM/TSEG is appropriate in the qualified provider; it is not authority to break unrelated domain inspection globally.

**Smallest fix:** keep the narrow profile refusal in `firmware_observer._domain`/the managed validator; make the shared parser handle or safely retain the previous behavior for valid non-profile SMM vocabulary. Do not silently reinterpret `off` or TSEG as plain `on`. Add an ordinary device-enumeration control with SMM off/TSEG and a profile refusal control, alongside the existing single-element serialization test.

**Evidence limit:** a focused direct parser reproduction was attempted, but import failed on macOS before any assertion because the ordinary package import reaches `oslo_privsep.capabilities` and cannot resolve `prctl`. No successful behavioral test is claimed. The defect follows directly from the changed branch, the exact tagged grammar and the named existing callers.

#### I2 — Root opens an unverified resource with ordinary read semantics

**Location:** `nova/virt/libvirt/firmware_runtime.py:97-115`; use before the bounded helper at `nova/virt/libvirt/firmware_observer.py:209-224`; serial server at `nova/cmd/lun_firmware_observer.py:54-65`.

`file_snapshot` opens the final component using `O_RDONLY` before it obtains metadata and rejects non-regular objects. `O_NOFOLLOW` prevents a symlink, but does not prevent opening a FIFO, block device or other special object substituted at the protected saved path. This happens for mutable NVRAM as well as immutable resources, before the credential-dropped helper. A FIFO with no writer can block this root open indefinitely; a device open can invoke device semantics before the provider discovers that the object is outside its profile.

The three-second helper timeout cannot contain this because the helper has not started. The client receive timeout does not cancel `observer.observe`, and the single server loop remains occupied. Thus a required wrong-type/path-substitution refusal can instead become an unchecked privileged open and persistent observer unavailability. This violates the required existing-regular-file/read-only bounded preflight boundary.

**Smallest fix:** establish the object type/identity using a non-effectful `O_PATH` resolution before any data open. Mutable NVRAM needs metadata only and should never need an ordinary read open. For immutable hashing, open the exact already-verified regular object through a tightly bound internal mechanism, with identity checks that prevent swapping a special object between validation and open. Ensure refusal cannot leave the server blocked. Add fake filesystem tests proving a special final object is rejected before any ordinary read open/helper launch, including a FIFO case; do not use a real FIFO or device in this development environment.

#### I3 — The claimed pinned provider/parser package is optional in the actual manifest contract

**Location:** `nova/virt/libvirt/firmware_runtime.py:275-294,244-256,333-350`; example positive manifest at `nova/tests/unit/virt/libvirt/test_lun_firmware_host.py:117-150`; documented requirement at `tools/lun-firmware-observer/README.md:135-141`.

The mandatory artifact set contains daemon/QEMU/helper binaries, configuration, kernel configuration and descriptor files. It does not require the observer entry point or the Python provider/protocol/parser modules executing the qualification logic. Later checks only require the interpreter and mapped files. Ordinary imported Python code is not represented by `/proc/<pid>/maps`, so omitting those artifacts is accepted; the positive runtime fixture does exactly that.

Consequently the supervisor can establish a ready incarnation without pinning the package/parser implementation that is interpreting qemu.conf, deriving roles and producing the evidence. README advice to include Python sources does not make this a fail-closed provenance producer, and the repository source digest list is explicitly not a deployed-package attestation. This is distinct from the correctly deferred task7 work of qualifying the actual deployed build.

**Smallest fix:** make the finite observer/provider package identity a required, verified part of pre-start provenance, including the entry point and actual loaded code form used by the deployment (source/bytecode/package as applicable), and retain/recheck that binding for the incarnation. A package manifest can remain a deployment input; the required membership and association to the running implementation must not be optional. Add a missing-provider-artifact refusal and a replacement/drift control with external filesystem peers faked.

#### I4 — Loaded-library identity is reduced to its pathname

**Location:** `nova/virt/libvirt/firmware_runtime.py:180-186,346-355`.

`process()` splits each maps line but discards the kernel-reported device/inode, retaining only a set of pathnames. `current()` then proves only that those strings occur in the pinned path set. It does compare device/inode for the main executable, but not for any library or mapped parser/driver object.

A mapped library and the object currently opened at the same visible path need not be the same inode—for example when a read-only artifact view is mounted over a path after the observer interpreter has already loaded its libraries. The observer is already running before `Runtime.start()` takes its pins. There need be no later drift and no ` (deleted)` suffix. In that case the implementation hashes and pins one object while continuing to execute another, and still reports `observer_loaded_packages`/`daemon_loaded_packages` success. A same pathname is not the required actual loaded-package identity.

**Smallest fix:** retain and compare mapping device/inode (and any necessary mount/object binding) against the pinned artifact identity, before accepting the startup baseline and on revalidation. Reject unresolved or mismatching mappings. Add a fake maps-line control with identical pathname but different device/inode; a process mock containing only path strings cannot exercise this check. This finding does not request adopting an existing daemon or broadening the privilege surface.

### Minor (Nice to Have)

#### M1 — Validation output still contains acknowledged warning noise

**Location:** `task-5e1c3-report.md:312-317`, `validation/task-5e1c3/results-table.md:73-85`.

The reported evidence is not pristine: existing Eventlet/oslo_privsep/lockutils, pbr/distutils, SQLAlchemy and policy deprecations remain. The author correctly discloses them; they are a Minor validation-quality finding under this review contract, not evidence of a new c3 functional failure or permission to rerun the suite. Keep the explicit warning classification and separately track relevant maintenance; do not relabel these runs warning-free.

## Named checks outside the diff and evidence boundaries

1. **General-parser compatibility risk:** searched only `nova/virt/libvirt/guest.py` for `LibvirtConfigGuest`/parse call sites, then read `get_config` and the relevant `get_all_devices` body. This established the concrete impact of I1; no repository crawl was performed.
2. **Protected lookup could be echo-only risk:** read the existing `nova/db/main/startup.py:215-274` barrier/input code to establish what the new `firmware_inputs` delegates to. It checks winning owner, captured source cell, revision/open status, current source snapshot, competing active operations, current storage and captured guest inputs. No additional journal implementation audit was expanded into this task.
3. **Fresh observation before missing-domain native use risk / cut hunk:** the diff ends `PreparedGuest.require_ready` before its body and splits `driver_resume`. Read only `nova/virt/libvirt/lun_guest.py:319-405` and `nova/compute/lun_startup.py:525-610` to resolve those cut functions. `materialize_resume` performs the fresh `require_ready` check outside the native closure; the later `current=False` native check is local. This read did not establish later lifecycle/native settlement requirements.
4. **Exact native ABI/privilege doubt:** inspected official tagged [Linux v6.8 statmount implementation](https://github.com/torvalds/linux/blob/v6.8/fs/namespace.c#L4510-L4767) and [v6.8 UAPI mount.h](https://github.com/torvalds/linux/blob/v6.8/include/uapi/linux/mount.h#L143-L190). The requested BASIC fields and old/unique mount identities exist, IDMAP is reported, and a reachable mount does not unconditionally require retained CAP_SYS_ADMIN. No defect was established on that particular point; this is not Linux compilation or a syscall test.
5. **Exact supported SMM grammar doubt:** inspected only the tagged libvirt v10.0.0 schema entry linked in I1. No current-version semantics were substituted for the selected profile.
6. **One focused parser check attempted:** cwd `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`, argv `.venv/bin/python -B -`, no environment overrides, stdin script imported `lxml.etree` and `nova.virt.libvirt.config` then intended to parse SMM off and SMM on/TSEG guest XML with one disk. Import terminated with `AttributeError: function/symbol 'prctl' not found in library '<None>'` before either parse/assertion. It was not retried and supplies no successful runtime evidence. `-B` disabled bytecode writes.

No supplied suite, static check or digest verification was rerun. No Git command, dependency install, native helper compilation/execution, real socket, broker, libvirt, host/security/credential/power or deployment action was performed. The only intended workspace write by this reviewer is this review file; source/index/HEAD/branch were not changed.

## Explicit outstanding qualifications for root disposition

- ⚠ Linux helper compilation, compiler diagnostics, exact syscall availability/ABI and genuine full-path DAC/ACL/idmap/read-only/immutable/append outcomes remain UNRUN. Python/helper-output fakes cannot prove them: `probe.c:25-28,54-105,131-205`, `task-5e1c3-report.md:323-325`.
- ⚠ The actual installed libvirt/QEMU/kernel/distro build, loaded qemu.conf defaults, NSS, LSM/inherited restrictions, private-/dev equivalence, process/cgroup/supervisor association, socket ownership/peer identity and real authenticated cell broker transport require separately authorized task7 qualification. The source tests fake those external peers; they do not establish the user’s host profile. I2–I4 must be fixed at source before this remaining runtime gate can certify the intended producer.
- ⚠ No real guest firmware choice, future open/lock/I/O or native settlement is proved. The observer’s evidence is current eligibility only; d/e must account all actual outcomes and terminal publication without replay or unsafe cleanup.
- ⚠ c4 initial-first-attach/source boot and capability admission, failed placeholders, later lifecycle/migration/HA/recovery, and branch-wide preservation of disk/controller addresses and cross-cell rejection are outside this diff. Those mandatory owners must remain open; source c3 positives do not close them.
- ⚠ The author’s 344-test affected cover remains a recorded 342 pass / stale assertion / obsolete selector run, with focused corrections, not a new fully green cover. The complete ledger was read; raw logs were not independently reopened or rerun in this review, consistent with the supplied root evidence boundary. No aggregate unique-test claim is made.

## Assessment

**Spec compliance:** ❌ Issues found.

**Task quality:** **Needs fixes.**

The task has substantial real producer/authority/consumer wiring and useful fake-peer negative controls. The unchecked root opening, incomplete running-code provenance and global parser regression are concrete c3 defects that must be corrected before bounded source acceptance; later Linux and lifecycle qualification remains separately mandatory.
