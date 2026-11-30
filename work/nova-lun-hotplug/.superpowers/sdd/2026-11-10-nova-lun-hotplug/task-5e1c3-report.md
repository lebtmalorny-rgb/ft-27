# Task5e1c3 implementation report

Implementation complete for independent bounded source review; NOT self-accepted,
NOT Linux-qualified and NOT whole-c/whole-feature acceptance.

Exact BASE: `0344133394b3096985c511b830b2ca34db2693ef`.
Local implementation commit: `f5475f41769c4210d50b82d7705dff26c1f79104` on `feature/lun-hotplug`.
Workspace: `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`.
No push, merge, deployment, dependency install, real Unix socket, native permission
syscall, service/host/namespace/security/credential change or power action ran.

## Delivered behavior and actual consumers

Missing-domain same-host startup now has a real producer/client/helper chain.
`PreparedGuest.__init__` captures protected guest_inputs and calls
`lun_firmware.observe(topology, instance, owner, token_id)` before frontend
assembly/effects. The client performs protected OVO lookup, sends a fresh bounded
Unix request, authenticates the root observer, validates evidence, repeats lookup
and checks current operation revision. The independently authenticated observer
performs its own before/after protected lookup, checks its actual pinned
host/node/cell and supervised daemon identity, derives the finite roles, observes
libvirt domain/capabilities, invokes the fixed helper and rechecks identities.
No request path or caller-authored domain grants resource access.

The real builder consumes `approved.os`, architecture, machine, fixed emulator
and exact descriptor SMM requirement through `lun_firmware.configure`. It bypasses
unrelated cached `get_loader` selection only for this approved prepared profile.
`guest_plan.validate` also checks emitted emulator/SMM. PreparedGuest.check repeats
observation and compares qualified stable projection. It excludes only normal
operation revision freshness; nonce is authenticated then discarded, not reused
or compared as immutable identity. Observer incarnation remains sealed.

BIOS no-file behavior remains real and independent of observer configuration.
Stateless UEFI uses a loader and descriptor without invented NVRAM/template.
Stateful UEFI uses existing nonempty same-host raw NVRAM and the selected template;
no copy/create/chown/relabel/reset/overwrite is used to establish eligibility.
Mutable NVRAM contents, normal size changes and mtime/ctime are not fingerprints;
nonempty is checked before, in and after each helper probe. Immutable firmware,
template, descriptor and configuration bytes are hashed and identities checked.
Current matching descriptor selection is unique over the pinned complete set;
it is NOT proof of which historical descriptor filename was originally selected.

The retained inactive-domain resume consumer also uses the actual provider.
`prepare_resume` captures guest_inputs and creates private `_RetainedFirmware`
before VIF/share/connect effects; `materialize_resume` rechecks before connection
restoration; `Session._native` rechecks before resume dispatch. The native
`driver_resume` createWithFlags branch checks only the exact session/instance/
owner/topology-bound local carrier, with no conductor/provider I/O inside the
unsettled closure. No fake PreparedGuest or absent domain is introduced.
Already-running observation remains compatible; running→inactive cannot gain
create authority without prior retained-inactive preparation. Retained BIOS,
ordinary volume, PTY/TCP, target staging and stop controls remain in the cover.
Current boot/anchor is preserved; no future policy or terminal publication added.

## Protected producer, cell proof and version contracts

Actual producer:
`InstanceDeviceMutation.startup_firmware_inputs(context, token_id, owner)` →
`nova.db.main.firmware.inputs` → verified finite cell writer →
`startup.firmware_inputs` under existing instance/operation barrier.
Returned dictionary has exactly version1, token_id, current operation_revision,
owner, instance_uuid, host, node, captured cell_uuid and protected topology.
Owner/current status, host/node/topology/storage/guest inputs and source cell are
validated by strict existing `_locked`; it is not weakened for missing context.

The source-specific serving proof follows accepted `nova/db/main/lun_target.py`
`_serving_cell`/`_cell_writer`: read fresh InstanceMapping and HostMapping outside
the writer; compare the actual serving engine URL against fresh mapping URL
BEFORE UUID-only CELL_CACHE; verify selected engine (SQLite identity included),
preserve original serving manager; verify exact writer bind inside the writer.
No credential-bearing URL is returned/logged. No fabricated target receipt or
generic engine-routing API is introduced.

Remote RequestContext drops cell_uuid. Therefore actual startup/resume admission
first reads a finite current basis, verifies mapping/serving engine only for
file-firmware, then checks unchanged basis/classification/host/node under the
writer barrier and captures existing source_cell_uuid from verified mapping.
BIOS/no-file admission does not newly capture that field; existing offloaded
capture stays. No API reads occur while the cell writer transaction is held.

Finite writer wrappers are applied to guest_inputs, prepare_guest, check,
connection, dispatch, confirm, unknown, finish. Only protected startup/resume
file-firmware records select new proof; record/classification is rechecked inside
the barrier. Firmware lookup independently repeats proof and exact writer check.
Admission has its separate basis/bind check. Other actions and target wrappers
keep their existing semantics. A failure after native dispatch cannot erase a
DISPATCHED/UNKNOWN record or invent completion.

InstanceDeviceMutation VERSION/MIN_VERSION1.17, fingerprint
`a25d3db083039924d515526bd173af51`; old1.16 serialization refuses. Expected
compatibility assertions updated in guest, target and local-power tests.
Guest plan2, service79, topology1.4, computeRPC6.12, schedulerRPC4.6 unchanged.
No new compute RPC endpoint; the new finite method uses existing conductor OVO.

## Production module/helper/build manifest

Exact36 changed source/package/test paths and SHA256:
`validation/task-5e1c3/source-files.txt`, `source-sha256.txt`.
This is a source manifest, NOT a production host package attestation.

