# Task 5e1c: concrete inactive same-host firmware profile

Preparation only, after root selected observer A alongside libvirt. No source,
tests, index, HEAD, adjacent Kolla files or previous reports were changed.
No tests, native/sysfs/cloud/power operations or child agents were run.
Official tagged source downloads were read as documents under
`/tmp/lun-firmware-libvirt10`; they are not installed-host observations.

**Decision: a finite DAC-only existing-file provider is implementable**, provided
one explicitly qualified host/container profile supplies daemon-loaded config
provenance and demonstrates absence of relevant inherited MAC restrictions.
It does not require a generic security platform or launching a trial VM.
The supplied PVS templates alone do not qualify that profile. The missing
packaging seam is a fixed libvirt-launch wrapper plus observer in the libvirt
container, with a lifetime-stable config/NSS manifest and a restricted Unix
protocol. A wrapper added after the running daemon started cannot attest its
loaded configuration retroactively.

The implementation can be split into c1 pure preparation/boot-anchor and c2
observer packaging before d/e. That split does not waive the real same-host
UEFI positive requirement or authorize native deployment in this session.

## 1. Exact libvirt 10/QEMU 8.2 findings

All libvirt links below are tag **v10.0.0**, QEMU links **v8.2.0**. Distro
patches/build options must be compared during qualification.

### `security_driver="none"` does not stop DAC credential changes

