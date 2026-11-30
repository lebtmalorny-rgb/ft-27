# Root NFS needed-mount source disposition after1272

Mounted-retention/registry work is released in ENDbrief. Needed native mounting
and last-user unmount are still required, not released by the pure graph tests.
No native NFS/device/process/service operation was executed during this read.

## Source and boundary

Fetched official upstream source tar only:
https://www.kernel.org/pub/linux/utils/nfs-utils/2.6.4/nfs-utils-2.6.4.tar.xz
SHA256 01b3b0fb9c7d0bbabf5114c736542030748c788ec2fd9734744201e9b0a1119d
Downloaded /tmp/lun-nfs-utils-2.6.4.tar.xz; selectively extracted mount/support
source to /tmp/lun-nfs-source.5U4Cwp/nfs-utils-2.6.4. This is a source candidate,
NOT evidence that target compute contains this binary/build/configuration.
Context7 lookup failed (fetch failed); primary upstream source used instead.
GitHub tag raw sources are also accessible, but local line numbers below refer
to the official release tar, not a silently interchangeable web/tag snapshot.

## Unmodified helper does not provide one mount send

- utils/mount/stropts.c1098+ nfsmount_fg calls nfs_try_mount inside a loop.
  timeout is time(NULL) + retry_minutes*60 (153+), and the loop stops only for
  time(NULL) > timeout. Thus retry=0 is NOT a source proof of exactly one call:
  a failure within the same second can enter again. There is also an EBUSY plus
  current mountpoint branch returning success, which does not prove own effect.
- stropts.c868+ nfs_try_mount_v4 iterates resolved addresses after selected
  errors. 904+ nfs_autonegotiate can retry lower minor versions and v3 fallback.
  Explicit V_SPECIFIC avoids version fallback, not the outer foreground loop.
- stropts.c1250+ chooses background mode from bg/fg; the non-libmount and
  libmount mains subsequently daemonize after EX_BG (mount.c534+ and
  mount_libmount.c416+). A foreground process exit alone cannot retire a bg
  worker. Fixed process wrappers must not permit that branch.
- V3 lock verification calls start_statd (stropts.c321+). network.c778+ can
  fork/exec START_STATD. A prior daemon-present observation cannot by itself
  exclude that later branch. Changing an existing lock policy to nolock merely
  to avoid it would change compatibility semantics.
- NFS4 addr/clientaddr handling and network operations must still be traced;
  helper process launch is not equivalent to a bare mount syscall.

## Build/config options are inputs, not fixed by the version string

configure.ac169+ defaults to the non-libmount main, with an optional libmount
build; mountconfig is enabled unless explicitly disabled (211+).
mount_config.h reads /etc/nfsmount.conf via conf_init_file when MOUNT_CONFIG is
enabled. configfile.c295+ merges mount-point, server and global options.
mount_libmount.c379+ applies fstab then nfsmount.conf before preparing the mount,
and finalizes mount/mtab state afterward. No generic argv/environment shortcut
has yet been qualified to remove these inputs while preserving ordinary policy.
No claim of complete transitive configuration/dependency closure is made here.

Nova's actual NFS backend emits configured -o plus CI data.options split on
spaces (volume/nfs.py40+). The generic host-mount path ensure_tree + fs.mount
also accepts post-error mounted state, and generic unmount retries. These bodies
cannot become a new fixed one-effect leaf just by wrapping native_call around
the whole method. Existing ordinary paths must not be globally disabled.

## Current disposition

Do not label unmodified mount.nfs with fg,retry=0 as a qualified one-send helper.
Do not run it, install/patch system binaries, start statd, or change host config.
Root continues source work on a finite explicit native path or a separately
qualified single-attempt helper; either needs explicit configuration/transport/
security/kernel/namespace closure and settled-result checks. No direct kernel
option parser is released merely because the generic helper is unsuitable.
Both needed mount and last-user unmount remain open original D2 rows; author
continues independently with released mounted-retention, exact public output
and restoration contracts.

## Initial direct-kernel candidate read, not a release