| File/module | Concrete responsibility |
| --- | --- |
| `nova/virt/libvirt/firmware_protocol.py` | Finite framing/schema, duplicate-key rejection, deadlines, nonce, SO_PEERCRED, reply binding |
| `firmware_transport.py` | Fixed protected socket client and authenticated one-request server handler |
| `firmware_host.py` | Strict qemu.conf/local NSS parser, source-correct IDs/groups, descriptor match, mutable projection |
| `firmware_runtime.py` | Pre-start pinned profile/config/packages, direct child daemon launch, process/root/namespace/LSM/mapping/loaded-library/current-incarnation checks |
| `firmware_observer.py` | Independent protected authority lookup, descriptor/roles/domaincaps/domain binding, before/after root metadata + dropped-credential probe |
| `firmware_helper.py` | Fixed binary pipe ABI, bounded typed result/exit/deadline/credential/resource validation |
| `nova/cmd/lun_firmware_observer.py` | Fixed observer.conf, authenticated TLS conductor setup with direct SQL disabled, actual Runtime start and fixed Unix server |
| `nova/db/main/firmware.py` | Finite current source-cell proof, admission basis, named startup writer wrappers |
| `nova/db/main/startup.py` / `nova/objects/device_mutation.py` | Real protected admission/lookup/phase continuation and OVO1.17 |
| `lun_firmware.py` / `lun_guest.py` | Actual client evidence, stable revalidation, approved builder configuration, retained-inactive carrier |
| `nova/compute/lun_startup.py` | Early retained preparation and outside-native fresh pre-dispatch check |
| `nova/compute/guest_plan.py` | Exact final emulator/SMM evidence check |
| `nova/virt/libvirt/config.py` / `driver.py` | Narrow XML field/roundtrip/SMM fix and actual approved consumer |
| `nova/conf/libvirt.py` / `setup.cfg` | Default-disabled observer switch and `nova-lun-firmware-observer` entry point |
| `tools/lun-firmware-observer/probe.c` | Fixed Linux x86_64 prospective-credential permission worker; no socket/general process API |
| `Makefile`, service, observer.conf.example, profile.json.example, README | Build/staged install/fixed supervision/disabled config and required deployment inputs |

Linux C build requires C11, libc and Linux6.8 UAPI/syscall headers; no libcap/JSON
library. Native compilation and execution are **UNRUN**. Makefile uses
`-O2 -std=c11 -Wall -Wextra -Werror -fstack-protector-strong` and RELRO/NOW;
staged install mode0700 at `/usr/libexec/nova-lun-firmware-probe`, never setuid.
No Makefile install/build command was run. Native compiler warnings are therefore
unknown; Python compile/lint cannot establish native correctness.

## Protocol and native ABI

Fixed socket `/run/nova-lun-firmware/observer.sock`; server requires pre-existing
root-owned0750 directory with configured Nova primary GID, creates root0660
socket with that group, rejects existing socket/adoption. Client checks protected
ancestors/socket, root UID/GID/PID SO_PEERCRED and before/after socket identity.
Server authenticates numeric Nova UID/GID before schema or protected lookup.
Backlog8, accept timeout1s, message absolute receive deadline5s, max65536 bytes.
Framing is network uint32 length followed by exact JSON; duplicates/extras,
truncated/oversize/slow messages refuse.

Request fields: version1, purpose=same_host_reuse, nonce64hex, token_id,
instance_uuid, exact owner{role,id,host,generation}, topology_revision,
topology_sha256, boot_sha256. Operation revision is independently read fresh and
returned, then before/after validated; it is not trusted caller freshness.
Reply: version1, nonce, observer_pid, observer_incarnation64hex, evidence.
Evidence binds operation/owner/instance/topology/boot, explicit absent/inactive
domain, exact approved selection, provenance and each role metadata/kernel result.
No file contents or service secrets traverse the Unix wire. Refusals are finite
reasons; unexpected exceptions/unauthorized requests close without arbitrary
exception text. Client then refuses unavailable/truncated observation.

Helper is invoked ONLY `["/usr/libexec/nova-lun-firmware-probe"]`, env{}, cwd `/`,
close_fds, input pipe,3s parent timeout,2s worker alarm. ABI NVFWP001 consists of
magic8, network uint32 UID/GID/ngroups/nroles, sorted exact groups, then role-index/
path-byte-length/UTF8 path. At most256 groups,3 roles,4095 path bytes. Roles are
loader0/template1/nvram2. Output contains bounded JSON metadata, not file bytes.

Worker closes inherited FDs>2, clears retained/ambient capabilities, sets groups
and real/effective/saved UID/GID, clears/verifies capability sets, verifies fs IDs,
exact groups and Seccomp0. No DAC override is retained. Optional QEMU SYS_RAWIO is
omitted as the stricter equivalent for these regular-file permission operations.
Full paths/ancestors use openat2 O_PATH|O_CLOEXEC and NO_SYMLINKS|NO_MAGICLINKS after
credential drop. statx requires BASIC_STATS and MNT_ID_UNIQUE. statmount requires
MNT_BASIC/SB_BASIC, unique and old mount identity, filesystem and IDMAP evidence.
Actual faccessat2 uses AT_EMPTY_PATH|AT_EACCESS R_OK, plus W_OK for NVRAM.
NVRAM owner/nonempty, immutable/append/compressed/encrypted flags and readonly
mount/superblock refuse. Idmapped mounts anywhere in the resolved ancestry
refuse. Regular resource mounts currently support ext4/XFS only. Before/after
identity checks do not treat normal NVRAM writes as immutable drift.

