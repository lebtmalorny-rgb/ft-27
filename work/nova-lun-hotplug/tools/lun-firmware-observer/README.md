# Same-host firmware observer: local_file_dac_v1

This package supplies a pre-start libvirt supervisor, one authenticated Unix
observation operation, and a fixed Linux permission helper. It observes current
file-access eligibility for accepted same-host startup firmware. It does not
create/copy/chown/relabel NVRAM or prove future QEMU open/lock/I/O/guest boot.
The feature and supplied service configuration are disabled by default.

No component was installed or run on a real Linux host during this source task.
The native C build, syscall ABI and live libvirt/security qualification are
**UNRUN**, even when Python tests with fake external Linux peers pass.

## Actual installed chain

- Nova `PreparedGuest` calls `lun_firmware.observe` before builder effects.
  Its OVO lookup and the observer independently obtain protected startup inputs.
- `nova-lun-firmware-observer` loads ONLY
  `/etc/nova-lun-firmware/observer.conf`, initializes authenticated conductor RPC
  with direct SQL disabled, and starts fixed `/usr/sbin/virtqemud --config /etc/libvirt/virtqemud.conf`
  in foreground.
  It rejects an already-existing daemon socket; pidfile adoption is unsupported.
- `firmware_runtime.Runtime` pins readable configuration, local-files NSS,
  package/binary/library/parser artifacts and descriptor-directory identities
  before daemon exec. Successful libvirt driver initialization, socket peer PID,
  process starttime, boot ID, root and mount/user namespace identities bind the
  in-memory manifest. No post-start file hash can establish pre-start provenance.
- The supervisor listens ONLY on `/run/nova-lun-firmware/observer.sock`.
  The pre-provisioned directory must be root-owned mode0750 with group equal to
  the manifest's numeric Nova primary GID. The created socket is root-owned
  mode0660 with that group. SO_PEERCRED must report the pinned Nova UID/GID.
- Requests carry version/purpose, fresh 256-bit nonce, operation/owner,
  instance, topology revision/hash and boot hash. They carry no paths, commands,
  PIDs, namespace targets, arbitrary config or caller readiness booleans.
- The observer's fixed read-only `startup_firmware_inputs` OVO resolves current
  authority under the actual serving cell writer. Fresh InstanceMapping and
  HostMapping, actual DB URL/engine and exact writer bind are verified before
  protected inputs are consumed; no URL or credential is returned/logged.
- With a missing domain, protected accepted boot supplies the source identity.
  With an existing inactive domain, real UUID/XML/emulator/DAC/SMM observation
  must agree. No existing domain is invented from prepared XML.
- Unique current matching firmware JSON, loader/template and domain capabilities
  bind selection. This proves current qualified selection, not which historical
  descriptor filename was originally used.
- The root-only `/usr/libexec/nova-lun-firmware-probe` receives only three possible
  already-authorized roles over stdin. It has no socket, shell, arbitrary command
  or PID/namespace interface, and must never be setuid/setgid or file-capable.
- Fresh replies are authenticated and nonce-validated. PreparedGuest compares
  stable resource/config/principal/incarnation identity, excluding operation
  phase revision. Nonces are never sealed as resource identity. Normal mutable
  NVRAM bytes/size/mtime/ctime are not immutable fingerprints; nonempty is checked
  before, within and after each probe. Immutable files are hashed.

## Native ABI and source profile

Build dependencies: C11 compiler, libc, Linux >=6.8 UAPI and syscall-number
headers; no libcap or JSON C library. Production Python dependencies are the
existing Nova runtime (including oslo.messaging and libvirt-python), packaged
as a qualified CPython3.11 source tree. The Python
fstatfs layout is explicitly Linux x86_64; all other native ABIs refuse.

Build/install into a package staging root, **not into a live host**:

```
make -C tools/lun-firmware-observer
make -C tools/lun-firmware-observer DESTDIR=/packaging/stage \
  PYTHON_TREE=/qualified/package/python install
```

These commands were not run on the macOS development host. Package the matching
Nova source package and its dependencies in PYTHON_TREE before staging. The
Makefile copies that tree to `/usr/lib/nova-lun-firmware/python` and installs
the fixed source launcher `/usr/libexec/nova-lun-firmware-observer.py`. It does
not fetch/install dependencies. The example systemd unit is not enabled and
has no Install section. It invokes exactly `/usr/bin/python3.11 -I -B -S`
followed by that launcher, with no arguments. A generated console-script shim
is not supported. A Kolla package must use the same fixed invocation as its
explicit pre-start supervisor instead of separately starting virtqemud;
no adjacent Kolla source is modified by this package.

Probe ABI `NVFWP001` is network-order uint32 framing on inherited stdin: magic8,
UID/GID/group-count/role-count, sorted exact group IDs, then role-index/path-size/
UTF-8 path per role. Role indices are loader0/template1/nvram2. At most256 groups,
3 roles, 4095 path bytes. The fixed executable is invoked with no argv options,
empty environment, cwd `/`, close_fds, a3-second parent deadline and2-second
worker alarm. Output is bounded JSON metadata; no file content or secret bytes.