Fetched Linux v6.8 fs/nfs/fs_context.c and fs/nfs/nfs4super.c through the
kernel.googlesource upstream mirror after raw.githubusercontent returned429.
Local /tmp/lun-nfs-source.5U4Cwp/linux-6.8-nfs-fs_context.c SHA256
ea5a1e2a870586bdef77ce4ab9cda35ee6026ece962e7af4cd13395329562766;
linux-6.8-nfs4super.c SHA256
86be569ee76db49e578e9dd6fe11a21586bd8f9399410a295252138bf3b5b1ab.
Primary paths:
https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/+/refs/tags/v6.8/fs/nfs/fs_context.c
https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/+/refs/tags/v6.8/fs/nfs/nfs4super.c

fs_context.c1030+ explicitly assigns DNS, fg/bg and retry policy to userspace;
1383+ validates supplied server address/protocol/version, derives port, parses
host:path and calls get_nfs_version (which still needs module/dependency closure).
1496+ dispatches the selected protocol's try_get_tree. The kernel route could
avoid the unmodified helper's foreground replay, but its exact text-options and
configuration-equivalence proof has not been completed.

nfs4super.c142+ creates a temporary root mount and walks the export with
mount_subtree under referral-loop protection;216+ invokes this from
nfs4_try_get_tree. Thus a direct mount syscall is NOT evidence of no internal
NFS client/referral/dependency effects. DNS/idmap initialization also appears
in module setup. Remaining source needs include exact protocol/version/security
selection, DNS/address inputs, NFS3 lock/statd obligations, NFS4 referrals and
kernel namespace/publication settlement. Do not substitute source='server:/'
or force nolock/sec=sys/version to evade those rows. No implementation release
or actual deployment profile can be inferred from these two source files.

## Mounted-retention option observation, independent of mount invocation

Read Linux6.8 fs/nfs/super.c345–569,624–646 and fs/proc_namespace.c41–84,
126–190 from the same upstream mirror. Local files linux-6.8-nfs-super.c SHA256
1131559560ee66a89495d0cd54a6b972e08bc5f77a1d1cac2cf5ef85b44137b7 and
linux-6.8-proc_namespace.c SHA256
2c763d7a7e4c5ecd6f0034f57b1bbed42c99c9989237b039325032811d0032a5.
Primary URLs also verified via web:
https://raw.githubusercontent.com/torvalds/linux/v6.8/fs/nfs/super.c
https://raw.githubusercontent.com/torvalds/linux/v6.8/fs/proc_namespace.c

mountinfo has per-mount flags before the separator and superblock flags plus
security_sb_show_options plus nfs_show_options after it. NFS show_options emits
negotiated/version/size/cache/protocol/timeout/security/address policy, without
the runtime counters and age printed by the separate show_stats method. It is
not a verbatim original mount argv: defaults may be omitted, sizes negotiated,
addresses resolved. Do not equate current shown options with requested/configured
options, and do not silently normalize one into the other. The devname is
escaped independently; mountinfo optional propagation tags are separate fields.

For already-mounted retention, release a PRIVATE observation of the exact two
option fields plus optional mountinfo tags, bound to the same pinned mount ID,
parent/device/root/point/fstype/export and fresh graph. Keep the options as
bounded original text from this fixed read-only proc source, with no whitespace,
NUL/control, invalid escape or malformed mountinfo acceptance. Preserve order,
all values/quotes/commas/valid escapes and every optional tag; no sorting,
decoding-to-argv, name-only subset or digested token. Require the known ro/rw
field shape and reject incomplete/ambiguous/oversized records. In particular,
LSM option values may contain quotes/commas, so an unqualified comma-to-dict
parser would discard information. The full private field can be compared
without interpreting or executing it. Current configured/requested inputs are
captured and rechecked separately, unchanged. These values never enter a new
journal DTO, exception/log text, shell, native option argument or public hash.

This is a read/comparison grammar, not an allowlist granting mount behavior or
proof of all hidden NFS dependencies. Recheck complete snapshot at the fixed
boundaries; malformed/changed observation refuses. Fresh restoration obtains
fresh values (not an old boot mount ID), current Guest/BDM/graph correlation and
the original logical result. Existing v1 graph/public output stays readable;
use a private separate wrapper or exact new optional observer shape, not a
silent extension cast. Native needed mount and last-user umount still require
their own source disposition, retained observer success does not authorize them.

## Finite point5 split: directory and ordinary NFSv4 removal