Linux6.8 [namespace.c](https://github.com/torvalds/linux/blob/v6.8/fs/namespace.c)
reports MOUNT_ATTR_IDMAP from is_idmapped_mnt in statmount mnt_attr;
[UAPI mount.h](https://github.com/torvalds/linux/blob/v6.8/include/uapi/linux/mount.h)
and statx unique mount IDs define the selected ABI. This source check is not a
Linux runtime probe or successful native compilation.

## Source profile and pre-start provenance

Qualified source identity is libvirt v10.0.0/QEMU v8.2.0/Linux v6.8, with actual
package/distro-patch/compiler/build qualification still required by task7.
Root-owned readonly `/etc/nova-lun-firmware/profile.json` pins exact deployed
artifact bytes; no fabricated production digest allowlist is shipped. Invalid
example placeholders/root client IDs refuse. Actual API versions10000000 and
8002000, actual libvirt hostname/node and protected host/cell must match.

Runtime starts the direct foreground child using fixed
`/usr/sbin/virtqemud --config /etc/libvirt/virtqemud.conf`, fixed PATH/LANG/cwd,
without daemonize/pidfile adoption/namespace switching. Both daemon config and
qemu.conf, passwd/group/nsswitch, binaries/helper, kernel config and descriptor
files are mandatory pinned artifacts. Every actually mapped daemon/observer
library and interpreter executable must be in the pinned manifest. Complete
root-owned readonly descriptor directory inventories are checked for both
/usr/share/qemu/firmware and /etc/qemu/firmware. Hook paths refuse.
Profile/config/NSS/namespace/root/mount topology/boot/process starttime/executable/
loaded libraries are rechecked, and any drift invalidates the incarnation.
Initial controlled library loading is separated from later loaded-map drift.

qemu.conf parser admits only explicit user/group/security_driver and finite
namespace/ownership/confinement vocabulary. Explicit namespaces=['mount'] and
remember_owner0/1 are required because their defaults are runtime/build-dependent.
Privileged dynamic_ownership defaults1; configured security_default_confined
correctly defaults1, security_require_confined0. The none manager clears its own
default confinement; require-confined1 refuses. This is source qualification,
never advice to disable security. See [v10 qemu_conf.c](https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_conf.c)
and [security_manager.c](https://github.com/libvirt/libvirt/blob/v10.0.0/src/security/security_manager.c).

NSS passwd/group backends must be exactly files; known nscd socket paths refuse.
Name-first and +numeric resolution, UID re-resolution for passwd name/primary GID,
getgrouplist and configured GID inclusion follow [v10 virutil.c](https://github.com/libvirt/libvirt/blob/v10.0.0/src/util/virutil.c).
Actual libc results must agree with pinned local account/group entries; missing,
ambiguous or changed identities refuse. No cached Nova credentials stand in for
prospective QEMU groups.

Actual kernel procfs/securityfs evidence is checked with Linux x86_64 fstatfs
magic. LSM inventory must contain capability with optional Yama only; unknown or
file-confining modules refuse. Actual daemon/observer Seccomp must be0, UID/GID
variants root, user mappings exactly identity maps, and root/mount/user namespace
identities equal. Missing/hidden evidence refuses. No claim is made that the
future private QEMU namespace inode already exists; regular-file equivalence
outside /dev, proc/sys, run and libvirt scratch follows the narrow source path
and still requires runtime qualification. No disabling of normal private /dev.

Deployment inputs are the dedicated authenticated cell broker credentials/TLS
CA and optional client cert/key in pinned root-readable observer.conf/artifacts,
qualified package/source manifest and actual host/node/cell/Nova IDs, fixed socket
directory, and supervisor association before daemon start. The service has no
Install section and default feature setting is false. No input was provisioned,
secret generated/read from the real dev environment, or service enabled here.

## Exact supported serialization

Accepted boot grammar retains loader path/type=pflash/readonly=yes, optional
secure and stateless flags, OS firmware/features and architecture/machine.
Stateful NVRAM path and template are exact; format absent/default raw or explicit
raw. The10.0 profile rejects templateFormat (libvirt introduced it in10.10),
qcow2/new source forms, custom SMM/TSEG or conflicting existing features.
Generic config roundtrip can preserve templateFormat, but does not certify it
for10.0. Source reference: [v10 domain_conf.c](https://github.com/libvirt/libvirt/blob/v10.0.0/src/conf/domain_conf.c)
and [libvirt BIOS/bootloader documentation](https://libvirt.org/formatdomain.html#bios-bootloader).
The SMM serializer now emits one `<smm state="on"/>`, not a nested smm child.
Actual final guest XML assertions cover loader/NVRAM/features/emulator/SMM and
absence of NVRAM for stateless. Existing inactive XML UUID/boot/machine/emulator,
DAC labels and required SMM are independently observed and must agree.

## Verification, exact commands and fixed failure matrix

All tests from the first new test use `validation/task-5e1c3/run.py`.
`commands.jsonl` records exact argv, cwd, explicit environment overrides BEFORE
launch and exit AFTER; named `.log` files preserve complete raw stdout/stderr.
Unit argv is `.venv/bin/python validation/run-unit.py <exact selectors...>`;
explicit override `NOVA_UNIT_SYNC_TPOOL=1`. Cwd is the workspace above.
Raw `.log` files and this `.superpowers` report remain local ignored artifacts,
following the prior accepted validation layout; recorder, ledger, selector list,
results table and source manifests are committed.
The recorder's `--raw` mode records exact static-check commands without the
unit override. Full per-run count/duration/result table is
`validation/task-5e1c3/results-table.md`; overlapping selections are not added
into a misleading unique total. `cover-selectors.txt` is the corrected durable
selection; exact original failing selection remains in commands.jsonl.

- Final focused firmware matrix:28/28 PASS,4.578s.22 full actual startup refusal
  cases plus stateful/stateless/remote/retained and profile identity controls.
- ONE affected cover:344 tests,45.286s, exit1;342 PASS,1 outdated target OVO1.16
  assertion,1 nonexistent historical selector. Do not report344/344 green.
  The actual admitted-late-frontend-drift semantic test was included and passed.
- Focused cover corrections and userns checks:6/6 PASS,1.195s, exit0. This covers
  target/local-power1.17 assertions, actual security/parser Runtime and complete
  SQL-disabled missing-domain/retained startup after final user-map change.
- Final refreshed E/F/W changed-path lint:exit0.30 changed Python paths including
  recorder, all new modules/tests and version assertions.
- Python py_compile on those30 paths:exit0. Linux C build/runtime explicitly UNRUN.
- Git diff --check and staged diff --check:exit0. Source digest verification
 36/36; cached Python3.11.15/darwin versions recorded in validation-runtime.log.
- OVO fingerprint check passed in cell-version-green and the affected cover.

| Failure / control | Actual source evidence |
| --- | --- |
| Missing loader/NVRAM, wrong immutable bytes/descriptor/config/NSS, empty NVRAM | Full client/provider/DB startup refusals with no first VIF/backend/create |
| Wrong inode/native UID/groups, ACL drift, IDMAP/readonly/append/immutable | Full helper-result/provider/client consumer matrix; no effects |
| Native helper missing syscall/exit/timeout, malformed output | Fixed argv/binary ABI and full startup refusal tests; native syscall itself UNRUN |
| Wrong request owner/host/node/cell/topology/boot/path, request extras | Protocol/binding/real protected lookup tests; no path capability admitted |
| Wrong compute/root peer UID, peer PID, nonce/incarnation, malformed/slow frames | Authentication/schema/deadline components and full reply substitution negatives |
| Daemon exit/restart/config/profile/descriptor directory/loaded library drift | Actual Runtime control flow against explicitly fake OS/libvirt peers |
| LSM/Seccomp/root/namespace/custom UID/GID mapping | Runtime security tests; absence of real host evidence never treated as success |
| Missing captured cell, stale same-UUID mapping URL, wrong actual serving engine | Real API/cell SQLite fixtures + strict protected lookup/admission negatives |
| Admission basis/classification changed; stale phase mapping | Barrier recheck refuses; saved record preserved |
| Remote context drops cell_uuid | Full SQL-disabled actual ConductorWire admission→capture→phase progression→lookup→client/provider→final XML positive |
| Current domain absent vs retained inactive | Explicit observer states; both actual driver consumers pass |
| Retained permission/config drift before effects; pre-dispatch drift | No VIF/connect/create for initial refusal; pre-dispatch drift blocks create; no native conductor |
| Running→inactive | No retained carrier means no create authority |
| Mutable raw NVRAM bytes and normal timestamps | Positive without vendor-header/hash requirement; empty after probe still refuses |
| Unsupported format/newer templateFormat, wrong caps loader/DAC/SMM | Focused profile/source/version/domain negatives and full startup format refusals |
| BIOS/ordinary volume/PTY/TCP/existing-domain/target/stop | Accepted c2 affected selections included; runtime support not inferred |

All external OS/process/kernel/libvirt/socket peers are explicit fakes. The DB
and ConductorWire/OVO producer, protocol framing/authentication logic, profile
parsers, provider/client, real PreparedGuest/driver, serialization and phase
control are actual code. Python unit success is NOT Linux native qualification,
real broker transport authentication, packaging installation or boot proof.

Failures are retained, not erased: initial missing-module red tests; actual
representation failures; remote missing-cell admission failure; config test
virt_type fixture error; startup import order/USES_DB/uname/autospec/macOS
SO_PEERCRED fixture errors; missing actual emulator representation; initial
retained XML missing emulator/managed controller; existing-domain new-argument
fixture error; wrong-engine fixture missing cell2 and then accidentally choosing
the same real SQLite manager (final test asserts a distinct actual cell0 engine);
old hash/version assertions; native profile default/numeric/parser/security reds;
format/header correction; lint iterations. A source-edit shell typo
`.venv/python-does-not-exist` exited127 before any test/native action. A temporary
formatting helper hit IndexError from stale lint coordinates; corrected using
fresh diagnostics, then AST-preserving expression wraps and final lint/compile.
Neither event was represented as a successful test.

Known warnings/limits: macOS native-capability symbol shim fails native calls
closed; storage_client unavailable with explicit unit stub (VSBD not exercised);
synchronous tpool gives no scheduling/race proof. Raw logs contain existing
Eventlet/oslo_privsep and lockutils deprecations, pbr/distutils deprecation,
SQLAlchemy Inspector.from_engine deprecation and policy JSON/deprecated-default
warnings. No dependency installation or retry of denied Docker/network occurred.

## Remaining mandatory owner gates

1. Root independent full BASE..HEAD spec/security/quality review, full report and
   raw evidence. This author does not accept its own implementation.
2. Task7 native Linux build, ABI, real permission/ACL/IDMAP/readonly/NSS/LSM/
   namespace/process/provenance/peer/RPC/loaded-build/boot qualification. Real
   helper execution and source/profile package provenance remain UNRUN.
3. c4 initial-first-attach boot producer/capability gate and empty failed
   placeholder recovery. c3 does not close that source path.
4. d/e real power/native settlement, desired policy transition and atomic
   terminal boot/anchor publication, including accepted schema promotion rules.
   File-access observation proves current eligibility only, never future open,
   lock/I/O, boot choice or native completion.

## Local commit completion

Exact command: `git commit -m 'Qualify same-host startup firmware through supervised observer'`.
Exit0;43 files changed,3983 insertions(+),41 deletions(-).
HEAD `f5475f41769c4210d50b82d7705dff26c1f79104`.
Post-commit `git status --short` is empty;
`git diff 0344133394b3096985c511b830b2ca34db2693ef..HEAD --check` exits0.
The report and raw logs are available in the shared workspace for root review.
No subsequent source changes or self-acceptance performed.

## I1–I4 correction wave (2026-11-15; independent acceptance still pending)

This section supersedes the initial completion statement for the four Important
review findings. Correction starts at f5475f41769c4210d50b82d7705dff26c1f79104;
original full-review BASE remains0344133394b3096985c511b830b2ca34db2693ef. Root
released the fix brief and approved the precise CPython/source/bootstrap proposal.
No c4/d/e source work, native actions, dependency install or deployment occurred.

### I1 ordinary XML and managed profile separation

Shared LibvirtConfigGuestFeatureSMM now retains a deep copy of parsed SMM XML and
returns a fresh copy when serializing it. Ordinary `<smm state="off"/>`, `<smm/>`
and `<smm state="on"><tseg unit="MiB">16</tseg></smm>` preserve their actual state
and children, and Guest.get_all_devices still returns the disk. Constructed SMM
continues to emit exactly one `<smm state="on"/>`, with no nested element.
The managed provider `_domain` still requires the exact selected descriptor SMM
state, rejects off/omitted-state/TSEG, and does not rewrite an existing domain.
No general parser prohibition is used as profile authority.

### I2 object proof before data-open

`firmware_runtime.file_snapshot` now uses O_PATH|O_CLOEXEC|O_NOFOLLOW for the
component walk and final handle, with O_DIRECTORY on ancestors. It fstats the
final held object and requires a regular file before further leaf metadata or
ordinary data opening. Mutable NVRAM returns metadata and empty byte data; it
never acquires an ordinary read descriptor or hashes mutable content.

For immutable hashing, `_object_path(fd)` uses only the internally held fd and
fixed `/proc/self/fd/N` link, compares its stat against fstat dev/ino/mode, and
returns that bound path. O_RDONLY|O_CLOEXEC|O_NOATIME reopens this already-proven
regular inode, not the original caller/saved filename. Exact metadata comparison
precedes reads; before/after metadata and maximum128MiB checks remain. A pathname
replacement cannot turn the held regular inode into a device/FIFO at this step.
`_metadata` obtains mount ID from verified proc fdinfo; xattrs use the checked
proc descriptor path because fgetxattr(fd) cannot operate on O_PATH. fstat/fstatvfs
operate on the held object on the selected Linux ABI. These Linux semantics are
source implementation, not macOS runtime proof. No permissive unsupported-fd
fallback, caller-selected FD, arbitrary process/path operation or security change
was added. Missing O_PATH refuses; Linux/native qualification remains UNRUN.

Actual fake-filesystem regressions assert FIFO/block/character/socket refusal
for immutable and mutable targets without any ordinary open/read, metadata-only
mutable success, verified immutable read and substituted reopen refusal before
read. The fake xattr peer requires the exact internal proc descriptor path.
Actual Observer control combines the real qualified Runtime and protected-input
lookup with real file_snapshot for special NVRAM, checks that the leaf is reached,
then asserts refusal and zero helper launches/read opens. External Linux/libvirt,
process, credentials, OVO transport and filesystem peers remain explicit fakes;
no FIFO/device/socket/syscall was created or executed.

### I3 mandatory executing Python source package

New `nova.virt.libvirt.firmware_code` verifies the actual loaded source form,
not a filename or injected ready result. Supported form is CPython3.11,
optimization0, exact SourceFileLoader and canonical absolute .py origin. Module
__file__, spec.origin/spec.name/spec.loader, loader.path/name and actual captured
CodeType.co_filename must agree; the code must be a top-level `<module>` code
object. Runtime compiles pinned bytes with flags=0, dont_inherit=True, optimize=0
and compares them with that actually executed complete CodeType. Source missing
from profile.artifacts, wrong loader, wrong origin/code filename or different
loaded code refuses. A matching cached pyc can only pass actual executed-code
comparison; sourceless, zip and custom loaders are unsupported. Source snapshots
also reject symlink paths. Origin membership stays fixed for the incarnation.

Mandatory own modules (12) capture `sys._getframe().f_code` while their module
body is actually executing:

- nova.cmd.lun_firmware_observer
- nova.compute.device_mutation_contract
- nova.virt.libvirt.firmware_code
- nova.virt.libvirt.firmware_protocol
- nova.virt.libvirt.firmware_transport
- nova.virt.libvirt.firmware_runtime
- nova.virt.libvirt.firmware_observer
- nova.virt.libvirt.firmware_host
- nova.virt.libvirt.firmware_helper
- nova.virt.libvirt.lun_boot
- nova.virt.libvirt.lun_topology
- nova.virt.libvirt.config

The fixed launcher itself is mandatory. Its single-threaded bootstrap temporarily
uses sys.setprofile to capture only the actual `<module>` call frames for14 named
external parser modules, retaining both CodeType and its actual globals object:
`re`, `re._compiler`, `re._parser`, `re._constants`, `re._casefix`, `json`,
`json.decoder`, `json.encoder`, `json.scanner`, `ast`, `fnmatch`,
`oslo_serialization.jsonutils`, `oslo_utils.strutils`, `oslo_utils.uuidutils`.
Already-loaded modules, existing profile hooks, duplicate captures, missing import
calls or globals not belonging to the actual sys.modules entry refuse. Hook
removal is in finally, before service operation. A hook error/import on another
thread cannot satisfy missing capture. Frozen/builtin startup belongs to the
pinned supported interpreter, not a fabricated captured source module. Native
lxml.etree/_json/regex and other actual mappings are covered by I4 map identities.
This is the finite mandatory parser set, not an assertion that all possible
transitive Python packages/import forms are supported or sandboxed.

`Runtime.start` checks actual code/source association after artifact snapshots
and before launching the supervised daemon. `Runtime.current` repeats it and
compares the qualified source-origin list before accepting each observation.
Source replacement, loader/code mismatch or origin drift invalidates the runtime
permanently. Actual observer/protected lookup/client and missing/retained startup
paths continue to use this producer. Phase revisions and nonce projection rules,
conductor/writer boundaries and native closure restrictions are unchanged.

Supported installed chain is now exactly:
`/usr/bin/python3.11 -I -B -S /usr/libexec/nova-lun-firmware-observer.py`
-> finite dependency capture -> nova.cmd.lun_firmware_observer.main -> configured
protected Conductor/OVO client -> Runtime.start -> supervised virtqemud -> Unix
observer -> existing client/PreparedGuest or retained carrier -> final XML/native
boundary. Runtime verifies sys.executable, sys.argv, sys.orig_argv and actual
isolated/ignore-environment/no-site/no-user-site/safe-path/dont-write-bytecode
flags, optimize0, dependency root and absence of a continuing profile hook.
`-S` is required: `-I` alone does not exclude system site/.pth startup code.

`tools/lun-firmware-observer/launcher.py` is installed at the fixed libexec path.
Makefile install now requires an already qualified PYTHON_TREE containing Nova
and source dependencies and stages it at `/usr/lib/nova-lun-firmware/python`.
Only that dependency root is added to the isolated interpreter stdlib path. The
existing OS standard library and interpreter/native objects must belong to the
qualified build. Makefile does not fetch or install dependencies. The generated
console-script setup.cfg entry is removed; it cannot meet this bootstrap contract.
The disabled service uses the fixed argv above, with no Install section. New
python-package.json documents exact12/14 module sets, paths, argv and native
UNRUN status; runtime constants and checks, not this documentary file alone,
enforce mandatory membership. README gives staging requirements and restrictions.
No build/install/actual fixed-launcher invocation was run on this host.

Tests preserve real loaded source/code comparison: own source modules execute
normally, actual SourceFileLoader executes the launcher source against a fake
bootstrap file path, and external dependency code is actually imported/reloaded
with the real finite capture hook. Main service is not executed. Process flags,
argv, filesystem bytes/metadata and Linux/libvirt peers are modeled explicitly.
A separate control invokes the real `_dependencies` finite import sequence after
removing only those names from the test interpreter's module inventory and
validates captured code/globals/source. Tests cover preloaded/missing/ambiguous
captures, import failure and hook cleanup. These are local Python code-path tests,
not proof of an installed isolated interpreter/package layout or deployment.

### I4 actual mapped object identity

`mapped_files` retains path, kernel device (major/minor converted with makedev)
and inode for every file-backed maps object. Repeated segments of the same
object deduplicate; conflicting same-path device/inode records remain distinct.
Zero/missing/invalid file identity and deleted mappings refuse. `mapped_pins`
requires every recorded object to have the exact pinned device/inode, both for
the observer and supervised daemon. Equal path strings no longer establish
identity. The valid initial library-loading distinction remains; later baseline
incarnation drift still refuses. Actual process() parsing tests feed raw maps
lines, not only path strings; runtime peers also use the real raw maps parser.
Different inode and different device at an identical path both refuse.

### Correction validation and failure classification

Every correction run uses `validation/task-5e1c3/run.py` from the first run.
Exact argv, cwd, environment overrides and exit codes are appended to
commands.jsonl before/after execution, with raw output in unique fix-*.log files.
Unit cwd is `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`; actual argv begins
`.venv/bin/python validation/run-unit.py`; unit override NOVA_UNIT_SYNC_TPOOL=1.
Raw checks have no environment override. No original log/result was replaced.
Results-table.md appends every correction result; original344 mixed cover remains
342 pass / stale version assertion / obsolete selector plus its prior focused
corrections, and was not rerun.

Meaningful TDD reds: I1 corrected ordinary-device repro fails3 SMM subcases;
I4 raw maps identity assertion fails1; I2 corrected old implementation fails10
special/mutable/reopen subcases on unsafe ordinary open order; I3 missing code
artifacts previously accepted and causes1 expected red failure. After correction,
focused I1=5/5, I4=4/4, I2=4/4, I3 code/host=20/20, actual provider+SQL-disabled
missing-domain+retained UEFI consumers=11/11, combined bootstrap/filesystem=10/10.
Tests subsequently expanded into the final cover (including distinct mandatory
host/protocol/verifier/boot/config omission, ambiguity and origin stability).

Retained unsuccessful setup/tooling runs are not behavioral proof:

- fix-i1-red:3 errors because Guest tried unavailable real libvirtmod; corrected
  external libvirt peer before the actual red assertion.
- fix-i2-red and fix-i2-green:10 errors each because macOS lacks os.getxattr and
  the mock lacked create=True. Corrected the fixture, temporarily restored the
  original file_snapshot/_xattr bodies to get the real red, then restored the
  O_PATH implementation. Both corrected red and green raw logs are retained.
- fix-i2-i3-integration:4 failing subcases because fake os.stat did not represent
  absent nscd sockets during actual runtime revalidation. Added those precise
  absent external paths; corrected integration10/10 proves the leaf is reached.
- fix-lint: an incorrect isolated ignore list yielded unused import +5 existing
  E731 diagnostics. This is an unsuccessful tooling mistake, not accepted lint
  evidence. Returned to the original repository E/F/W config: ignore
  E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731, without blanket
  E402/E501/W503 suppression. fix-lint-profile and -corrected retained30 then5
  diagnostics; final formatting/import correction passes.

ONE affected correction selection: fix-cover-selectors.txt contains45 explicit
module/method selectors, including all own firmware startup methods and dynamic
failure cases (without inherited whole driver tests), shared config guest tests,
ordinary SMM/device inspection, topology/contract and selected BIOS/adopted/stop
controls. `fix-affected-cover` exits0:166 tests,17.250s, OK. Actual SQL-disabled
remote admission -> captured source cell -> protected lookup -> provider/client
-> PreparedGuest -> final firmware XML and retained-inactive paths remain positive.
Firmware failures still precede required VIF/connect/create effects. Source
association executes in these positives; the corrected producer is not mocked.

Final source checks: exact existing E/F/W profile passes37 Python paths;
compile of those37 source files with dont_inherit/optimization0 passes; SHA256
verification passes43 source/package/test artifacts; full original-BASE diffcheck
passes. source-files.txt/source-sha256.txt and changed-python-paths.txt are refreshed.
Python3.11.15 on darwin, lxml5.3.1, flake86.1.0, oslo.messaging16.1.2,
oslo.versionedobjects3.6.0 and SQLAlchemy2.0.51 are the same cached local environment.
No native helper or daemon/interpreter/package installation was performed.

M1 remains explicit: raw logs contain existing Eventlet/lockutils, pbr/distutils
and SQLAlchemy deprecations; initial evidence also includes the previously listed
oslo_privsep/policy warnings. Tests are not warning-free. macOS native-capability
and unavailable storage_client shims remain; synchronous tpool proves no races.
Linux O_PATH/proc/fstatvfs/openat2/statx/statmount/credential behavior, actual loaded
builds, isolated launcher/package, NSS/LSM/namespace/ACL/idmap, peer credentials,
real RPC/socket/native firmware and guest boot remain UNRUN task7 qualifications.
No implicit default-enable, install, service/security/credential change or real
native effect is claimed.

Remaining gates unchanged: root full original BASE..newHEAD independent review
and acceptance; task7 native/package/host qualification; c4 initial boot/capability
and placeholder source path; d/e actual power settlement and atomic terminal
boot/anchor publication; remaining lifecycle/migration/HA/recovery owners.

### Narrow final bootstrap follow-up

Self-review found that checking sys.path[0] alone did not refuse a later extra
import root. Root approved preserving the actual isolated interpreter startup
stdlib tuple in the pinned launcher and requiring exact [fixed root]+that tuple
throughout verification. New regression first fails because extra root was
accepted; corrected verifier refuses additional/reordered roots. Focused code
plus SQL-disabled missing/retained UEFI controls pass9/9,2.791s. The166/166 cover
is retained as the pre-follow-up cover, not relabeled as a later rerun. Refreshed
E/F/W37, compile37, SHA25643 and original-range diff checks all exit0.

Direct-script launcher metadata is explicitly supported: _source accepts no spec
only for __main__, while still checking exact SourceFileLoader/name/path, actual
code and filename. The positive source_peer fixture sets __name__='__main__' and
__spec__=None; explicit assertions verify that form. It executes real launcher
source with a fake file/process identity and deliberately does not call service
main. This is metadata/code-path evidence, not an installed launcher execution.

### Exact correction argv ledger excerpt

All commands below use the cwd already stated. Unit commands have only the
recorded NOVA_UNIT_SYNC_TPOOL=1 override; raw commands have {} overrides. Full
raw logs are validation/task-5e1c3/<name>.log; the ledger is authoritative and
includes command records written before each launch. No secret environment
values or host credentials were printed.

| Run | Exact argv (JSON) | Exit |
| --- | --- | ---: |
| fix-i1-red | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_config.FirmwareConfigTest.test_ordinary_smm_vocabulary_roundtrips_without_losing_devices"]` | 1 |
| fix-i1-red-corrected | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_config.FirmwareConfigTest.test_ordinary_smm_vocabulary_roundtrips_without_losing_devices"]` | 1 |
| fix-i1-green | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_config", "nova.tests.unit.virt.libvirt.test_lun_firmware_observer.ObserverTest.test_existing_domain_identical_dac_and_smm_are_observed"]` | 0 |
| fix-i4-red | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_filesystem.FilesystemTest.test_maps_retains_actual_objects_and_conflicting_same_path_segments"]` | 1 |
| fix-i4-green | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_filesystem.FilesystemTest.test_maps_retains_actual_objects_and_conflicting_same_path_segments", "nova.tests.unit.virt.libvirt.test_lun_firmware_host.HostTest.test_runtime_rejects_same_path_different_mapped_object", "nova.tests.unit.virt.libvirt.test_lun_firmware_host.HostTest.test_prestart_loading_library_does_not_fabricate_restart", "nova.tests.unit.virt.libvirt.test_lun_firmware_host.HostTest.test_runtime_start_requires_prestart_pins_and_invalidates_mutation"]` | 0 |
| fix-i2-red | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_filesystem.FilesystemTest.test_special_objects_refuse_without_data_open", "nova.tests.unit.virt.libvirt.test_lun_firmware_filesystem.FilesystemTest.test_mutable_snapshot_is_metadata_only", "nova.tests.unit.virt.libvirt.test_lun_firmware_filesystem.FilesystemTest.test_immutable_hash_uses_verified_object_and_refuses_reopen_substitution"]` | 1 |
| fix-i2-green | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_filesystem"]` | 1 |
| fix-i2-red-corrected | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_filesystem.FilesystemTest.test_special_objects_refuse_without_data_open", "nova.tests.unit.virt.libvirt.test_lun_firmware_filesystem.FilesystemTest.test_mutable_snapshot_is_metadata_only", "nova.tests.unit.virt.libvirt.test_lun_firmware_filesystem.FilesystemTest.test_immutable_hash_uses_verified_object_and_refuses_reopen_substitution"]` | 1 |
| fix-i2-green-corrected | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_filesystem"]` | 0 |
| fix-i3-red | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_host.HostTest.test_provider_code_is_mandatory_before_daemon_start"]` | 1 |
| fix-i3-green | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_code", "nova.tests.unit.virt.libvirt.test_lun_firmware_host"]` | 0 |
| fix-i3-consumers | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_observer", "nova.tests.unit.virt.libvirt.test_lun_firmware_host.HostTest.test_provider_source_replacement_and_loaded_form_invalidate_runtime", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_actual_sql_disabled_remote_admission_and_firmware_startup", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_retained_inactive_firmware_resume"]` | 0 |
| fix-i2-i3-integration | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_code", "nova.tests.unit.virt.libvirt.test_lun_firmware_filesystem"]` | 1 |
| fix-i2-i3-integration-corrected | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_code", "nova.tests.unit.virt.libvirt.test_lun_firmware_filesystem"]` | 0 |
| fix-lint | `[".venv/bin/python", "-m", "flake8", "--isolated", "--select", "E,F,W", "--ignore", "E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,E402,E501,W503,W504", "nova/cmd/lun_firmware_observer.py", "nova/compute/device_mutation_contract.py", "nova/compute/guest_plan.py", "nova/compute/lun_startup.py", "nova/conf/libvirt.py", "nova/db/main/firmware.py", "nova/db/main/startup.py", "nova/objects/device_mutation.py", "nova/tests/unit/compute/test_lun_firmware_inputs.py", "nova/tests/unit/compute/test_lun_guest.py", "nova/tests/unit/compute/test_lun_local_power.py", "nova/tests/unit/compute/test_lun_target.py", "nova/tests/unit/objects/test_objects.py", "nova/tests/unit/virt/libvirt/test_lun_firmware_code.py", "nova/tests/unit/virt/libvirt/test_lun_firmware_config.py", "nova/tests/unit/virt/libvirt/test_lun_firmware_filesystem.py", "nova/tests/unit/virt/libvirt/test_lun_firmware_helper.py", "nova/tests/unit/virt/libvirt/test_lun_firmware_host.py", "nova/tests/unit/virt/libvirt/test_lun_firmware_observer.py", "nova/tests/unit/virt/libvirt/test_lun_firmware_protocol.py", "nova/tests/unit/virt/libvirt/test_lun_firmware_startup.py", "nova/tests/unit/virt/libvirt/test_lun_firmware_supervisor.py", "nova/virt/libvirt/config.py", "nova/virt/libvirt/driver.py", "nova/virt/libvirt/firmware_code.py", "nova/virt/libvirt/firmware_helper.py", "nova/virt/libvirt/firmware_host.py", "nova/virt/libvirt/firmware_observer.py", "nova/virt/libvirt/firmware_protocol.py", "nova/virt/libvirt/firmware_runtime.py", "nova/virt/libvirt/firmware_transport.py", "nova/virt/libvirt/lun_boot.py", "nova/virt/libvirt/lun_firmware.py", "nova/virt/libvirt/lun_guest.py", "nova/virt/libvirt/lun_topology.py", "tools/lun-firmware-observer/launcher.py", "validation/task-5e1c3/run.py"]` | 1 |
| fix-lint-profile | `[".venv/bin/python", "-c", "import pathlib,subprocess,sys; paths=pathlib.Path(\"validation/task-5e1c3/changed-python-paths.txt\").read_text().splitlines(); sys.exit(subprocess.call([sys.executable,\"-m\",\"flake8\",\"--select\",\"E,F,W\",*paths]))"]` | 1 |
| fix-lint-profile-corrected | `[".venv/bin/python", "-c", "import pathlib,subprocess,sys; paths=pathlib.Path(\"validation/task-5e1c3/changed-python-paths.txt\").read_text().splitlines(); sys.exit(subprocess.call([sys.executable,\"-m\",\"flake8\",\"--select\",\"E,F,W\",*paths]))"]` | 1 |
| fix-lint-final | `[".venv/bin/python", "-c", "import pathlib,subprocess,sys; paths=pathlib.Path(\"validation/task-5e1c3/changed-python-paths.txt\").read_text().splitlines(); sys.exit(subprocess.call([sys.executable,\"-m\",\"flake8\",\"--select\",\"E,F,W\",*paths]))"]` | 0 |
| fix-affected-cover | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_code", "nova.tests.unit.virt.libvirt.test_lun_firmware_config", "nova.tests.unit.virt.libvirt.test_lun_firmware_filesystem", "nova.tests.unit.virt.libvirt.test_lun_firmware_helper", "nova.tests.unit.virt.libvirt.test_lun_firmware_host", "nova.tests.unit.virt.libvirt.test_lun_firmware_observer", "nova.tests.unit.virt.libvirt.test_lun_firmware_protocol", "nova.tests.unit.virt.libvirt.test_lun_firmware_supervisor", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_retained_inactive_firmware_resume", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_retained_permission_refuses_before_effects", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_retained_config_drift_refuses_before_effects", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_retained_predispatch_drift_has_no_create", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_retained_running_to_inactive_has_no_create_authority", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_actual_stateful_firmware_startup", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_actual_stateless_firmware_startup", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_actual_firmware_refusal_precedes_first_effect", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_actual_sql_disabled_remote_admission_and_firmware_startup", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_loader", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_config", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_nss", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_descriptor", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_missing", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_empty", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_daemon", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_syscall", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_timeout", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_inode", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_uid", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_immutable", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_append", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_readonly", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_idmap", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_acl_drift", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_groups", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_nonce", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_peer_pid", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_incarnation", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_format", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_firmware_refusal_template_format", "nova.tests.unit.virt.libvirt.test_config.LibvirtConfigGuestTest", "nova.tests.unit.virt.libvirt.test_lun_topology", "nova.tests.unit.compute.test_device_mutation_contract", "nova.tests.unit.compute.test_lun_adoption.LunAdoptionIntegrationTest.test_adopted_existing_startup_and_connected_sources", "nova.tests.unit.compute.test_lun_firmware_inputs.FirmwareInputsTest.test_bios_with_cell_context_does_not_newly_capture_cell", "nova.tests.unit.compute.test_lun_stop.StopTest.test_actual_clean_stop_once_retains_all_resources"]` | 0 |
| fix-compile | `[".venv/bin/python", "-c", "from pathlib import Path; paths=Path(\"validation/task-5e1c3/changed-python-paths.txt\").read_text().splitlines(); [compile(Path(p).read_bytes(),p,\"exec\",dont_inherit=True,optimize=0) for p in paths]; print(\"Compiled\",len(paths),\"Python source files; no native execution\")"]` | 0 |
| fix-manifest | `["shasum", "-a", "256", "-c", "validation/task-5e1c3/source-sha256.txt"]` | 0 |
| fix-diffcheck | `["git", "diff", "--check", "0344133394b3096985c511b830b2ca34db2693ef"]` | 0 |
| fix-search-root-red | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_code.CodeTest.test_added_dependency_search_root_refuses"]` | 1 |
| fix-search-root-green | `[".venv/bin/python", "validation/run-unit.py", "nova.tests.unit.virt.libvirt.test_lun_firmware_code", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_actual_sql_disabled_remote_admission_and_firmware_startup", "nova.tests.unit.virt.libvirt.test_lun_firmware_startup.FirmwareStartupTest.test_retained_inactive_firmware_resume"]` | 0 |
| fix-lint-refresh | `[".venv/bin/python", "-c", "import pathlib,subprocess,sys; paths=pathlib.Path(\"validation/task-5e1c3/changed-python-paths.txt\").read_text().splitlines(); sys.exit(subprocess.call([sys.executable,\"-m\",\"flake8\",\"--select\",\"E,F,W\",*paths]))"]` | 0 |
| fix-compile-refresh | `[".venv/bin/python", "-c", "from pathlib import Path; paths=Path(\"validation/task-5e1c3/changed-python-paths.txt\").read_text().splitlines(); [compile(Path(p).read_bytes(),p,\"exec\",dont_inherit=True,optimize=0) for p in paths]; print(\"Compiled\",len(paths),\"Python source files; no native execution\")"]` | 0 |
| fix-manifest-refresh | `["shasum", "-a", "256", "-c", "validation/task-5e1c3/source-sha256.txt"]` | 0 |
| fix-diffcheck-refresh | `["git", "diff", "--check", "0344133394b3096985c511b830b2ca34db2693ef"]` | 0 |

### Correction local commit and handoff

Exact command: `git commit -m 'Fix firmware observer object and executed-code provenance'`.
Exit0;29 files changed,980 insertions(+),56 deletions(-).
Correction HEAD178546211a6fac24e4c4fbe8e27b17b3c8c06c50, parent
f5475f41769c4210d50b82d7705dff26c1f79104. Original full-review BASE unchanged.
Staged diffcheck before commit exited0. Post-commit `git status --short` is empty;
`git diff 0344133394b3096985c511b830b2ca34db2693ef..HEAD --check` exits0.
No source changes after commit. This full appended report and checkpoint are
local ignored .superpowers artifacts, consistent with the established handoff;
tracked exact ledger/selectors/result table/source manifests are committed.
I1–I4 correction is handed to root for full original-range independent review;
no self-acceptance or c4 release. Native/package/runtime and later owner gates
remain open as listed above.