The worker clears ambient/retained capabilities; sets supplementary groups,
all UID/GID variants and verifies fs IDs and capability sets. It resolves each
full absolute path using openat2(O_PATH|O_CLOEXEC,
RESOLVE_NO_SYMLINKS|RESOLVE_NO_MAGICLINKS), obtains statx unique mount identity,
uses statmount for IDMAP/readonly/filesystem checks, then calls the actual
faccessat2(fd,"",R_OK[|W_OK],AT_EMPTY_PATH|AT_EACCESS). It never uses libc fallback,
root os.access, mode-bit permission simulation, O_RDWR, lock/write/repair probes.
All ancestors are resolved under dropped credentials; no root-opened directory
FD is inherited. Regular resource mounts currently support ext4 and XFS.

Linux v6.8 statmount returns MOUNT_ATTR_IDMAP via is_idmapped_mnt; mountinfo alone
is not used to infer its absence. Missing syscalls/flags/masks refuse. NVRAM
append/immutable/compressed/encrypted attributes and readonly mounts refuse.
Kernel ACL/search decisions are real syscall outcomes at runtime, not Python
mode arithmetic. Optional QEMU CAP_SYS_RAWIO is omitted by the stricter regular-
file probe; no DAC-bypass capability is retained.

Qualified source identities are libvirt v10.0.0, QEMU v8.2.0 and Linux v6.8
(or an independently reviewed build matching these exact semantics). The manifest
must include distro patches, compiler/package/parser/default provenance in the
external qualification record and pin the corresponding deployed artifact bytes.
A string containing an upstream version is not evidence of a matching build.
The running libvirt and QEMU API versions are checked; artifact digests must
match the build's qualified manifest. This repository contains no fabricated
production digest allowlist.

The strict qemu.conf subset accepts explicit user/group/security_driver and
source-known namespace/ownership/confinement fields. Unknown active fields
refuse. This profile accepts an already-qualified no-MAC system; it never tells
an operator to disable security. The observed kernel LSM list must be the
capability/Yama baseline only and daemon/supervisor inherited Seccomp must be0.
Unknown/hidden policy, SELinux/AppArmor/Smack/TOMOYO/Landlock/BPF-LSM/integrity
modules refuse. Ordinary libvirt private /dev namespace behavior remains on.
Paths are canonical, symlink-free regular files outside /dev, /proc, /sys,
/run, /var/run and /var/lib/libvirt/qemu scratch trees. Custom namespace/user
mapping, hooks or executable privilege overrides are outside this profile.

BIOS uses the real no-file branch. Stateless UEFI requires its loader and
selected descriptor, without invented NVRAM/template. Stateful UEFI requires
existing nonempty raw NVRAM and the selected raw template, reset=false. For the
qualified libvirt10.0 profile, present `templateFormat` refuses (introduced in
10.10); raw template format comes from the pinned descriptor. Generic config
roundtrip support for the attribute does not enable it in this profile. Accepted
raw content is mutable; there is no vendor-header or content-hash requirement.

## Required deployment inputs and lifetime pins

Provision these inputs only as part of separately authorized packaging and host
qualification. No credential generation, mount change or installation is done
by the observer:

1. A matching root-owned read-only configuration/artifact view for the whole
   daemon incarnation. virtqemud.conf, qemu.conf, passwd/group/nsswitch must be readable and
   pinned before exec. passwd/group backends must be exactly `files`. Both known nscd socket
   paths must be absent; actual NSS results must match pinned local account
   entries and supplementary memberships.
2. Replace the invalid placeholders in `profile.json.example`. Pin exact
   SHA256 and file metadata for virtqemud.conf, qemu.conf, `/etc/passwd`, `/etc/group`,
   `/etc/nsswitch.conf`, virtqemud, QEMU, native helper, observer interpreter,
   every actually mapped daemon/observer shared library, kernel config,
   all selected firmware descriptors and immutable loader/template artifacts,
   provider/parser/package Python sources, observer.conf and broker trust files.
   The source/build qualification record is owned by the package maintainer;
   do not generate it by adopting an already-running daemon's files.
3. Pin BOTH `/usr/share/qemu/firmware` and `/etc/qemu/firmware` as root-owned
   read-only directories. The manifest descriptor list must exactly match all
   their JSON filenames. A new/removed descriptor or directory replacement
   invalidates readiness.
4. Dedicated least-privilege broker service credentials with access to the
   intended cell's conductor object RPC; authenticated RabbitMQ TLS, pinned CA
   and hostname verification are mandatory. Optional client certificate/key
   paths must also be pinned. observer.conf is root-readable0600. No service
   credentials or connection URLs traverse the Unix protocol.
5. Exact compute service host, actual libvirt hostname/node, verified cell UUID,
   and numeric Nova UID/primary GID for Unix peer authentication. The prospective
   QEMU UID/GID/groups are independently resolved from pinned qemu.conf and NSS
   using the libvirt algorithm; Nova's credentials are not permission evidence.
6. Provision `/run/nova-lun-firmware` with the directory ownership above. Existing
   socket paths and existing libvirt daemon sockets are refusals. No automatic
   stale-process adoption or filesystem/resource repair is provided.