Root read existing ceph_directory.capture/context/create and confirmed they are
filesystem-independent parent-FD directory primitives with a Linux6.8 x86_64
statx/context boundary, not a Ceph network-mount implementation. Reuse for the
actual configured NFS base + existing export-hash naming only. Each needed
component is its own fixed effect under the existing swap Invocation, with exact
confirmed parent result; requested0777 and actual umask remain unchanged. Never
call ensure_tree or adopt EEXIST/foreign replacement after dispatch. Directory
preparation does not itself authorize mount or change NFS option/security policy.

Read Linux6.8 fs/namespace.c1720–1818 against the prior source-qualified Ceph
umount note (same /tmp/lun-linux-6.8-namespace.c, SHA256
4d9a7a65c3e25b04b9d365ea0b8c31a71309081355a67610ec613a0e36c5b2ee).
MNT_FORCE alone calls sb->s_op->umount_begin. NFS super.c736–750 kills pending
RPCs in that callback. Ordinary NOFOLLOW-only umount2 does not request this
forced path. The normal kernel call still performs filesystem synchronization
and may block: a timeout/lost result is UNKNOWN, never safe retry/cleanup.
NFS super.c1344–1355 frees the filesystem via kill_anon_super and nfs_free_server;
do not claim one return certifies every server-side client/reference is gone.

NFS4 source identity is explicit: fs_context.c1460+ assigns fc->fs_type from
the selected nfs_mod; nfs4super.c38–45 maps nfs_v4 to nfs4_fs_type. For this
candidate branch require an actual current mountinfo fstype=nfs4 together with
the full same-mount private observation and current graph/Guest/reference proof.
Do not infer version from the requested driver key nfs or rename fstype=nfs.

nfs-utils2.6.4 nfsumount.c327–343 explicitly skips its separate mountd UMNT RPC
for NFSv4, then performs the local unmount. V2/V3 call nfs_umount23 first, and
ignore that call's error; mount_libmount.c245–267 has the same separation.
Therefore direct local umount is a finite equivalent for the v4 branch with
kernel-backed mtab policy, but it is NOT full V3 helper-equivalence evidence.
Legacy real /etc/mtab or /run/mount/utab bookkeeping, V3 UMNT notification and
their dependencies must remain named open rows; do not silently claim them from
v4 success or skip them for a configuration where the helper would use them.

RELEASE candidate implementation for exact last-user NFSv4 ordinary unmount:
reuse the source-qualified parent-FD NOFOLLOW-only umount2 primitive/ABI pattern,
current boot+namespace+unique mount identity, no root/descendant/propagating target,
close all target mount observation FDs before send, retain original parent FDs
through late native exit. Bind graph/mount/options/current user proof immediately
before dispatch; private source pinning is not atomic compare-and-unmount against
arbitrary host root actors. No force/lazy/expire/remount/helper/retry/rmdir or
fallback. Require own syscall success AND terminal target absence with unchanged
parent/context. Failure/loss/short/late result retains whole swap quarantine and
prevents Cinder/BDM terminal. Shared current users retain, ambiguity refuses.

This split does not close needed mounting, NFSv3 or mounted-reference work.
No native execution, new host readiness claim, or broad ordinary NFS disablement
is authorized; those unresolved original rows remain in the complete D2 matrix.

## V3 UMNT is accounting, not I/O fencing

Primary protocol/source documentation checked:
https://www.rfc-editor.org/rfc/rfc1813.html#section-5.2.2 and section5.2.3;
https://man7.org/linux/man-pages/man8/mountd.8.html (upstream nfs-utils manual).
UMNT removes the client's mount-list entry. The protocol list can be stale.
mountd explicitly documents that a client can continue accessing the export
after UMNT; it is not access revocation or evidence of stopped native I/O.
Thus no cleanup/recovery code may use UMNT success as source fencing.

The same manual supports optional HA callouts on MOUNT/UNMOUNT. Omitting the
best-effort notification can affect accounting/callouts even though it does not
weaken the local normal-unmount safety predicate. Preserve this compatibility
distinction for the finite V3 disposition. Root is not adding remote server
configuration attestation as a new blanket blocker to the ordinary matrix.
The safety boundary is own settled local unmount and terminal absence; helper
bookkeeping must be described honestly and must not become an invented proof
of I/O retirement. No new V3 native implementation release in this note.

## Needed-mount policy translation facts before choosing a native branch