`qemuSecurityInit` adds the configured/autoprobed security manager, then
unconditionally appends DAC for the privileged system driver, using configured
UID/GID and independent dynamic-ownership/mount-namespace flags.
`none` therefore is not equivalent to running QEMU as root, disabling DAC,
or disabling namespaces. [qemu_driver.c:253-319](https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_driver.c#L253)

The shipped template explicitly says DAC remains enabled. It separately
documents user/group, dynamic ownership, owner remembering and mount namespace.
[qemu.conf.in:478-533](https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu.conf.in#L478)

The `none` manager changes its default-confined flag and rejects
require-confined; it does not disable the kernel's LSMs or inherited container
restrictions. [security_manager.c:175-209](https://github.com/libvirt/libvirt/blob/v10.0.0/src/security/security_manager.c#L175)
The no-op driver's callbacks cannot remove confinement inherited independently
of libvirt. [security_nop.c](https://github.com/libvirt/libvirt/blob/v10.0.0/src/security/security_nop.c)

This is source behavior, **not a recommendation to set `none` or disable LSM**.
The profile can accept an already observed/autoprobed no-MAC manager only when
the operating-system evidence independently meets the conditions below.

### Exact credentials and supplementary groups

For QEMU launch, `qemuProcessLaunch` calls
`virSecurityManagerSetChildProcessLabel` through the qemu-security macro;
DAC resolves the domain DAC label when present, otherwise the configured
UID/GID, then sets the command UID/GID. Its child-label path does not simply
inherit nova/libvirt groups.
[qemu_process.c:7725-7744](https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_process.c#L7725),
[security_dac.c:340-378,2278-2299](https://github.com/libvirt/libvirt/blob/v10.0.0/src/security/security_dac.c#L2278)

`virExec` calls `virGetGroupList(cmd->uid, cmd->gid)` before forking. That helper
uses the selected UID's passwd entry and `getgrouplist` with its passwd primary
GID, then adds the configured command GID if missing. Thus the result is not
necessarily just `[configured_gid]`; primary and supplementary groups matter.
[vircommand.c:738](https://github.com/libvirt/libvirt/blob/v10.0.0/src/util/vircommand.c#L738),
[virutil.c:878-936](https://github.com/libvirt/libvirt/blob/v10.0.0/src/util/virutil.c#L878)

The child then runs the pre-exec hook/security transition and
`virExecCommon`/`virSetUIDGIDWithCaps`: set real/effective GID, supplementary
groups, real/effective UID, with capability handling. For nonroot UID the
capability setup clears existing capabilities before adding explicitly requested
ones. The QEMU raw-I/O path can request `CAP_SYS_RAWIO`; it is not DAC override.
[vircommand.c:436-464,885-916](https://github.com/libvirt/libvirt/blob/v10.0.0/src/util/vircommand.c#L436),
[virutil.c:950-975,1166-1290](https://github.com/libvirt/libvirt/blob/v10.0.0/src/util/virutil.c#L1166),
[qemu_process.c:5132-5178](https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_process.c#L5132)

Consequently, the observer must resolve names/NSS in libvirt's actual container
and reproduce this algorithm. Current groups of the Nova client, observer or
libvirt parent do not establish prospective QEMU groups. `NoNewPrivs=0` also
does not prove absence of Landlock: a privileged process can install a ruleset
with CAP_SYS_ADMIN. [Linux Landlock syscall source:431-501](https://github.com/torvalds/linux/blob/v6.8/security/landlock/syscalls.c#L431)

### Namespace and current-file effects

The privileged driver's mount namespace defaults on when supported. The
pre-exec hook unshares a mount namespace; the helper changes propagation to
slave and the QEMU namespace code reconstructs `/dev` and its preserved mounts.
It does not change UID/GID selection.
[qemu_conf.c:275-280](https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_conf.c#L275),
[qemu_process.c:3030-3069](https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_process.c#L3030),
[virprocess.c:1436-1451](https://github.com/libvirt/libvirt/blob/v10.0.0/src/util/virprocess.c#L1436),
[qemu_namespace.c:735-855](https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_namespace.c#L735)

The namespace population includes loader/NVRAM candidates, but materialized
items are restricted to the `/dev/` subtree; symlink traversal can lead there.
This permits a bounded source-qualified path-equivalence case for regular files
outside `/dev` and outside namespace scratch paths, with no symlinks. Do not
claim a nonexistent future namespace inode already equals the observer's.
[qemu_namespace.c:612-635,1288-1314](https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_namespace.c#L1288)

For existing local NVRAM and reset=false, `qemuPrepareNVRAM` returns before
template copying. Missing file/reset follows the rewrite path and is excluded
from this provider. [qemu_process.c:4541-4593](https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_process.c#L4541)

Dynamic ownership is separate. DAC labeling includes NVRAM; it may record
ownership xattrs and invoke chown even when selected owner IDs already match.
The preflight must not call that labeling path or rely on it to repair access.
If enabled, those later operations belong to the accounted native start body.
[security_dac.c:733-802,2132-2152,2215-2220](https://github.com/libvirt/libvirt/blob/v10.0.0/src/security/security_dac.c#L733)

### Loaded configuration is not the current config filename alone

Driver initialization creates config, loads `<configBaseDir>/qemu.conf`, validates
it and sets defaults. An unreadable file causes the loader to keep defaults;
manifest verification must exclude that branch. The v10 state-reload path shown
reloads domain XML using the existing config object; it does not reload qemu.conf.
[qemu_driver.c:597-609,952-966](https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_driver.c#L597),
[qemu_conf.c:1087-1103](https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_conf.c#L1087)

## 2. One finite positive profile: `local_file_dac_v1`

This is a proposed **evidence profile identifier**, not a public enabled/ready
boolean. Its validator evaluates every condition. No automatic security or host
configuration changes are part of discovery or preparation.

**Process/config identity.** Privileged local system libvirt10 and QEMU8.2,
packaged source/build identity known; fixed observer shares libvirt's actual
root/mount/user namespace and executable/runtime configuration view. Nonroot
QEMU numeric UID/GID; domain DAC label is absent or resolves exactly to the
manifest's selected principal. Reject differing per-domain/per-resource DAC
overrides in v1. Resolve supplementary groups exactly as above. Restrict NSS to
the qualified local-files backend; freeze/hash passwd, group and nsswitch inputs
for the daemon/profile lifetime and recheck per observation. Remote/dynamic NSS
is outside v1, not silently replaced with a cached list.

**No relevant MAC/inherited filter ambiguity.** Observe the actual kernel LSM
inventory and process security state in the real host/container context. The
minimum qualified case has no active file-confining SELinux, AppArmor, Smack,
TOMOYO, Landlock, BPF-LSM or integrity policy affecting these operations. Merely
reading `unconfined`, `security_driver=none`, container `privileged=true`, or a
zero NoNewPrivs bit is insufficient. For the narrowest first implementation,
require the active LSM inventory to contain only the qualified capability/Yama
baseline (Yama restricts ptrace, not these file permissions); reject unknown or
additional modules rather than trying to prove arbitrary policy absence.
[Yama's registered hooks](https://github.com/torvalds/linux/blob/v6.8/security/yama/yama_lsm.c#L430)
Require inherited Seccomp=0 for daemon/observer launch lineage. This does not
require removing QEMU's own known sandbox: its v8.2 filter is allow-by-default
with a finite syscall denylist, not a path/DAC policy; validate the exact launch
settings/binary and source-qualified file syscalls.
[QEMU8.2 sandbox implementation](https://github.com/qemu/qemu/blob/v8.2.0/system/qemu-seccomp.c#L125)

This deliberately narrow eligibility test must **refuse an existing enforcing
host**, not tell the user to disable its security modules. If no available test
host naturally meets the profile, runtime qualification is still outstanding.
An LSM inventory unavailable or masked inside the container is missing evidence,
not an empty inventory. Kernel build/boot policy and absence of later security
module changes are part of the qualified supervisor boundary.

**Capabilities/exec identity.** QEMU/worker numeric real/effective/saved/fs IDs
must be equal to the selected nonroot IDs and groups must match. No DAC-bypass
capabilities. The only optional launch capability allowed by v1 is the source
identified `CAP_SYS_RAWIO` for an admitted LUN/raw-I/O configuration; mirror the
known set or validate that dropping this non-file-permission capability is an
equivalent stricter probe for regular files. Reject any CAP_DAC_OVERRIDE,
CAP_DAC_READ_SEARCH or unrecognized addition. QEMU and probe binaries must not
be setuid/setgid or file-capability executables. No arbitrary QEMU command-line
injection, external libvirt hooks or privilege/namespace-altering wrappers.

**Namespace equivalence.** Retain the existing normal libvirt private mount
namespace; do not disable it for the profile. Record parent mount/user namespace
and root identities plus mount topology for the exact resources. v1 accepts
only normal source-qualified mount namespace setup above. Firmware paths must
be absolute, canonical, symlink-free, regular files, outside `/dev`, proc/sys
magic paths and all libvirt namespace scratch locations. Their mount/ancestor
objects must remain unchanged across observation and pre-use revalidation.
For these paths, the source-defined `/dev` transformation preserves the relevant
filesystem view. A later actual QEMU observation during qualification must
confirm that projected equivalence; the absent future namespace is not faked.
Unknown custom mount/user namespace behavior or idmapped mounts refuses v1.

**Existing resources only.** Bind instance/host/node, current winning owner,
topology revision/hash, accepted descriptor and protected source-domain identity.
Use the saved exact loader/template/NVRAM selection, not a different cached
firmware selection. Read/hash immutable loader and template with file identity
and approved metadata digest. Stateful UEFI requires an existing nonempty raw
regular-file NVRAM, configured raw format/default raw as qualified for this
source pair, owned by selected QEMU UID/GID, and no reset/copy/creation. Reject
network/block NVRAM, backing chains, encrypted/compressed/special storage and
unsupported formats for v1. Qualify local POSIX filesystems; NVRAM must not be
append-only/immutable or on a read-only mount. Loader/template may be read-only.
Do not hash mutable NVRAM contents; bind device/inode/mount/file-type/format and
ownership/access. Template read access is explicitly checked even though the
existing-NVRAM start branch should not copy it.

Dynamic ownership may retain its existing configured value. With true, current
NVRAM owner must already match and current access must already pass; future
chown/xattr work is not readiness proof. Record the value for later native
accounting. With false, the same current-access checks apply. No chown/relabel
or template rewrite occurs in this provider.

## 3. Deterministic read-only permission probe

Use a fixed native helper, not a shell or Python running with ambient root
permissions. It is passed only a checked instance/domain operation binding and
the three exact descriptor resource roles; no arbitrary PID/namespace/path
service. The supervisor derives/validates those paths against the protected
current domain and firmware descriptor. A caller cannot substitute a path.

1. Verify daemon incarnation, frozen config/NSS/profile evidence, parent
   namespace identities and current session binding. Snapshot metadata/mount
   evidence. Fork a bounded probe worker in the same qualified namespace/root.
2. Set selected primary GID and the complete computed groups; set all UID/GID
   variants and fs IDs to the selected values; remove DAC-bypass capabilities
   and verify actual IDs/groups/caps before touching the target paths. Do not
   retain root-opened directory descriptors which bypass ancestor traversal.
3. From the real root under those credentials, use `openat2(AT_FDCWD, absolute,
   O_PATH|O_CLOEXEC, RESOLVE_NO_SYMLINKS|RESOLVE_NO_MAGICLINKS)` for each role.
   Full path lookup checks ancestor search permissions; no symlink or magic-link
   substitution is allowed. Confirm the resulting object is the exact expected
   regular file with fstat/statx, including mount ID and expected device/inode.
4. Call the real kernel `faccessat2(fd, "", mode,
   AT_EMPTY_PATH|AT_EACCESS)` on that exact O_PATH object: R_OK for immutable
   loader/template; R_OK|W_OK for NVRAM. Do not use libc fallback emulation,
   `os.access` as root, or hand-written owner/mode checks. Require kernel support;
   unavailable syscall/flags is an unsupported profile, not a success.
5. The kernel evaluates ACLs, selected credentials, inode permissions and
   read-only mounts. Additionally reject NVRAM append-only and immutable file
   attributes using supported read-only statx/ioctl evidence; append-only is
   not adequately represented by a simple W_OK permission result. No O_RDWR
   open, write, truncate, chmod/chown, xattr mutation, flock or repair operation
   is used to test access. Immutable-file hashing is a separate read operation;
   mutable NVRAM hashing is prohibited.
6. Repeat identity/mount/config/NSS checks; record fixed success or typed refusal
   with errno/check identity, never secret file data. The later native owner
   must re-observe immediately before actual use. Resource replacement, ACL or
   readonly-state changes between observation/use are conflicts.

Kernel source evidence for this method: `do_faccessat` accepts AT_EACCESS and
AT_EMPTY_PATH, calls `inode_permission`, then explicitly checks readonly mounts
without doing a write. The kernel itself notes the access check is inherently
racy. [Linux6.8 fs/open.c:462-529](https://github.com/torvalds/linux/blob/v6.8/fs/open.c#L462)
`generic_permission` uses POSIX ACL handling; `inode_permission` rejects
immutable writes and invokes remaining security hooks.
[Linux6.8 fs/namei.c:298-444,504-539](https://github.com/torvalds/linux/blob/v6.8/fs/namei.c#L504)
Linux6.8 is the inspected example implementation, not an assertion about the
user's host kernel. Its corresponding deployed kernel/backports are a gate.

This result proves current qualified **file-access eligibility**, not that a
later QEMU open/lock or guest boot must succeed. QEMU's real file backend opens
with selected read/write flags and performs further checks; do not claim that
the read-only probe establishes lock availability, I/O health or future writes.
[QEMU8.2 file-posix.c:515-530,591-708](https://github.com/qemu/qemu/blob/v8.2.0/block/file-posix.c#L591)
Actual native define/create and settlement remain d/e obligations.

## 4. Smallest packaging/config-loaded evidence seam

Package proposed files only in the independent Nova working clone, for example
`tools/lun-firmware-observer/`: fixed supervisor/launch wrapper, fixed C helper,
Unix client/schema, and an integration example. No adjacent Kolla edits or
deployment are requested by this preparation.

The wrapper must be installed **before** the qualified libvirt daemon starts:

* Bind a non-daemonizing supervised libvirt process PID/starttime/boot identity,
  executable and loaded-driver/library package identity to the manifest. A
  pidfile alone is insufficient. Existing daemon adoption is not supported v1.
* Fix the actual configBaseDir and qemu.conf bytes/inode in a root-owned,
  lifetime read-only configuration view; verify it is readable by the daemon
  and driver initialization succeeds. Include built-in defaults/build identity
  and all relevant parsed fields: user/group, security managers/default/required
  confinement, dynamic ownership/remembering and namespaces. Pin the local
  NSS inputs used for name/group resolution. Hashing a mutable file once before
  exec without pinning it is insufficient.
* Start the observer in the same root/mount/user namespace and bind its identity
  to that daemon. Expose one root-owned restricted Unix socket on shared `/run`;
  use peer credentials, fixed operation/request schema, nonce and incarnation.
  It does not accept commands, arbitrary process IDs, namespace targets or paths.
* On daemon restart, config/NSS mutation, namespace/security-profile change,
  observer restart without validated parent binding or version mismatch,
  invalidate readiness. Reconfiguration requires a new qualified incarnation.

This wrapper does not read a public libvirt API containing all parsed qemu.conf
values: no such interface was found in this inspected chain. It establishes
loaded-config provenance by controlled startup with a pinned readable config,
known binary/parser/defaults and successful driver initialization. That is the
precise missing seam. If deployment cannot provide it, the observer must return
`unqualified_daemon_configuration`; neither rereading qemu.conf nor using root
can repair that evidence gap.

## 5. Runtime qualification gates and release answer

Required before claiming actual positive support on a host:

* Installed libvirt10/QEMU8.2/kernel build matches qualified sources and helper
  syscall behavior; numeric identities/groups, mounted NSS/config view and
  actual daemon incarnation verified.
* DAC-only kernel/process/container evidence passes without changing LSM policy;
  no inherited unknown seccomp/Landlock/exec confinement. Source PVS `nova` user
  names and privileged flags are not evidence that this gate passes.
* Real stopped-state probe succeeds for an existing same-host BIOS and stateful
  UEFI fixture; loader/template/NVRAM paths bind to libvirt's namespace, not
  nova-compute's potentially different `/usr/share`.
* Permission negatives include missing directory search, supplementary-group
  differences, ACL denial, read-only bind mount, append-only/immutable NVRAM,
  inode/path substitution and stale daemon/config/NSS/owner. These must refuse
  before allocation/storage/native work in the actual builder flow.
* Later authorized lifecycle test verifies actual spawned credentials, relevant
  namespace path equivalence, existing NVRAM preservation, native result and
  terminal boot publication. Source preparation/fake-peer tests alone cannot
  satisfy this gate. No such runtime actions occurred here.

**Root disposition needed:** accept this finite `local_file_dac_v1` evidence
profile and the pre-start wrapper/config/NSS provenance seam for c2 packaging.
No further broad observer-option choice is needed. If qualification on the
available host fails because its security profile is enforcing/unknown, retain
that concrete refusal; do not weaken it or represent all UEFI as unsupported.
Supporting that different host profile would require a separate concrete MAC
provider and is not solved by this DAC-only implementation.

Documentation fetch accounting: official v10 source `qemu.conf.in` succeeded.
Two initially guessed source paths (`QEMU util/seccomp.c`, libvirt
`qemu_prepare.c`) returned 404 and were not retried; the actual QEMU file is
`system/qemu-seccomp.c`, and `qemuPrepareNVRAM` is in `qemu_process.c` above.
No unavailable Context7 fetch or previously failed qemu.conf URL was repeated.