Only after the separately authorized native qualification may an operator enable
`[libvirt] lun_firmware_observer_enabled=true` in Nova and the pinned observer
configuration and arrange this supervisor before libvirt startup. Changes to
configuration/NSS/profile or daemon/namespace identity invalidate the incarnation;
there is no reload-based retroactive certification. No start/reboot/terminal boot
publication capability is supplied by this package.

Mandatory next gates remain task-7 firmware host qualification, c4 first-attach
boot producer/capability gate, and d/e native lifecycle settlement and atomic
terminal boot/anchor publication. No local fake-peer test satisfies those gates.

## Explicit source-conditioned configuration

This version requires explicit `namespaces=["mount"]` and `remember_owner`
(0 or1) in the already-qualified pinned qemu.conf. Their upstream defaults depend
on runtime availability and build options, so the parser does not invent either.
Privileged dynamic ownership defaults to1; configured default confinement
 defaults to1 and require confinement defaults to0. The selected none manager
clears its own default-confined flag; require-confined1 refuses. These observations
are supported by [v10 qemu configuration source](https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_conf.c)
and [security manager source](https://github.com/libvirt/libvirt/blob/v10.0.0/src/security/security_manager.c).
They are qualification bounds, not instructions to change security settings.

The name/number parser follows libvirt's name-first resolution and `+number`
syntax; it resolves the resulting UID again for the passwd name/primary GID,
then obtains supplementary groups and adds the configured GID. Pinned local
files and libc results must agree. The implementation is bound to
[v10 virGetUserID/virGetGroupList](https://github.com/libvirt/libvirt/blob/v10.0.0/src/util/virutil.c).

The retained inactive-domain resume path uses a private operation-bound evidence
carrier, captures protected guest_inputs before observation, and rechecks before
connection restoration and resume dispatch. Its native closure only verifies
that checked local carrier; no conductor/provider call runs inside it. An initial
running-domain observation cannot become create authority if it becomes inactive.
BIOS retained-domain behavior remains on the no-file branch.

## Mandatory executed Python package association

The supported deployment is CPython3.11, optimization0, source files loaded by
the exact `SourceFileLoader` class. The fixed launcher runs with `-I -B -S`: `-S`
excludes system site/.pth processing, which `-I` alone does not exclude. It adds
only `/usr/lib/nova-lun-firmware/python` to the isolated interpreter's standard
library search path. The launcher retains that original isolated stdlib path
tuple; runtime requires the exact fixed root plus that tuple, refusing later
additional or reordered search roots. The package tree must contain Nova and its already-qualified
dependencies; the OS standard library remains at its qualified interpreter
location. Frozen/builtin startup code belongs to the pinned interpreter build.
Zip imports, sourceless packages, custom loaders, altered flags or invocation,
preloaded parser modules and incomplete/ambiguous capture refuse. No environment
PYTHONPATH, request path or runtime import option selects a package.

Mandatory own modules (all retain their actual executing top-level CodeType):
`nova.cmd.lun_firmware_observer`, `nova.compute.device_mutation_contract`, and
`nova.virt.libvirt.{firmware_code,firmware_protocol,firmware_transport,
firmware_runtime,firmware_observer,firmware_host,firmware_helper,lun_boot,
lun_topology,config}`. The fixed launcher is mandatory too.

The launcher captures exactly these external Python parser modules during
single-threaded bootstrap: `re`, `re._compiler`, `re._parser`, `re._constants`,
`re._casefix`, `json`, `json.decoder`, `json.encoder`, `json.scanner`, `ast`,
`fnmatch`, `oslo_serialization.jsonutils`, `oslo_utils.strutils`,
`oslo_utils.uuidutils`. Its temporary profile hook records the real `<module>`
call frame's code and globals and is removed in `finally`, before service work.
A module imported elsewhere or a failed hook cannot supply a missing capture.

Runtime requires every actual canonical source origin in profile.artifacts and
checks spec/loader/file/co_filename agreement and actual globals association. It
compiles pinned verified bytes with flags0, dont_inherit=True, optimize0 and
compares the actual retained complete CodeType. Matching cached bytecode only
passes if that executed code equals the pinned source compilation; a source
filename alone is insufficient. Pins and code associations are rechecked before
each observation. lxml.etree, _json, native regex/interpreter and other mapped
objects are checked using actual maps device/inode against the pinned files;
multiple mapping segments cannot hide conflicting objects at one path.

These are source producer checks, not an installed-package attestation from
this development host. Tests execute actual module code and compilation but
fake the external filesystem, process/flags and native peers. Installed fixed
launcher, source layout, Linux object/credential checks, build and runtime remain
UNRUN pending task7 qualification. No security policy changes are prescribed.

Resource inspection first resolves O_PATH descriptors and proves a regular
object. Mutable NVRAM is metadata-only. Immutable hashing reopens the held
regular object through its checked `/proc/self/fd/N` identity, compares metadata
before reading, and checks stability after reading. Metadata xattrs use that
checked proc descriptor path because fgetxattr does not support O_PATH. FIFO,
device, socket and symlink forms refuse before a normal data open or helper.