Read release-tar stropts.c88–147,358–448,185–275; configfile.c150–348;
mount_config.h; support/nfs/conffile.c412–486,603–786,935+.
- The helper removes any supplied addr and derives the kernel addr from the
  export hostname resolution. A direct leaf must not treat CI addr as a stronger
  target authority than the actual export or retain a contradictory address.
- Helper default version/autonegotiation is separate from the kernel context's
  default. Explicit minor-version selection and default-version policy are not
  interchangeable. Do not equate generic nfs with an implicit fixed4.2 or4.0.
- clientaddr is validated if supplied; otherwise callback-address discovery is
  performed. Dropping it merely because the kernel accepts text is not proof of
  equivalent callback behavior.
- Mount config combines requested options, mountpoint section, server section,
  then global defaults, respecting existing/inverse/version keys and fg/bg
  precedence. It has aliases, case rules, booleans, size conversion and special
  default-version/protocol state. This is not a flat generic INI merge.
- conf_init_file loads /etc/nfsmount.conf AND its .d directory (versionsort,
  .conf files). The latter is consulted even when the main file is absent and
  can override it. Includes can be relative, optional and section-inheriting;
  values can use environment expansion via process environment/[environment].
  Main-file absence/empty content alone cannot attest no helper configuration.
- Build-time config path/MOUNT_CONFIG/libmount and top-level generic mount
  fstab/utab behavior are independent inputs. A version string is not a build
  or complete configuration witness.

Root proposed starting a finite direct-kernel needed NFSv4 branch only from an
already-explicit complete effective policy and an equivalent qualified helper
configuration context; no forced sec=sys/nolock/vers values. Author will supply
the smallest concrete integration profile after mounted work. This is not a
release, not the full ordinary compatibility disposition, and not permission to
omit the original remaining needed-mount/backend rows. Source config mapping is
evidence to avoid a naive replacement parser, not a new remote-admin dependency.

### Why existing helper fake mode is not a complete policy oracle

Read mount.c348–379,480–549 and stropts.c642–660,671–716,754–855. With fake
mode, nfs_sys_mount returns success before invoking mount; V3 lock verification
also skips its statd path. This suggests a separately designed read-only policy
helper could reuse the upstream parser, but unmodified -f output is insufficient:
it treats the first constructed NFS version/address as successful without a
real server mount, still requires/canonicalizes an existing target, and verbose
text is not a typed complete export/target/flags/options contract. try_mount
still goes to add_mtab (must not assume -f itself prevents that write; -n is a
separate policy). A helper can also choose bg handling after failed resolution.
No dry-run invocation, source fork/helper build, or parsing of human verbose
text is released here. A new fixed read-only typed policy helper would need its
own complete build/config/child/flags boundary and deliverable; it cannot be
claimed present in the deployed nfs-utils2.6.4 merely from these code paths.

## Root V3 removal disposition: preserve local detach semantics explicitly

Resolve the remaining V3 UMNT question using the already-read RFC1813 and actual
nfsumount.c327–343: the ordinary helper explicitly ignores UMNT failure before
returning local-unmount success. Its success contract does not certify server
mount-list removal, a server-side HA callback, access revocation, or I/O fencing.
The same qualified normal local umount2 is therefore the required detach effect
for mounted NFSv3 as well. We do not need to implement a new mountd RPC stack to
make this local resource transition safe.

APPROVE the safe local equivalent: use the exact fixed normal umount2 branch for
actual nfs/nfs4 mounts with all previously released identity/user/namespace/parent/
absence predicates. Intentionally omit the advisory mountd UMNT notification.
Document the concrete difference in the final driver/runbook matrix: server
showmount/rmtab entries may remain stale; optional mountd HA callouts are not
invoked by this owned path. This is not full utility side-effect equivalence,
and no recovery/cleanup decision may use those advisory records as a fence.
Do not add unrelated RPC effects/retries or a remote-server attestation gate.

This supersedes ONLY the earlier V3 notification hold, not needed mounting,
last-user proof, kernel/namespace/parent checks or local mtab/utab policy. It
does not introduce new NFSv2 mount support or alter public LUN FC/iSCSI scope.
Candidate/source implementation and fake tests are released; installed native
qualification and operational documentation remain required before deployment.

### Local mount-table policy source map for the last-user proposal

The pinned nfs-utils 2.6.4 tar sources have two materially different builds:
configure.ac169-175 defaults --enable-libmount-mount to no. In the standalone
build fstab.c71-87 skips writing a symlink mtab, and update_mtab542-551 returns
for absent/nonwritable mtab; mount.c251-288 can create/update real mtab. With
libmount, mount_libmount.c61-98 stores NFS options as attributes and retrieves
them from the userspace table. Thus a kernel-backed /etc/mtab alone does not
prove no userspace state needs handling.

Additional source-only reference: util-linux v2.40.2, fetched from
https://raw.githubusercontent.com/util-linux/util-linux/v2.40.2/libmount/src/ .
Files are /tmp/lun-nfs-source.5U4Cwp/util-linux-2.40.2-<name>.c. This is an
explicit reference profile, not evidence of the deployed util-linux build.
tab_update.c281-337 creates utab entries when userspace options OR helper
attributes exist. context.c2231-2290 may update after successful external
helper execution, so non-libmount mount.nfs does not alone exclude a parent
mount utility update. utils.c1014-1018 takes LIBMOUNT_UTAB or the compiled path.
tab_parse.c310-378 and tab_update.c441-500 show space-delimited named fields
with mangle/unmangle encoding; TARGET is not safe to inspect with an unescaped
substring search. A malformed read cannot count as authoritative absence.

Hashes (SHA256):
- context.c: 0538d230e56f2782a2767b73d1fae80be0b925d64329d8b5ca043b6c9db16fc4
- context_mount.c: c88652051ea6795fc64199998d4ddaad7ae1c3092eaf8b6e76fff3730469059c
- context_umount.c: 3ee83f95592e2c756722a01a80257b23e7057418a886bcfb18756099b112043c
- tab_update.c: ebe011101fa39a42eadb5aa4c58f4292c4f91c38e4f6222f27a74c0ddd61a552
- utils.c: 806206dc802d200b935c622f32bb8874d6e31e4c1255f6a5046f2d54608d0dc9
- tab_parse.c: 25454dee93aaf63555e1869a2425c37e625284dc0ccc410e15b7036ceb511af1

Smallest candidate is a positively kernel-backed mtab and a qualified active
utab path with no entry for the exact target, under current namespace/parent
and read/identity rechecks. Other targets' valid entries need not be forbidden.
This is a proposal map, not a release of a new parser, real-table rewrite,
generic utility, or a claim that local-table policy is implemented. Author is
to give a concrete finite profile; needed mount remains separately open.

Author supplied the concrete last-user/table profile ENDwork after1322. Root
released its source-candidate implementation and fake tests in ENDbrief, with
all current namespace/parent/table and own-effect settlement conditions. No
needed-mount/native execution release. Further source read: util-linux2.40.2
lib/mangle.c (same upstream raw URL under lib/) local
/tmp/lun-nfs-source.5U4Cwp/util-linux-2.40.2-mangle.c, SHA256
fbce6fda4b4ae98f6ac37664f4312c60c0ebb7ddea9dede187e65a05bda6adac.
The writer escapes space/tab/LF/backslash only, while unmangle accepts broader
octal input; the proposed finite parser must be described as the qualified
writer profile, not general libmount input equivalence. All deployed build/
root/environment provenance and native qualification remain unproven here.

### Parent propagation matters for a normal unmount

Verified author's target AND containing-parent propagation restriction against
Linux v6.8 fs/pnode.c, primary URL
https://raw.githubusercontent.com/torvalds/linux/v6.8/fs/pnode.c . Local
/tmp/lun-nfs-source.5U4Cwp/linux-6.8-pnode.c SHA256
64d7f5bccabb7886308b3ba4db3c8658986db801dd06c4648567092a2c2b296c.
propagate_mount_busy407+ and propagate_umount573+ walk propagation from the
parent and look up corresponding children. The already pinned namespace.c
normal do_umount uses umount_tree with UMOUNT_PROPAGATE|UMOUNT_SYNC, which
calls propagate_umount. Target-only private status does not justify a local-
only effect. Keep both restrictions in the finite profile. Shared/propagating
namespace compatibility must be stated explicitly; do not change propagation
flags, remount, or invent remote namespace ownership to make this leaf pass.

## First explicit creation profile: source disposition after1343

Root read the author's seven-point ENDwork candidate and released only that
finite corrected implementation/fake-test profile in ENDbrief. Native/runtime
qualification and all wider defaults/V3/IPv6/DNS/security/crypto compatibility
remain required. No mount/config/process operation was executed by this read.

Helper and fstab corrections:
- util-linux2.40.2 context.c2428-2473: unrestricted real root with explicit
  source+target skips fstab unless options mode FORCE. Restricted/suid mode
  forces USER. This fixed argv/AUTO/profile branch needs no empty-fstab gate.
  nfs-utils mount_libmount.c supplies both source and target and calls this
  same library; actual linked build/root/argv is still native qualification.
- nfs-utils2.6.4 stropts.c240-268: supplied clientaddr must parse; a nonlocal
  address only produces a warning and is accepted. Its preceding comment
  overstates rejection. Do not add a local-interface membership requirement.
- mount.c opt_map maps rw into cleared MS_RDONLY, not NFS text. For this
  finite grammar the native flags are0. stropts.c nfs_sys_mount preserves
  generic type nfs, source and target; no helper retry is used by our leaf.

Kernel explicit inputs and output:
- Linux6.8 fs_context.c487-520 sets exact minor for vers4.1/4.2;1383-1470
  validates address/protocol, parses source and changes generic nfs to nfs4.
  Numeric source plus matching derived addr avoids DNS/helper address choices.
- super.c shows version/minor, hard/soft, transport, timeo/retrans, sec, clientaddr
  and addr. NFSv4 omits port2049; absence means that default. Mountinfo root is
  '/', and devname is reconstructed with nfs_path, escaping special characters.
  Keep literal full policy and extract selected fields safely around quoted
  LSM values; do not compare requested argv to the complete kernel option text.
- client.c458-480 uses timeo*HZ/10, then caps TCP initial timeout to600*HZ
  (include/uapi/linux/nfs_fs.h22). First profile accepts supplied multiples10
  within10..6000; retrans1..INT_MAX. This avoids rounding/clamp without guessing
  a default. Actual selected timeo/retrans must still match post-observation.
- client.c281-338 can reuse a client based on network, protocol, version,
  address and transport security; it does not compare clientaddr. super.c1103+
  superblock sharing does not compare timeout/retrans. First profile requires
  exact observed requested association and otherwise preserves UNKNOWN after
  its own call. Do not force fresh FS dev/inode or claim universal equivalence;
  broader shared-client/source-alias normalization remains open.
- nfs4client.c records clientaddr at client initialization and creates idmap/
  internal RPC state. sec=sys is not a no-upcall/process claim. fc->net_ns and
  the net-scoped client lookup require an actual network-namespace witness,
  read/rechecked beside mount epoch/credentials; no setns is authorized.

Additional pinned sources under /tmp/lun-nfs-source.5U4Cwp (all Linux v6.8):
- linux-6.8-nfs-client.c: d469722fee861519a421888efb2ddcf225b2b26c6bbbc2e5c79d8afa99958a27
- linux-6.8-nfs-nfs4client.c: 55e216a2d8c296d0af0b5ace4807deb83903bc2f9c44f60efcd59c80a13aa097
- linux-6.8-nfs_fs.h: fd63fff5a6786a56f7291f03e489019d6e2ebc9dd3e9fbdcb73cbce6860e40b8
- linux-6.8-nfs-internal.h: 024de8ad8c6b890abe99ef8eb9d3ef46c538f61e7159745f07a32bbd7491e5cf
- linux-6.8-nfs-namespace.c: f7f0ae1e2a359b606aded30322ab26a45f8cf60b26f58f6c65ff5b7aebb13a94
- linux-6.8-uapi-nfs_fs.h: 7496e1a76dbfa6cd1aa298812c02cd06bd26d58d6571ad71fca393833c2c333d
Sources are primary raw.githubusercontent.com/torvalds/linux/v6.8 paths;
internal.h, namespace.c and uapi header were fetched through the same-tag
kernel.googlesource mirror after raw namespace.c returned429. Existing
fs_context.c/nfs4super.c/super.c hashes are recorded above. No actual kernel
build, helper configuration, network namespace or storage behavior is proven.

### Calling-thread namespace witness for the new creation branch

Root checked primary Linux man-pages on2026-11-18:
- https://man7.org/linux/man-pages/man5/proc_thread-self.5.html describes
  /proc/thread-self as the accessing thread's proc directory.
- https://man7.org/linux/man-pages/man2/setns.2.html describes namespace
  membership changes as calling-thread state.
- https://man7.org/linux/man-pages/man7/namespaces.7.html describes nsfs handles
  and device/inode equality for namespace identity.

New needed-NFS creation therefore reads/holds/rechecks thread-self/ns/net on
the actual effect thread. Author reports this is already implemented in the
new candidate. Also verify thread-self/ns/mnt equals the namespace reported
by the reused directory context (whose existing helper uses proc/self/ns/mnt).
This finite equality check belongs to new NFS creation; it does not authorize
setns/unshare or rewrite old Ceph/removal helpers. Manual/source reasoning
plus fake controls is not installed daemon/thread/kernel qualification.

## Detached default NFSv4 candidate after2140 (24.11.2026)

Pinned source copies and SHA256 manifest are preserved in
validation/task-5e1d2/nfs-default-source-2141, including the same Linux6.8
files previously recorded. Context7 quota unavailable; direct primary upstream
source used. Raw GitHub returned429; kernel.googlesource same-tag text decoded.
This is reference source, not the installed Rocky9.8 kernel/build/LSM profile.

nfs-utils2.6.4 stropts.c78-82,109-145 selects default4.2 without configured
Defaultvers;904-985 negotiates4.2->4.1->4.0 on EPROTONOSUPPORT/EINVAL/EACCES
and also has V3 fallbacks not released here. network.c1103-1149 obtains a
callback IPv4 from bound/connected UDP getsockname, no packet send; the separate
ANYADDR/getaddrinfo fallback1154+ is not included. Fixed numeric IPv4 avoids
DNS/address-list selection; preserve helper empty/absent config and root checks.
No forced timeo/retrans/sec/proto/port is emitted: Linux fs_context.c1624+
selects unspecified timeout/retrans, TCP and normal NFSv4 port; client.c458+
selects effective transport defaults; nfs4client.c1150+ negotiates authentication
when flavor_len is zero. Kernel GSS/idmap/RPC/referral activity is not eliminated.
Actual shown policy is retained whole and checked for version/address/default
rw/hard/TCP plus well-formed observed security/timeout; observed security is not
a new user-requested override, nor hardware authentication qualification.

New private candidate uses Linux6.8 fs/fsopen.c:vfs_cmd_create (220+):
FSCONFIG_CMD_CREATE gets a superblock/root, calls security_sb_kern_mount and
sets AWAITING_MOUNT; no target pathname is passed or attached. Its synchronous
known failure can advance to another minor version without repeating a target
mount. Any unknown return, EINTR, other errno, parameter failure or fsopen failure
stops. Each minor is attempted at most once; V3 fallback and general retry remain
unsupported. No create-context error is interpreted as absence after publication.

fs/namespace.c3943+ fsmount creates a detached mount in an anonymous namespace;
4071+ move_mount with F_EMPTY_PATH|T_EMPTY_PATH attaches that exact owned mount
FD to the original held target FD. 3130+ do_move_mount and2301+
attach_recursive_mnt move from the anonymous namespace and publish the tree.
The only target publication is one move_mount, with no retries for any return
or lost result. Post-observation remains original graph/full policy/parent/
namespace/table proof. Closing the owned FD is safe with respect to published
target retention: dissolve_on_fput2054+ dissolves only an anonymous namespace,
not a mount now attached to the live namespace. This is not a zero-internal-
effects claim or an authorization for target umount on failure.

include/uapi/linux/mount.h pins FSOPEN_CLOEXEC=FSMOUNT_CLOEXEC=1,
FSCONFIG_SET_STRING=1/CMD_CREATE=6, MOVE_MOUNT_F_EMPTY_PATH=4/
T_EMPTY_PATH=64, default RELATIME attribute0. x86 syscall64 table pins
move_mount429/fsopen430/fsconfig431/fsmount432. ctypes syscall uses explicit
argument types and immediate errno; no glibc2.36 wrapper dependency, generic
command, shell, process launch or legacy mount fallback. Linux x86_64 platform
gate is inherited. Availability/permissions/LSM on the actual Rocky9.8 container
and kernel remain unverified and mandatory.

Checks run before and between detached attempts and immediately before one
publication: held underlying FD/path/parent, target absence/no descendants,
private parent, mount+network namespace/credentials/epoch, helper configuration
and userspace tables. A late change prevents publication. Public journal/OVO/
RPC contract does not change: new policy/result versions are private outputs
within the original scoped native owner. Explicit v1 syscall path is preserved.
