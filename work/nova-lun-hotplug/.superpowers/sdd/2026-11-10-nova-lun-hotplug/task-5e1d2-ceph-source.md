# Ceph mount credential source qualification after402

## Fresh direct mount parent and propagation relation after549

Source-qualified for the fixed Linux v6.8 normal new-mount call only; no bind,
move, remount, propagation-changing flags, stacking adoption, or mount helper.
The current actual namespace/user namespace/profile and all-writer exclusion
remain prerequisites, not conclusions from a successful local observation.

1. fs/namespace.c202-247 alloc_vfsmnt uses kmem_cache_zalloc: initial master and
   group ID are zero. vfs_create_mount1096-1120 allocates a fresh mount even when
   its superblock can be reused; it sets the new root and initial self-parent.
   path_mount3604-3680 separates ordinary mount flags and selects do_new_mount;
   do_new_mount3305-3358 reaches do_new_mount_fc3264-3303.
2. do_add_mount3231-3255 chooses real_mount(path->mnt), assigns ordinary flags,
   then graft_tree2517-2526 calls attach_recursive_mnt with flags zero.
   attach_recursive_mnt2301-2400 uses top_mnt as dest_mnt and
   mnt_set_mountpoint912-923 sets the new child's parent to that exact mount.
   Therefore the accepted new witness parent ordinary mount ID equals the
   sealed containing mount ordinary ID. Bind that ordinary ID to the same-FD
   unique ID plus actual boot/namespace, preserving and rechecking the full
   containing-mount evidence. The fresh mount ordinary and unique IDs differ
   from the held underlying mount; they are observed outputs, not predicted IDs.
3. For a shared destination, invent_group_ids2189-2204 allocates the new source
   group with mnt_alloc_group_id150-159 (ida_alloc_min, positive live-unique ID),
   then attach_recursive_mnt marks the source shared. Its original mount has
   exactly shared:<new observed positive group>, different from its live parent
   group. It does NOT inherit the parent's master, propagate_from, unbindable,
   or peer-group number, including when the parent is shared-and-slave.
4. For a nonshared destination (private, slave-only, or unbindable), the original
   freshly allocated mount remains private with no propagation tags. These are
   outcomes of this specific fresh-source path, not a generic rule for bind or
   moved mounts. Do not strip actual tags or assume every destination private.
5. fs/pnode.c224-341 propagate_one/propagate_mnt create peer/slave copies through
   copy_tree. fs/namespace.c1180-1247 clone_mnt assigns masters to those copies;
   it does not assign a master to the original source. Effects on propagation
   peers remain real kernel effects and retain the existing host qualification
   and exclusion obligations; the observed target is the original source mount.
6. fs/proc_namespace.c135-177 emits mnt_id, mnt_parent->mnt_id and exact tags:
   shared if IS_MNT_SHARED; master and possibly propagate_from only if SLAVE;
   unbindable if IS_MNT_UNBINDABLE. Preserve the complete actual post-call witness
   for strict current-operation revalidation and later finite reuse relation.

FD boundary: fs/proc/fd.c171-191 proc_fd_link returns the held file's f_path;
do_mount3683-3695 follows that path. However do_lock_mount2442-2490 follows a
concurrently added mount above it. Pinning the target is NOT an atomic unique-ID
compare-and-mount against arbitrary host root changes. The scoped all-writer
gate, final pre-call absence/ancestor/containing-mount checks, and complete
post-call parent/source/flags/propagation observation are still required. A
post-call mismatch stays UNKNOWN without retry, cleanup, or inferred no-effect.
Do not change mount propagation or host security policy to obtain this profile.

Primary source links:
- https://github.com/torvalds/linux/blob/v6.8/fs/namespace.c
- https://github.com/torvalds/linux/blob/v6.8/fs/pnode.c
- https://github.com/torvalds/linux/blob/v6.8/fs/proc_namespace.c
- https://github.com/torvalds/linux/blob/v6.8/fs/proc/fd.c

Locally read exact v6.8 source hashes (SHA256):
- namespace.c: 4d9a7a65c3e25b04b9d365ea0b8c31a71309081355a67610ec613a0e36c5b2ee
- pnode.c: 64d7f5bccabb7886308b3ba4db3c8658986db801dd06c4648567092a2c2b296c
- proc_namespace.c: 2c763d7a7e4c5ecd6f0034f57b1bbed42c99c9989237b039325032811d0032a5
- proc/fd.c: d887d2c21f029b91ad5a6a64891f77dd5ec17e951d899c4c6f057152bfb8956d

This is source proof for the selected ABI, not a native mount/runtime test.

## Superblock security output source relation after512

Exact6.8 fs/proc_namespace.c45-61 and182-187 prints generic superblock options
(ro/rw, sync, dirsync, mand, lazytime), then security_sb_show_options, then
filesystem show_options. security/security.c1421-1423 dispatches registered
sb_show_options hooks through call_int_hook859-870. The read source registrations
for Smack, AppArmor and TOMOYO have no sb_show_options hook; this does NOT assert
that arbitrary other LSM stacks/builds are qualified.

security/selinux/hooks.c1073-1120 emits no output unless both superblock and
SELinux are initialized. Exact option names/order: fscontext, context,
defcontext, rootcontext when their individual explicit *_MNT flags are set,
then bare seclabel for SBLABEL_MNT. show_sid1052-1071 renders SID→public context,
adds double quotes iff it contains comma, and seq_escape escapes quote/newline/
backslash. Do not strip security output or accept arbitrary extra key/value.
Explicit flags are set688-712 from parsed options; an already initialized shared
superblock with explicit mount options rejects a no-security-options attempt
716-720 (Ceph is not the binary-mountdata exemption674-676).

Default seclabel is NOT a function of enforcing=1 or kernel version alone.
sb_finish_set_opts548-570 sets/clears SBLABEL_MNT via
selinux_is_sblabel_mnt470-496: XATTR/TRANS/TASK/NATIVE yes; MNTPOINT/NONE no;
GENFS only special listed filesystems (Ceph is not listed). Actual
security/selinux/ss/services.c2915-2971 security_fs_use reads loaded policy
OCON_FSUSE, otherwise genfs or NONE. Thus no universal Ceph seclabel default
can be asserted from uname or Ceph configuration alone. CONFIG_CEPH_FS_SECURITY_LABEL
exists in fs/ceph/Kconfig but does not itself prove a loaded SELinux policy.
Current exact xattr source has generic ceph_other_xattr_handler and
ceph_xattr_handlers1467-1470; no native xattr/security operation was exercised.

Existing common C3 source boundary is important: local
nova/virt/libvirt/firmware_runtime.py255-274 reads actual securityfs LSM inventory
and qualifies only capability plus optional yama, with initial user namespace
and other process-security constraints. It does NOT already qualify SELinux,
AppArmor or another stack. The current needed no-security-option profile may
expect zero security extras only within that genuinely observed/qualified common
profile; do not invent a caller-ready bit or assume this gate ran. Preserve
SELinux/explicit security options as an OPEN compatibility/native qualification
row until the common security profile is covered. Never turn off or modify
host LSM/policy to make this task pass. Retained mounts preserve literal fields.
This source answer does not authorize a broad optional-seclabel normalization.

Positive source closure for that limited existing inventory: exact6.8
security/commoncap.c1449-1468 capability_hooks and
security/yama/yama_lsm.c430-435 yama_hooks register no sb_show_options callback.
Therefore the actually qualified capability(+yama) hook set contributes no
superblock option text. This is conditional on actual inventory/source/build
equivalence, not a substitute for observing it or a generic Linux claim.
- https://github.com/torvalds/linux/blob/v6.8/security/commoncap.c
- https://github.com/torvalds/linux/blob/v6.8/security/yama/yama_lsm.c
- /tmp/lun-linux-6.8-commoncap.c SHA256cae685a8bb6ae45817e1748ae8cae67e9058993709ecc2934aa5e6224dc80dfa
- /tmp/lun-linux-6.8-yama-lsm.c SHA25678e3548dcec4487d7288b13c88fd66c8929087ae070e427730caf0f62c37781f

Sources:
- https://github.com/torvalds/linux/blob/v6.8/fs/proc_namespace.c
- https://github.com/torvalds/linux/blob/v6.8/security/security.c
- https://github.com/torvalds/linux/blob/v6.8/security/selinux/hooks.c
- https://github.com/torvalds/linux/blob/v6.8/security/selinux/ss/services.c
- https://github.com/torvalds/linux/blob/v6.8/fs/ceph/Kconfig
- https://github.com/torvalds/linux/blob/v6.8/fs/ceph/xattr.c

Local exact-tag SHA256 (read-only downloads; native UNRUN):
- /tmp/lun-linux-6.8-security.c 9439196ddc7d5c4893c5ac8cb0a23009eec1468b7d2a13af332815ba1b8c6509
- /tmp/lun-linux-6.8-selinux-hooks.c 4eed442c92064f4683a6f350276c7c567544b181d159e7b3104c59f4bcc81a1d
- /tmp/lun-linux-6.8-selinux-services.c e5a833584092fc5f1d387ea8618953ce81e1e461562d05c0453c16b2393f600a
- /tmp/lun-linux-6.8-smack-lsm.c 98e052e40c56ba623acbc113469ebfcdfe46c287b6943be96f920adc1d6d4bc2
- /tmp/lun-linux-6.8-apparmor-lsm.c 86e6ace8b3db260b6162fffbb8befbdeeddbb0580db3c4453c5d0eed56293805
- /tmp/lun-linux-6.8-tomoyo.c 9894c6bbfd397a6deb2a11a3c4649c278be34f743203c87acb11dd3164d34c22
- /tmp/lun-linux-6.8-ceph-Kconfig e14584cd31aba9c6c10d33c767a6a7dda9a3f75c6b45ae85f3096ef989f0ff7e
- /tmp/lun-linux-6.8-ceph-xattr.c 7763e1581952e0c1236d9bc9832cd3139d8476f3f775ce949a8596f25f762023

## Direct numeric Ceph mountinfo root source answer after506

Exact Linux6.8 new direct mount of numeric old source mons:/sub/path has
mountinfo root '/', not '/sub/path'. fs/ceph/super.c1047-1090 sends GETATTR
for the selected server_path starting from CEPH_INO_ROOT, then d_make_root on
the returned inode1079.1151-1182 stores that new root as s_root or reuses the
same superblock root. compare_mount_options668-670 includes server_path, so
different server paths do not get this same-option shared superblock.1351
assigns fc->root=s_root. fs/namespace.c1096-1114 assigns mnt_root from fc->root.
Ceph super_operations1030-1041 provides no show_path override.
fs/proc_namespace.c145 calls show_path(m,mnt->mnt_root);
fs/namespace.c4695-4702 uses seq_dentry when no superblock override;
fs/seq_file.c537-553 calls dentry_path. fs/d_path.c331-379 walks self-parent
root to '/'. Therefore the direct new qualified mount's expected root is '/'.
This is not permission to normalize retained bind/subtree/other mounts: retain
and compare their exact observed root. Mount source still binds requested
server path; root alone cannot prove resource equivalence.

- https://github.com/torvalds/linux/blob/v6.8/fs/ceph/super.c
- https://github.com/torvalds/linux/blob/v6.8/fs/namespace.c
- https://github.com/torvalds/linux/blob/v6.8/fs/proc_namespace.c
- https://github.com/torvalds/linux/blob/v6.8/fs/seq_file.c
- https://github.com/torvalds/linux/blob/v6.8/fs/d_path.c
- /tmp/lun-linux-6.8-ceph-super.c SHA256154343ac9ae15701b9e6fd9aa9120f0161971e76016875ef843bdda51a34dc45
- /tmp/lun-linux-6.8-seq_file.c SHA256e7fa2d0553f06d145ac8dee0e63f867a0a505227d764d9b533f15e608741e680
- /tmp/lun-linux-6.8-d_path.c SHA2568efe078c0d3915c65ec1a7e77e3caeea4c138aada27afc12bc58ca31f3c59d46

Read-only source retrieval note: Python urllib had a restricted DNS failure and
web raw-source fetch timed out; approved curl retrieved exact-tag fs/internal.h.
Its line86 is only a declaration; the definition used above is namespace.c.
No native/storage action occurred. /tmp/lun-linux-6.8-fs-internal.h
SHA2567ba6892fd555f56e9f7b04a2d26da65e363d0c0aa32415f231857a43a9e1a503.

## Fixed v2 normal umount2 and crypto fields after504

Root source read and hashes rechecked 2026-11-16. RELEASED implementation
disposition is END task-5e1d2-brief.md; native/kernel execution remains UNRUN.
Linux6.8 arch/x86/entry/syscalls/syscall_64.tbl177 maps syscall166 to umount2.
include/linux/fs.h1155-1158 defines FORCE1, DETACH2, EXPIRE4, NOFOLLOW8. Use
only NOFOLLOW8. fs/namespace.c1903-1926 resolves with LOOKUP_MOUNTPOINT and
adds LOOKUP_FOLLOW only without NOFOLLOW; path_umount/can_umount1870-1900
checks mounted root, current namespace, lock and permissions.1765-1774 has
the current-root special readonly-remount path: reject it before dispatch.
1790 calls shrink_submounts;1792 checks propagate_mount_busy(mnt,2); normal
removal uses UMOUNT_PROPAGATE|UMOUNT_SYNC, so do not claim propagation-free
effect.3488-3545 explains shrinkable descendant removal; reject known children.

Do NOT hold an O_PATH descriptor to the target mounted root across normal
umount: proc/fd.c171-191 copies file->f_path and path_get; the file itself
retains its existing mount reference. pnode.c352-354 mnt_get_count>count and
407-442 target/propagated-peer busy checks mean that additional root reference
can make the normal operation EBUSY. Pin a qualified parent outside the target
mount, derive /proc/self/fd/<private-parent-fd>/<exact-basename>, validate full
target witness/context immediately before closing target observation FDs and
the one syscall. Parent stays with the original native worker to late exit.
The participating host gate excludes other Nova writers. Parent-bound final
lookup is not kernel compare-and-unmount by uniqueID against arbitrary root
changes. No force/lazy/expiry/retry/helper/fallback/cleanup. Fake ABI tests only.

Exact /proc/crypto type-specific fields (in addition to common proc fields):
crypto/shash.c259-266 prints type=shash, blocksize and digestsize ONLY; no async
or statesize in this source. crypto/aead.c198-209 prints type=aead, async=yes/no,
blocksize, ivsize, maxauthsize and literal geniv=<none>. Keep exact typed finite
public fields, no arbitrary appended metadata/key material in persisted DTO.

Primary sources, exact v6.8:
- https://github.com/torvalds/linux/blob/v6.8/fs/namespace.c
- https://github.com/torvalds/linux/blob/v6.8/fs/pnode.c
- https://github.com/torvalds/linux/blob/v6.8/fs/proc/fd.c
- https://github.com/torvalds/linux/blob/v6.8/include/linux/fs.h
- https://github.com/torvalds/linux/blob/v6.8/arch/x86/entry/syscalls/syscall_64.tbl
- https://github.com/torvalds/linux/blob/v6.8/crypto/shash.c
- https://github.com/torvalds/linux/blob/v6.8/crypto/aead.c

Local source SHA256:
- /tmp/lun-linux-6.8-namespace.c 4d9a7a65c3e25b04b9d365ea0b8c31a71309081355a67610ec613a0e36c5b2ee
- /tmp/lun-linux-6.8-pnode.c 64d7f5bccabb7886308b3ba4db3c8658986db801dd06c4648567092a2c2b296c
- /tmp/lun-linux-6.8-proc-fd.c d887d2c21f029b91ad5a6a64891f77dd5ec17e951d899c4c6f057152bfb8956d
- /tmp/lun-linux-6.8-fs.h 8526ac1acaf5534946e98d64a8b448ccf45a7925e5661b388f285d7153b794ee
- /tmp/lun-linux-6.8-syscall_64.tbl 4c30abea9a4b69f3409bea7a0c910a8c8feb9a44b22a448b5c82f2bfdd8249c8
- /tmp/lun-linux-6.8-crypto-shash.c 36dd2ec451bcc9e207836e41764d2b3e9909d3d2ea2b3b2372e95e7f08ae8b0c
- /tmp/lun-linux-6.8-crypto-aead.c 27307a97e64ea1ec5831a1bf494a593517ff947ee63742d75f18a5f883290077

LATEST after410: the fixed fresh-thread private add_key then one mount child
is now RELEASED in the task brief. The older pending statements below describe
the preceding proposal state. This new section qualifies its public source,
options and ABI; actual native execution and deployment are still UNRUN.

## Fixed statx unique-mount identity qualification after469

Dynamic congestion clarification after476: exact6.8 super.c760-761 prints
write_congestion_kb only when stored fsopt differs from CURRENT
default_congestion_kb(); initialization1457 stores the earlier default once.
super.h952-978 retains the integer totalram_pages formula. Keep literal raw
evidence with capture-time default/effective value; any later semantic relation
may normalize ONLY this source-qualified omission/appearance, with coherent
memory/default capture and every other field/generation exact. A changed
effective value is actual drift, not normalized away. Multi-read observation
still is not an atomic snapshot against arbitrary external root changes.

Actual mutable path confirmed: fs/ceph/debugfs.c379-396 setter assigns
fsc->mount_options->congestion_kb=(int)val;418-423 publishes
writeback_congestion_kb0600 when debugfs enabled. Thus mount ID stability does
not prove this value immutable. Mount-input parser minimum1024(super.c491-494)
is distinct from values observable after debugfs assignment/truncation into
the unsigned field; do not falsely call all other observed u32 values impossible
kernel output. No debugfs read/write probe or new kernel-policy change released.
- https://github.com/torvalds/linux/blob/v6.8/fs/ceph/debugfs.c
- /tmp/lun-linux-6.8-ceph-debugfs.c SHA256a53a06e7890351a400883ed775cab719bf164c55ead6f382f5a24d161aa3b504

Installed local IPC source inventory after474 (oslo.privsep3.6.0):
daemon.py452-486 directly invokes the exported function, logs exceptions with
exc_info and returns e.args;503 logs the complete reply. Client remote_call207
reconstructs returned exceptions; priv_context.py254-266 forwards args without
printing them at that boundary. comm.py119-128 timeout logging includes timing,
not request arguments. Thus the new fixed entrypoint must finish sanitizing
errors (including exception chaining) and return only public output BEFORE
crossing this boundary; fake native leaves alone do not test framework logging.
Use the existing canary approach at the actual fixed local entrypoint/daemon
boundary with fake dispatch, never a real socket/process. This is source
inventory, not a claim that deployed IPC memory/logging was exercised.
- .venv/lib/python3.11/site-packages/oslo_privsep/daemon.py SHA256fddea61c1a7f6a66a87462a8b514f570682bc932c7ac97b1d889b4ae1d6ae83e
- .venv/lib/python3.11/site-packages/oslo_privsep/comm.py SHA256b9f41325857a2a67a9979063c25c9983c199630e7c8dd202db4899884e5bbb05

Related native target binding: namespace.c3683-3695 do_mount resolves its target
with user_path_at(AT_FDCWD, target, LOOKUP_FOLLOW), calls path_mount with that
path, then releases it. Private worker can use the fixed owned proc-FD target
derived from its own validated O_PATH directory descriptor; no arbitrary
caller descriptor or serialized descriptor number. Keep this descriptor alive
through the possibly late entered mount; caller timeout must not close/reuse
it underneath that worker. Public intent/result still bind the original target
and exact qualified directory/mount evidence. A prior pathname observation
alone is not FD-bound effect targeting. All source-qualified host exclusion,
same-FD/proc identity/path revalidation and posteffect checks remain; this is
not an atomic lock against arbitrary outside-root namespace changes.

Root answered the concrete observer ABI request against exact Linux v6.8.
RELEASED the bounded readonly same-FD statx leaf for public Ceph witness,
fake-only ABI tests; no reuse/run of the C3 executable or native probe.
UAPI include/uapi/linux/stat.h94-127: struct statx is256 bytes; on the already
selected little-endian x86_64, mask=u32@0, mode=u16@28, ino=u64@32,
dev_major=u32@136, dev_minor=u32@140, mnt_id=u64@144. BASIC_STATS=0x7ff,
MNT_ID_UNIQUE=0x4000. Returned mask must include requested fields; do not
substitute ordinary MNT_ID=0x1000 when UNIQUE is absent. Syscall table343 is
x86_64 statx332; fs/stat.c699-712 declares int fd, pathname pointer, unsigned
flags, unsigned mask, struct pointer. Explicit ctypes widths and256-byte output
buffer are required; no variadic Python-int truncation assumptions.

fcntl.h99/106: AT_SYMLINK_NOFOLLOW=0x100, AT_EMPTY_PATH=0x1000. Empty pathname
uses the held O_PATH FD. fs/stat.c232-258 validates flags, looks up that path,
and chooses unique mnt_id plus its result bit when requested. It otherwise
returns the ordinary ID, not both identities in the same field. Ordinary
fdinfo ID and mountinfo matching remain separately bound to the same held FD.
cp_statx630-662 copies public dev and ino plus mount ID to the UAPI layout.

namespace.c73 initializes unique counter to1ULL<<32;138 assigns each allocated
mount atomic64_inc_return, independently of the recycled IDA ordinary ID.
Bind unique ID with current boot UUID and mount namespace identity, retain the
FD while correlating exact mountinfo and before/after path/namespace reads.
This supplies new witness generation evidence within that boot; it does not
retroactively prove old v1 ownership, settle UNKNOWN or make multiple reads
atomic. Source can be inspected here:
- https://github.com/torvalds/linux/blob/v6.8/include/uapi/linux/stat.h
- https://github.com/torvalds/linux/blob/v6.8/include/uapi/linux/fcntl.h
- https://github.com/torvalds/linux/blob/v6.8/fs/stat.c
- https://github.com/torvalds/linux/blob/v6.8/fs/namespace.c
- https://github.com/torvalds/linux/blob/v6.8/arch/x86/entry/syscalls/syscall_64.tbl

Exact downloaded tag copies (no execution):
- /tmp/lun-linux-6.8-stat.h SHA256414e677df2ff8661ee573729b8d75d01d6a5ca41cd6a89122e394f8c73be9f63
- /tmp/lun-linux-6.8-fcntl.h SHA256cd29391a24dec667584a34cbb5740e166de08df3acb9a507d519af539aa0ede5
- /tmp/lun-linux-6.8-stat.c SHA25611d6cf708e7245d31d5ced95e7cd401e166531d72d0fe505092d76669dd5b88e
- /tmp/lun-linux-6.8-namespace.c SHA2564d9a7a65c3e25b04b9d365ea0b8c31a71309081355a67610ec613a0e36c5b2ee
- /tmp/lun-linux-6.8-syscall_64.tbl SHA2564c30abea9a4b69f3409bea7a0c910a8c8feb9a44b22a448b5c82f2bfdd8249c8

## Old-helper precedence, exact options and VFS projection after454

Root verified author's old-format helper precedence against Ceph19.2 sources:
parse_options consumes mon_addr into cmi_mons rather than forwarding it;
parse_old_dev185-212 then REPLACES cmi_mons with a nonempty protected source
monitor prefix. mount_old_device_format779-824 removes finalized mon_addr from
the native option string and builds numeric monitor-list:/path. It appends
cmi_fsname as mds_namespace if present and fetched cmi_fsid as fsid LAST. Thus
an earlier configured fsid passed through parse_options is superseded by fetched
FSID in this actual old-source route. Preserve ordered requested public options
and the exact derived invocation. Do not accidentally send a configured alternate
mon_addr merely because Linux6.8 accepts it. New syntax/config-only monitor
selection remains its separate reached row, not proven by this old-source path.
No opaque mount.ceph execution or hidden helper fallback is released.

CRUSH source: net/ceph/osdmap.c2905-2966 compares tuples using strcmp(type) then
strcmp(name). Parser splits on '|', takes FIRST ':' with both sides nonempty;
name can contain additional ':'. Identical(type,name) duplicate returns EEXIST;
same type with distinct names is valid. Empty/trailing separators fail. Output
ceph_common.c618-633 walks RB order, so public observed order is sorted by that
tuple, not request order. Repeated crush_location option first clears the old
set (ceph_common.c476-485), then parses replacement. Output uses seq_printf
without additional escaping here; finite accepted text must remain representable
in the native option string and mountinfo, not invent an escaping convention.

Test-dummy fscrypt grammar: policy.c803-849 accepts missing/empty value asv2,
or exactv1/v2; printer879-894 emits test_dummy_encryption=v1 orv2 (the storedv1
enum has a numbering quirk). Generic parser checks duplicate policy equality,
BUT actual Ceph super.c594-615 frees previous dummy policy before each call.
Therefore do not apply the generic duplicate rule to Ceph: each call replaces
prior successful policy. On invalid argument Ceph warns and returns0 after the
switch; CONFIG_FS_ENCRYPTION disabled likewise warns/ignores. The owned finite
producer must reject invalid/unsupported configured intent before effects, never
interpret kernel warning/ignore as evidence the requested policy took effect.

V2 dummy policy has a further reached crypto dependency: keyring.c767-794 creates
one boot-local get_random_once dummysecret and derives the public identifier via
HKDF. hkdf.c27,68-104 uses crypto_alloc_shash('hmac(sha512)'). If this configured
mode is supported by the finite native profile, include that tested public shash
and selected boot/build relation; don't call it a pure string-normalization
option or assume existing hmac(sha256) covers it. No real key/crypto operation
was performed. Future file access uses the requested encryption policy and
remains part of actual filesystem/runtime qualification.

VFS Linux6.8 namespace.c3604-3681 for a NEW mount: defaults MNT_RELATIME unless
MS_NOATIME; MS_STRICTATIME clears both RELATIME and NOATIME but not NODIRATIME.
NOSUID/NODEV/NOEXEC/NOATIME/NODIRATIME/READONLY/NOSYMFOLLOW become per-mount bits.
SB_RDONLY,SYNCHRONOUS,MANDLOCK,DIRSYNC,SILENT,POSIXACL,LAZYTIME,I_VERSION stay
superblock bits. No remount/bind/move/propagation branch permitted here.
Actual helper atime switches are additive; don't invent last-wins clearing of
strictatime/noatime. ro/rw,suid/nosuid,etc have their actual explicit set/clear
rules from mount.ceph473-550. Configured options and mount syscall flags are
separate, typed and compared according to this source behavior.

proc_namespace.c45-85,135-191 prints per-mount ro/rw then nosuid,nodev,noexec,
noatime,nodiratime,relatime,nosymfollow and6.8 idmapped indicator. After '-' it
prints filesystem/source, independent SUPERBLOCK ro/rw and sync,dirsync,mand,
lazytime, security_sb_show_options output, then filesystem-specific Ceph options.
Do not merge two ro/rw fields or fabricate a printed strictatime/default inverse.
Preserve root, mountpoint, source and propagation fields as separate actual
identity. Any security/idmap/extra options need their exact qualified relation;
no global stripping/substring comparison. Generic source escaping includes space,
tab,newline,backslash and'#'; mountpoint escaping is separate as in producer.

Bound final ENCODED syscall data (including appended name/key and terminating
NUL) within actual PAGE_SIZE. namespace.c3615 force-terminates data atPAGE_SIZE-1;
overlong input could otherwise silently truncate a requested option. The
bounded helper request/option count alone does not prove this byte-length bound.

Exact new Linux v6.8 source copies and SHA256:
- /tmp/lun-linux-6.8-fscrypt-policy.c: f879a288e2f9946d55c00a98a926e7ea9eb9be4e919910b64fc483190ea7079d
- /tmp/lun-linux-6.8-fscrypt-keyring.c: 43e8ee26aa8295214fd6babfb8204d9f1ace3c7916e22e230c4cb837677d8afa
- /tmp/lun-linux-6.8-fscrypt-hkdf.c: a96aef7d6eceb961845446ac39cee17d6a0e721434e3f6a04ddd9ea6f48bff98
- /tmp/lun-linux-6.8-namespace.c: 4d9a7a65c3e25b04b9d365ea0b8c31a71309081355a67610ec613a0e36c5b2ee
- /tmp/lun-linux-6.8-proc_namespace.c: 2c763d7a7e4c5ecd6f0034f57b1bbed42c99c9989237b039325032811d0032a5
- /tmp/lun-linux-6.8-ceph-osdmap.c: 7e0c70f2d6e9060d788f586e50e0031d40fc046af11dbf33b1d3af6d7e6f6b38

## Linux6.8 module proc/sysfs grammar after447

Author-requested exact grammar from kernel/module/procfs.c: one module per line,
name size refcount users state address plus optional taint suffix. Size is summed
module memory size. With CONFIG_MODULE_UNLOAD, refcount is signed %i from
atomic_read(refcnt)-MODULE_REF_BASE and users is reverse source_list names, each
with trailing comma, possibly [permanent], when init but no exit. If no users,
users='-'. Without CONFIG_MODULE_UNLOAD both refcount and users are '-'. Do not
require digits-only refcount or call users a complete dependency list. Discard
volatile refcounts/users/address only as declared; do not silently discard
module state or taint. Unformed modules omitted; states Live/Loading/Unloading.
Address uses0x%px (can be zero/redacted), not readiness/build identity.

Optional seventh field appears only when mod->taints is nonzero; main.c3195-3218
module_flags emits parentheses containing module_flags_taint then optional final
'-' for GOING or '+' for COMING. main.c873-884 iterates taint flags in numeric
order and only module=true entries. panic.c466-485 gives per-module letter order
P,F,C,O,E,K,X,T,N. No arbitrary suffix words, multiple tokens or dependency
inference. Source formatting itself allows zero displayed per-module letters if
only non-module taint bits existed; an exact candidate policy may refuse that
unqualified state, but do not fabricate evidence. Loaded readiness still requires
Live and the selected finite profile's accepted state, not just parser success.

Sysfs: module/sysfs.c338-399 creates a directory/holders/parameter/modinfo files
for a loadable module. main.c502-530 MODINFO_ATTR(version/srcversion) has an
existence predicate checking mod->field !=NULL; sysfs.c293-320 creates only such
attributes. They are optional even for loadable modules, not mandatory proof of
loading and not a cryptographic source attestation. Missing required observation
and a positive ENOENT for an optional attribute are distinct; never swallow IO.

Built-ins: params.c766-824 creates the named module kobject when needed;
param_sysfs_builtin835-857 does so only for exported (perm!=0) parameters;
version_sysfs_builtin872-886 does so for compiled MODULE_VERSION records.
Therefore /sys/module/name does NOT universally exist for every built-in.
For these exact6.8 components it does: ceph_common.c58-59 has libceph's public
supported_features0444; ceph/super.c1673-1685 has public disable_send_metrics,
mount_syntax_v1/v2 and enable_unsafe_idmap. With SYSFS their built-in directories
are source-expected. Builtins do not appear in /proc/modules; selected kernel
config=y, actual registered ceph filesystem and relevant public live observation
must be considered together. Crypto record module='kernel' is not a loadable
module named kernel; do not require it in /proc/modules. No modprobe or sysfs
writes/probes authorized. Current source/candidate-vs-runtime boundary unchanged.

Additional exact producer relation: include/linux/module.h727-731 returns
mod->name only for a non-NULL struct module, otherwise literal kernel (line824
when MODULES disabled). Thus selected crypto module!=kernel must have a current
Live /proc/modules row, not be reinterpreted as a builtin when that row is
missing. Existing ceph/libceph CONFIG=y builtin handling is a separate branch.
Root flagged the missing-row/sysfs-remnant case after449 for focused correction.

Exact source copies and SHA256:
- /tmp/lun-linux-6.8-module.h: 2273599179d7dc3be749217b6e6c630efc64ab86e70055489a4ab11044215e16
- /tmp/lun-linux-6.8-module-procfs.c: d863d79e6fc6e5b07c87edbb8a5e079fa94eb0d1b4d43e43bbce33a49fcabc9a
- /tmp/lun-linux-6.8-module-sysfs.c: a7032d39e06780ea001d4350a58b1f59ebcf47adfed9505b60e9d27f2353cb48
- /tmp/lun-linux-6.8-module-main.c: d9d698aa2c5b9e87ad5b4243ab8b736565e68f18737212eac87f0e578db3a9d7
- /tmp/lun-linux-6.8-module-internal.h: d9950f5de157cc65b6d60fa4291a4ee8bc7e5bb091f5c870cae9d61086ea1883
- /tmp/lun-linux-6.8-params.c: 901757da5f0b485d0a37c28b135ab05fe3894c21af7f9b5dba7e9fb2a5c0328f
- /tmp/lun-linux-6.8-kernel-panic.c: a98ad38204cd03c34814fef11a021d46bb016eb6b8facf794baaf4c5217263ef

## Bounded crypto observation limits after444

For the released6.8 candidate observer, root checked actual /proc/crypto producer
and allocation filter. crypto/proc.c38-62 emits name, driver, module, priority,
refcnt, selftest=passed/unknown, internal=yes/no and optional FIPS status. Larval
entries are explicitly type=larval. crypto/skcipher.c812-827 adds type=skcipher,
async=yes/no,key-size/IV/block/chunk/walk/state sizes. Ceph's cbc(aes) uses
crypto_alloc_sync_skcipher: skcipher.c906-926 masks out ASYNC AND
SKCIPHER_REQSIZE_LARGE, then verifies actual allocated request size. Therefore
an arbitrary loaded name match, asynchronous-only entry or untested/larval
record is not enough. cbc must have an eligible synchronous tested public entry;
hmac uses shash, gcm uses aead (different allocated type). Preserve relevant
algorithm driver/module/type evidence rather than one boolean or an unordered
name set. Refcounts are dynamic, not immutable build/ownership identity.

/proc/crypto does NOT print ordinary algorithm request size or the LARGE flag.
Thus even a well-formed matching record is candidate capability evidence,
not independent proof of every allocation filter/installed-source equivalence
or zero future autoload under concurrent module changes. The existing selected
runtime build/source/stability gate remains required; do not invent a key or
crypto allocation probe, claim missing fields were observed, or add an unrelated
attestation service. No actual proc/kernel read or crypto operation performed.

Exact source SHA256:
- /tmp/lun-linux-6.8-crypto-proc.c: 058dac0eaec7bf45d8a4899dc2d48e306ce35351e75a736ffd5453069f47d0a1
- /tmp/lun-linux-6.8-crypto-skcipher.c: a4e9772e5b3774a60b75c3f0ce90c25ff36e92ce296092294794ff8892058d66
- /tmp/lun-linux-6.8-skcipher.h: 34b068ca34598c7ecd9b317982fb06b8148dc9edf6ec829dab30dd0fb23d4a25

## Coherent Linux6.8 candidate profile disposition after437

Root resolved the author's concrete kernel provenance question. Use bounded
actual kernel/architecture/config/module/crypto observations as a CANDIDATE
profile under the existing feature default-false and task7 installed-build/
all-writer/native qualification. Do not add a second independent /etc manifest,
service or caller-supplied qualified flag. Bind the finite public observations,
required capabilities and revalidation into the actual producer/consumer; absent,
malformed or inconsistent observations refuse before native work. uname release,
module names, source hashes, binary self-reported version or mock success alone
never establish installed-source equivalence. Task7 must correlate the selected
actual kernel/module/utility artifacts and configuration with the inspected
sources before deployment. This disposition does not authorize kernel/modules/
config changes, installation, a native process probe, or a real syscall.

Kernel coherence correction: accepted C3 firmware_runtime.Runtime.start already
requires sources={libvirt:v10.0.0,qemu:v8.2.0,linux:v6.8} and Linux6.8 statmount/
MNT_ID_UNIQUE. Thus Ceph's selected finite profile must be Linux6.8 as well; the
prior5.14 research remains a reference, NOT an exact sole whole-host requirement.
Root inspected the actual6.8 files below. Do not reuse5.14 option defaults blindly.

Material6.8 deltas for the same fixed old numeric-monitor source path:
- super.h49-52 default flags DCACHE|NOCOPYFROM|ASYNC_DIROPS. super.c748-753 prints
  wsync when ASYNC_DIROPS is clear;5.14 printed nowsync when it was set. Numeric
  limits/defaults, default_congestion_kb and ACL initialization remain as recorded.
- Tables/switch in super.c188-221,411-619 add mon_addr, pagecache/nopagecache,
  sparseread/nosparseread and test_dummy_encryption; ceph_common.c296,rxbounce
  adds that flag/output. Finite implementation must use the selected table,
  not silently discard unknown configured options or claim all enums identical.
- super.c263-390 still accepts old monitors:/path, canonicalizes server_path,
  keeps supplied fc->source. New name@fsid.fsname=/path syntax is a separate
  parser and requires mon_addr; no implicit translation claim. No show_devname
  override in super_operations1029-1041. Old syntax still prints mds_namespace;
  explicit mon_addr additionally prints its exact text and joins comparison.
- mds_namespace is NOT unconditional last-wins in6.8: namespace_equals253-263
  and parse case429-436 reject a different repeated value, including collision
  with the namespace from new source syntax. Preserve this exact parser rule;
  the earlier generic typed-last-wins note does not override per-option rules.
  mon_addr reparses actual monitor endpoints and must be included in the sealed
  source relation; never silently retain only original source monitors while
  passing a different unvalidated mon_addr to native mount.
- compare_mount_options647-680 additionally compares mon_addr; prior fixed
  fields/snapdir/namespace/server_path/fscache and ceph_compare_options remain.
- crypto.c is byte-identical in key decode/preparse/clone/secret-print behavior
  versus5.14 (only unrelated allocator comment changed). Binary add_key avoids
  the raw armored-string dout path. get_secret ceph_common.c353-397 still uses
  request_key(ceph,name,NULL), clones payload and releases temporary reference.
- messenger.c1240-1400 still has optional DNS userspace upcall for nonnumeric
  input; fixed native realization remains numeric. Port0 and omitted port become
  CEPH_MON_PORT internally; preserve own source text/invocation distinction.
- crypto.c51 needs cbc(aes); messenger_v2.c727/754 needs hmac(sha256) and gcm(aes)
  as previously classified. crypto/api.c271-310 still permits module/cryptomgr
  autoload if algorithm missing/unresolved, so already-loaded/tested selected
  algorithms matter. key.c701-721 lookup returns ENOKEY, no key-type autoload.
- x86_64 syscall_64.tbl259 add_key is248; keyctl.h19 THREAD_KEYRING=-1.
  add_key keyctl.c74-145 copies payload to kernel then creates/updates only the
  selected writable ring. process_keys.c221-257 creates a thread-specific ring
  through prepare_creds/commit_creds. cred.c290-344 shares only credentials with
  no parent thread ring, otherwise gives new thread a fresh ring; later install
  copies credentials. cred.c81 releases thread ring on final credential cleanup.
  Existing fresh original OS-thread/private-ring protocol remains applicable.

These source observations do not prove real Linux thread/fork/keyring/mount,
actual module/build provenance, or the candidate environment is deployed.

Exact SHA256 copies, Linux v6.8 tag:
- /tmp/lun-linux-6.8-ceph-super.c: 154343ac9ae15701b9e6fd9aa9120f0161971e76016875ef843bdda51a34dc45
- /tmp/lun-linux-6.8-ceph-super.h: 7fdf39459420c116d68d7ffae399d584eada19a772d20f86490b9c3cbda4caa4
- /tmp/lun-linux-6.8-ceph_common.c: f784fd32b27fbbd129f50115f1bdec816fb2d6901cb7ad5a145b7db02477f59e
- /tmp/lun-linux-6.8-ceph-libceph.h: 9bd00da5bf7013f18ff18d9d7d25488938b8c2f7abf546a9aa740be78f73b89c
- /tmp/lun-linux-6.8-ceph-crypto.c: 03a29b650b84398d22be900e7683abb08278d888eb7428e22ac0b758ce7275e0
- /tmp/lun-linux-6.8-ceph-messenger.c: 4c9313557b5e148c7323b12c7fb91ac74b13242a9745a0e261621e9dfdd1855b
- /tmp/lun-linux-6.8-ceph-messenger_v2.c: d46423403d7b89c3f4b7fb9cebc14991cc0c677db7442d4275013013608a7ed7
- /tmp/lun-linux-6.8-keyctl.c: c2a5a8bfc7286fb474330dd58419c9e8042b2ed7f11d2013efc61ef4d0c78340
- /tmp/lun-linux-6.8-process_keys.c: 8a85fb472e554a3e68083344354bd3928d15592b67e444860f19e8c35f5eeabd
- /tmp/lun-linux-6.8-keyring.c: bfdc9aff59e235f5e8266b68896be573da493c6a85a7109dcf9658c29cec5fd6
- /tmp/lun-linux-6.8-crypto-api.c: dc8f3d58ca4ce30bb9c3d48df382b0842f2a26261a8a2b72b069e4cfbd60d23a
- /tmp/lun-linux-6.8-key.c: 9b6bac3517c7b493233320e485b3c3e6557d51b6338692a1ec5856c9bf08c750
- /tmp/lun-linux-6.8-syscall_64.tbl: 4c30abea9a4b69f3409bea7a0c910a8c8feb9a44b22a448b5c82f2bfdd8249c8
- /tmp/lun-linux-6.8-keyctl.h: cfa0df838eca565fb130ec8cc2e120f3a1d556df2fff4d61bba9805127f57cfa
- /tmp/lun-linux-6.8-cred.c: bb322cecceb878794570febd2f9cfc1a3b99e88d21f4417abafdcc207c0a8f84

Sources: https://github.com/torvalds/linux/tree/v6.8 and authoritative
https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/+/refs/tags/v6.8/ .

## ceph-conf version and default config selection after435

Fixed `ceph-conf --version` is source-qualified as a readonly early producer.
ceph_conf.cc185-204 constructs argv, only scans for --pid, then global_init;
global_init184-192 enters global_pre_init; global_pre_init118-122 env_to_vec and
ceph_argparse_early_args occur BEFORE common_preinit/context/config/log-thread
creation. ceph_argparse.cc505-507 prints pretty_version_to_str() then _exit(0).
Use the selected pinned binary and sanitized finite environment, no CEPH_ARGS
or caller-supplied alternate actions. No config FD is needed for --version.
version.cc48-56 prints `ceph version <CEPH_GIT_NICE_VER> (<CEPH_GIT_VER>)
<release-name> (<CEPH_RELEASE_TYPE>)` plus newline from caller. This path reads
compiled constants directly; it does NOT call ceph_version_to_str(), whose
separate debug environment override appears at27-35. Treat exact version/git
output as a source-profile candidate together with selected binary identity;
not proof every vendor build with a 19.2 prefix has identical code/features.
Native version execution is still UNRUN here; fake process seams only.

Linux Ceph19.2 config.cc58-65 compiled default search, in order:
`$data_dir/config,/etc/ceph/$cluster.conf,$home/.ceph/$cluster.conf,$cluster.conf`.
FreeBSD/Windows append different paths and are not this profile. get_conffile_paths
423-450: explicit non-null conf list wins; otherwise getenv(CEPH_CONF), including
an empty value, wins; otherwise compiled list unless NO_DEFAULT_CONFIG_FILE.
Split on semicolon/comma. Any path containing literal $data_dir is skipped if
data_dir_option is empty. In this fixed client.nova early command it is empty:
config.h349 std::string default; ConfigProxy ctor passes only daemon bool;
md_config_t constructor114-225, common_preinit and CephContext do not assign it.
So ordinary default candidate paths are /etc/ceph/ceph.conf, captured HOME's
.ceph/ceph.conf, then ceph.conf relative to captured cwd. HOME unset expands to
empty, yielding /.ceph/ceph.conf; preserve semantics, don't substitute another
account's home. All selected public environment/cwd inputs require finite capture
and revalidation. config.cc1236-1238 uses getenv(HOME), not passwd lookup.

Critical cluster distinction: config.cc355-357 sets cluster=ceph BEFORE search
when cluster empty AND no explicit conf_files_str, even if CEPH_CONF supplies a
foo.conf later. Thus environment-only custom filename does not imply cluster foo.
An explicit config list with no cluster leaves it empty until successful selected
file; get_cluster_name454-470 returns final .conf basename stem, otherwise ceph.
Explicit --cluster wins. Pinned /proc/self/fd path therefore must carry the
correct ORIGINAL selection's cluster, never derive cluster from fd basename.
Each readable candidate is parsed; any read error advances to next candidate,
parser errors other than ENOENT terminate. Do not silently turn unqualified IO/
parse errors into an authoritative missing-config/default outcome. Actual config
parsing stays in the fixed early Ceph reader, no Python INI approximation or raw
config digest. Public source metadata is not historical credential identity.

Existing global_init/config/argparse hashes above apply; new exact copies:
- /tmp/lun-ceph-19.2-version.cc: 6706f0a0436ef22c5e72796c341f34b4ff7b247f492f2dad9a751a2bf10ccee3
- /tmp/lun-ceph-19.2-config.h: 4013cf370aa06360e205012224e24610148c7f73f0c167bf89ed28a6f082e17d

## Exact Linux5.14 defaults and congestion derivation after429

Author-requested bounded definitions are now source-qualified. fs/ceph/super.h
61-77: rsize/wsize = CEPH_MSG_MAX_DATA_LEN; include/linux/ceph/libceph.h97
makes that **64*1024*1024 = 67108864**, not the adjacent 16MiB control/front/
middle limits. rasize=8388608; max_readdir=1024; max_readdir_bytes=524288;
snapdirname=.snap; caps_wanted_delay_min=5, max=60. super.c1164-1205 initializes
these, congestion below and zero-initialized remaining fields (caps_max=0).
CONFIG_CEPH_FS_POSIX_ACL sets SB_POSIXACL at context initialization. super.h36-51
mount default flags are only DCACHE|NOCOPYFROM. All other listed bits are clear.

libceph.h31-39 client default flags are only TCP_NODELAY. Lines74-78 defaults:
mount_timeout=60 seconds, osd_keepalive_timeout=5, osd_idle_ttl=60,
osd_request_timeout=0 (unbounded), read_from_replica=0 (primary).
ceph_common.c553-578 accepts seconds <= INT_MAX/1000 (2147483), requires >=1 for
keepalive/idle, permits zero for mount/request timeout, converts through
msecs_to_jiffies. Printing converts jiffies_to_msecs/1000. Guest auth name default
is guest, but our protected name is explicitly nova; do not substitute guest.

super.h890-918 exact default_congestion_kb implementation:
`min((16 * int_sqrt(totalram_pages())) << (PAGE_SHIFT - 10), 256 * 1024)`
with the kernel's int storage/arithmetic profile. This uses total managed RAM,
not free/available RAM despite the source prose. Integer square root precedes
multiplication and shift. No floating sqrt or sqrt(kilobytes) approximation.
page_alloc.c5782 si_meminfo sets i.totalram=totalram_pages(), mem_unit=PAGE_SIZE;
meminfo.c26,42,58 prints MemTotal as i.totalram << (PAGE_SHIFT-10). A qualified
matching proc/kernel capture can therefore derive page count exactly from
MemTotal KiB and actual PAGE_SIZE. Memory hotplug can change this value.
show_options compares with a freshly computed default, so the finite relation
must distinguish the actual option from a dynamic current default; no invented
historical default or immutable-RAM claim. Current-profile revalidation belongs
before the effect, without SQL/native read expansion.

Retained v2 forward-binds the actual public mount observed now; it does not
assert that current configured options were historically supplied. Needed v2
binds this operation's exact invocation plus the source-derived observed/default
relation, including input fields the kernel never prints. Existing client/sb
sharing is conditional: super.c490-523 compares complete fixed options plus
snapdir/mds_namespace/server_path/fscache_uniq and ceph_compare_options;1000-1115
also checks FSID/sb flags and sget_fc sharing unless NOSHARE. Do not erase these
checks or presume a newly-mounted path always implies a new Ceph client.

Exact SHA256 copies from authoritative Linux v5.14 tag:
- /tmp/lun-linux-5.14-ceph-super.h: 572d4209286d26f60a66284b4d5c427187ae4a5204673d7def45c5d7bf0932b9
- /tmp/lun-linux-5.14-ceph-libceph.h: ed9d43230475d235855985952ac41d2159c5cfa03849972323a0b37020e3425d
- /tmp/lun-linux-5.14-meminfo.c: 849cb09ed0e6efb8123d12a956c0f79e87190af5667c4b788dd09d034e9d07fc
- /tmp/lun-linux-5.14-page_alloc.c: afd8e76c0581db1c3fd584ffaf1a56db641aec4a0b479554e179e57a44dd2244

## Kernel crypto dependency refinement after416

Selected-runtime qualification must include the crypto algorithms reached by
the selected Ceph transport, not only ceph/libceph module names. Already-read
net/ceph/crypto.c51 allocates synchronous cbc(aes); Linux5.14 crypto/api.c217-256
may request crypto-* or cryptomgr modules when a suitable registered algorithm
is missing or unresolved. Thus source-level absence of a modprobe subprocess
in our helper is NOT proof of zero kernel autoload. Observe/qualify the actual
loaded, tested algorithm/profile before native entry and account any additional
algorithms required by selected ms_mode. No module loading or policy changes
are authorized here. This refines the existing runtime dependency inventory,
not a new durable key phase or permission to run a probe that creates a key.
Kernel security/keys/key.c703-723 itself looks up/locks an existing key type
and returns ENOKEY on absence; it does not auto-load a missing ceph key type.
include/linux/ceph/msgr.h9 defines omitted monitor port as6789.

Exact SHA256 source copies:
- /tmp/lun-linux-5.14-crypto-api.c: 45065247d78aa1627975d091f8b8030c83e446e316524b317fe15280201c1ebd
- /tmp/lun-linux-5.14-key.c: 4058e34a8344546bf9a053963be786da719d0cc7877fd1be7cba07f7c8b433fa
- /tmp/lun-linux-5.14-ceph-msgr.h: 6715afeb1f7107041d7ad44c6e1a175760809b70f64ed0b839dd8139aef457df
The initially failed messenger_v2 fetch was recovered from the authoritative
kernel.googlesource v5.14 tag. net/ceph/messenger_v2.c694-783 allocates
hmac(sha256) for authenticated messenger v2 CRC and secure modes; secure mode
additionally allocates gcm(aes). Prefer-crc/prefer-secure must qualify both
possible negotiated outcomes. The auth_none shortcut does not apply to the
required cephx branch. These are additional dependencies, not substitutes for
cbc(aes) used by key decode/clone. Source diagnostics here report lengths/errors,
not payloads. Actual installed algorithm/build/loaded-state proof stays UNRUN.
- /tmp/lun-linux-5.14-ceph-messenger_v2.c: 3c3efa08567b329be27b2b2701a3f90bb26cfd8ab9a59697abdf4c7d7b0b3ba3

## Fixed public FSID capture source release after411

Root qualified the EARLY `ceph-conf --name client.nova --show-config-value fsid`
path in Ceph19.2, not ordinary `--lookup fsid`. global_pre_init108-174 parses
the selected config/env/argv, starts its private log thread, then invokes
config.do_argv_commands. config.cc724-749 prints only the requested public UUID
and calls _exit. Thus the fixed early command never reaches the remaining
global_init drop-privilege/apply-observer/CRUSH-location hooks, nor mount conf.cc
keyring/monmap discovery. Do not quote ceph_conf.cc's no-thread comment as proof:
global_pre_init DOES start a private log thread. It is process-local bounded
preparation, not a storage effect or daemon.

Why its log thread does not open configured log files on this path:
CephContext704-784 creates Log and registers observers; ConfigProxy173 registers
without calling them. ConfigProxy275-304 config/env/argv parsing does not apply
observers. Log.h109-127 initializes empty filename, fd=-1, disabled syslog/
graylog/journald. Log.start539 creates a thread; entry562 reopens only the empty
filename. apply_changes/call_all_observers happen later in global_init and are
not reached by this early exit. Stderr remains a PRIVATE bounded pipe because
config.cc398-417 can print an invalid setting value; never forward raw stderr,
stdout-on-error, argv-derived errors or raw config bytes to Nova logs/exceptions.
Only exact validated UUID output is public. Nonzero exit, timeout, unexpected
extra stdout or parse diagnostics cannot silently become no FSID/default success.

APPROVED implementing this fixed readonly producer before HARD/native work with
existing bounded private-process discipline and selected-binary identity; no
arbitrary command/action/lookup supplied by callers. Source-select exact Ceph19.2
candidate/profile and runtime binary identity, not major-version guess. Use only
fixed --show-config-value fsid (no --lookup/show-conf/show-config/dump-all).
Use selected config input explicitly, preserve actual cluster/name precedence,
and disallow uncontrolled CEPH_ARGS/env argument injection. Existing legitimate
public config selection/FSID overrides must be captured as finite validated input
or remain an explicit compatibility row, not silently dropped. CLI `--name
client.nova` matches the protected Manila principal. Never pass/serialize a
Manila key, environment keyring override or raw config content to this reader.

Config source rules from config.cc346-473,1333-1392: first readable selected
file/search entry; CEPH_CONF else compiled default path set when no --conf;
cluster inferred from selected .conf basename else ceph; client.nova > client >
global sections. Ceph's parser handles actual options, so do not substitute a
Python INI approximation. Pinned descriptor plus explicit --conf and --cluster
can preserve selection while preventing path replacement; if using that route,
select cluster from original source, not /proc/self/fd basename. Bound file size,
ownership/regular-file/path and readback provenance before and after. No raw
config digest is required: config may contain secrets; protect public selected
source identity and derived UUID without a credential fingerprint. Revalidate
the derived public selection before effect, outside SQL/native closure. Local
file observation is not a historical/cross-service lock. Zero/missing/invalid
FSID and changed selected config require explicit typed handling, never an
invented UUID or a silent restriction removal.

This release covers readonly FSID capture with already explicit monitor export;
it does not authorize config-dependent monitor discovery, arbitrary CRUSH hooks,
keyring reads or unqualified new device-syntax translation. Those standard
branches, if reached by supplied protected input, still need their finite public
producer. Native config command is UNRUN; tests use fake subprocess/read seams.

Additional exact SHA256 copies:
- /tmp/lun-ceph-19.2-global_init.cc: d19e476290bb38b172f78ee2cd3d1d5aac977d575abd02660bc70482e5f21749
- /tmp/lun-ceph-19.2-common_init.cc: 0e47828551042eefc71a0d7df018c89d6c63ac91ba080272cbb34247a72d420a
- /tmp/lun-ceph-19.2-config.cc: ac4017fb8d772c02dcd01a482567af6e2de90ca2c2ef2b55cb2657c8a27f3938
- /tmp/lun-ceph-19.2-ceph_context.cc: 2d9832f5db99b17e1fb61757fa16b5dbdbccaeb652bbfa7d2f8f06f40c884612
- /tmp/lun-ceph-19.2-Log.cc: cdb0d8c88ccb66b9a25b38e3ca7924de2e6e8cc41a7ab5daffce37dc2c70aede
- /tmp/lun-ceph-19.2-Log.h: 67c9340b4a2a72df2a2edefdc33cec73258956791c0067a2e1ff23906845e1ba
- /tmp/lun-ceph-19.2-config_proxy.h: c62c5a220e304f9d0921c6d32949f86b7cf5d0ed985d8a3b046c429dfc7d8914
- /tmp/lun-ceph-19.2-ceph_argparse.cc: d09f04a74cd43409fe81f7ab5b4b97604ec33e3432f4166b40f7d3adb540c60c

## Exact source/options/ABI findings after410

Linux5.14 net/ceph/messenger.c1174-1335 first parses numeric IPv4/IPv6, then
conditionally calls dns_query/userspace upcall for a hostname. Therefore do
NOT send a hostname to the native leaf. Ceph19.2 src/common/addr_parsing.c
resolve_addrs instead uses getaddrinfo(AF_UNSPEC, SOCK_STREAM, IPPROTO_TCP),
retains all returned addresses in input-token/result order, brackets IPv6,
and retains explicit port (including resolving a service name). It separates
monitor tokens with comma/semicolon/space; mount.ceph first converts slash
separators to commas. A bounded readonly preparation can do that resolution
before HARD, seal exact original export plus numeric realization, and recheck
protected export/config without refreshing DNS after dispatch. This preserves
hostname support without a hidden kernel upcall. Positive tests must include
hostname, multiple monitors, IPv6/port and changed/failed resolution. An unknown
or truncated monitor set must not silently become one host. Linux max is31.
Do not claim DNS readback is a remote identity lock. Default monitor port is
the kernel's CEPH_MON_PORT; preserve omitted/explicit-port semantics.

Linux5.14 fs/ceph/super.c238-280 accepts old numeric monitor-list:/path source.
It canonicalizes adjacent/trailing path slashes internally, but fc->source
retains the supplied source text. It has no show_devname override. namespace.c
971 copies fc->source to mnt_devname; proc_namespace.c135-192 emits that source
with mountinfo escaping, the separate actual mount root, per-mount flags and
superblock options. Thus original hostname export is NOT the resulting source
string. New v2 must bind original protected export to sealed native source and
actual observed mount; no global alias acceptance, substring equality or DNS
re-resolution as authority. Existing v1 records keep their original parser.
Retained Ceph remains key-free, but its actual public identity needs the same
source-derived relation. If full witness extends beyond the existing three
fields, use a finite v2-specific shape; do not rewrite old NFS/Ceph receipts.

Kernel options are finite tables in ceph_common.c308-329 and super.c174-202;
range/normalization semantics are in their adjacent switch bodies. Existing
Nova order is CONF.libvirt.ceph_mount_options then connection name/secret;
the owned producer substitutes exact protected name=nova and key=<grant name>
for credential transport. Reject a conflicting credential override before
serializing any value. Never persist raw secret/secretfile/config-key material.
Mount.ceph19.2 parse_options473-630 maps fs to mds_namespace; handles ro/rw,
nosuid/suid, dev/nodev, noexec/exec, sync, noatime/nodiratime/relatime/strictatime
as VFS flags; _netdev/noauto/nofail are no-ops. Preserve meaningful option order
and typed last-wins behavior rather than sorting away conflicts. Reject remount,
bind/move/propagation/recursive operations in a newly-needed mount child.
Current code must not silently ignore an unsupported configured option. Known
ordinary kernel enums/flags/uint ranges can be implemented directly from these
tables; no new per-option root permission is needed. Include actual selected
build-dependent fscache/POSIX ACL support in qualification when used.

Mountinfo is not an argv echo: ceph_print_client_options625+ emits secret=<hidden>
even for key=, never the key name or bytes; defaults may be omitted and options
renamed (osdkeepalive input versus osdkeepalivetimeout output). super.c527+ omits
defaults, aligns rsize/wsize/rasize to PAGE_SIZE, and displays ACL only for a
compiled ACL build. namespace.c3192+ defaults to relatime unless noatime or
strictatime changes it. Validate a finite source-derived observation relation;
do not compare option strings literally or treat secret=<hidden> as key proof.
Only a successful same-grant native invocation plus owner confirmation can
settle a new mount, not later matching mountinfo after timeout.

Configuration discovery remains a distinct concrete compatibility seam:
mount.ceph fetch_config_info392+ calls src/mount/conf.cc, which parses Ceph
config/environment, fills fsid, tries a monmap and reads a keyring. Complete
explicit monitors and supplied Manila key do NOT skip that call without fsid.
The actual old-format helper can append the discovered fsid; silently dropping
that restriction is not a faithful equivalent. Conversely, no need to import
keyring/config discovery into the private native leaf. A readonly finite public
configuration capture belongs before HARD if this existing branch is reached.
src/tools/ceph_conf.cc provides a possible fixed fsid lookup: NO_DAEMON_ACTIONS,
NO_MON_CONFIG, no common_init_finish, explicit no threads/admin socket comment.
That is only a candidate until its global_init/log/config precedence is checked;
do not call it an already-qualified side-effect-free command. No arbitrary
ceph-conf lookup/dump-all, environment forwarding, keyring read or subprocess
inside the native worker. Explicit fully resolved profile may proceed first,
but retain configuration-dependent compatibility as open rather than claim
all Ceph closed or blanket-require numeric input. New-format device translation
also must be explicit if reached; Linux5.14 does not accept it as-is.

Binary key layout: Linux include/linux/ceph/rados.h33 packed ceph_timespec is
two little-endian u32; crypto.c87-105 decodes u16 type, 8 timestamp bytes, u16
key length then exact payload. ceph_fs.h86-87 defines AES=1 and NONE=0. Require
actual cephx AES material with bounded exact base64/binary framing; no extra
trailing bytes, unknown type or zero-length key. Crypto CBC-AES admits AES key
sizes (16/24/32); old mount.ceph's41-byte armored buffer only accommodates its
usual28-byte total. Record that version boundary, not an invented key hash.
keyctl.c74+ copies payload, add_key returns positive serial or error, lookup
of THREAD=-1 creates a thread keyring if needed. arch/x86/entry/syscalls/
syscall_64.tbl has add_key248 and mount165; UAPI keyctl.h19 THREAD=-1. Use exact
Linux x86_64 ctypes/syscall widths (syscall result long; ringid signed32;
payload size size_t; mount flags unsigned long; buffers pointer+length). Do
not send NUL-truncated data or use an architecture guess. A fixed libc mount
binding need not use its syscall number. Current runtime ABI/module evidence
must be captured and revalidated, not a caller ready boolean or kernel-version
string presented as full build qualification. Native acceptance stays task7.

New exact local SHA256 source copies:
- /tmp/lun-linux-5.14-ceph-messenger.c: 5fdf228afd46cfb768c4d3475a249f0708927a3b2396c28cf0e5d8c417d0a5ec
- /tmp/lun-linux-5.14-ceph-rados.h: b29145e21f6af5efceb049d9cc89d359ed66fdc581b20a004179bce9439f6ae4
- /tmp/lun-linux-5.14-ceph-ceph_fs.h: 4840d6c96c5be9aa34b3cf8a6d0c54522756de5fc48dc48a2ea4e4d43567d4b4
- /tmp/lun-linux-5.14-syscall_64.tbl: 360febfd0dfa79a47a520d082d450aae4031ff198f5001c79219b3219b81c12f
- /tmp/lun-linux-5.14-keyctl.h: cfa0df838eca565fb130ec8cc2e120f3a1d556df2fff4d61bba9805127f57cfa
- /tmp/lun-linux-5.14-proc_namespace.c: fbedfa271dbacd2024675444799d528482e0ae5058135abfa3132fb06718464d
- /tmp/lun-linux-5.14-namespace.c: 1db39abd6f036379bdda73e633a0050393728c7a78f64610f7b3cc98753d69bd
- /tmp/lun-ceph-19.2-addr_parsing.c: 7c48739e610eca0ebb6edaf563f47ac47129ad77d819d0df87aa4c83708793af
- /tmp/lun-ceph-19.2-conf.cc: 7d019b7214d859e48749a8e280de60c4d4a39c9d12d9106824c1536a7517defd
- /tmp/lun-ceph-19.2-ceph_conf.cc: ce582b8877bb25f8cc63d3f470f804e6c389d0e95a31b9ce6c4492aea5079520

Primary URLs follow their exact tags/paths under
https://github.com/torvalds/linux/blob/v5.14/ and
https://github.com/ceph/ceph/blob/v19.2.0/ . All files were read as source only.

--- Earlier source investigation follows ---

Root read the COMPLETE concrete v2 public retained/needed proposal in work.md.
Public tagged union direction accepted in principle; final native transport is
NOT released yet. Existing NFS work continues. No real mount, kernel syscall,
module load, keyring operation, process, SDK request or secret was executed/read.
Ceph19.2.0 and Linux5.14 sources are inspected candidate profiles, not evidence
that the user's installed compute has those binaries/builds.

## Public binding and shared callers

ShareMapping access_type/access_to/access_key are ephemeral OVO fields; they
are absent from the DB model. Nova get_access picks first matching Manila rule.
Existing nova.share.mutation offers unique selection/public rule_value and SDK
4.4.1 exposes exact-ID get_access_rule with key. A new purpose-specific private
reader must suppress SDK response/error logging and return public identity
separately from compute-local key; no key/hash in journal or OVO serialization.
Same active rule key renewal need not manufacture a Nova credential epoch.

Needed Ceph path must bind the exact unique active rw cephx/nova rule before
HARD and revalidate before effect. Retention and umount need no unused key.
Managed local_power.Start.execute and lun_startup.rebuild share loop currently
bypass manager._mount_share credential enrichment. Shared consumer correction
therefore belongs to the same unreleased bundle and full parent review.

## mount.ceph secretfile is usable but not a one-effect helper by itself

[Ceph19.2 mount.ceph.c](https://github.com/ceph/ceph/blob/v19.2.0/src/mount/mount.ceph.c)
551-562 reads secretfile during option parsing. There is no close-all-FDs in
this helper before that read, so explicit inherited FD via /proc/self/fd is
source-compatible. Direct invocation arguments are source,target then options;
-n skips mtab update. However main1002 always calls modprobe; config discovery
392-403 forks unless secret, monitors AND FSID are supplied. New-format mount
can fallback to another mount syscall; nofallback still permits fallback when
its sysfs probe fails. Thus argv secrecy alone cannot qualify this whole helper
as exactly one mount send. No use of fake mode or arbitrary binary patching.

[secret.c](https://github.com/ceph/ceph/blob/v19.2.0/src/common/secret.c)
26-48 opens secretfile O_RDONLY and uses bounded safe_read, terminates at CR/LF.
The caller buffer is41 bytes (header's raw28/base64max40+NUL). Avoid the full
max_len no-terminator case: it could write a terminator beyond the supplied
buffer. Validated normal CephX input must fit the source-defined encoding.
52-76 decodes base64 in helper memory and add_key("ceph",name,payload,PROCESS
keyring). This is an effect distinct from passing secretfile; it is not a
global persistent keyfile. The fallback request_key branch is only relevant
when secret is absent, which needed credential transport must not silently do.

[module.c](https://github.com/ceph/ceph/blob/v19.2.0/src/common/module.c)
run_command calls system, and module_load builds /sbin/modprobe ceph. The
mount helper has no skip-modprobe flag. A preflight module-present observation
alone does not prove the reached configured modprobe child is effect-free.
Its source/build/config and completion would need qualification if retained.

## Direct Linux mount alternative also has a concrete secrecy trap

[Linux5.14 fs/ceph/super.c](https://github.com/torvalds/linux/blob/v5.14/fs/ceph/super.c)
238-280 accepts numeric monitor-list:/path source and passes monitor addresses
to ceph_parse_mon_ips. This is older syntax; newer helper source translation,
hostname resolution and configuration discovery are not magically provided by
a direct mount syscall. Preserve exact source/options semantics if choosing it.

[net/ceph/ceph_common.c](https://github.com/torvalds/linux/blob/v5.14/net/ceph/ceph_common.c)
480-500 distinguishes secret= unarmor from key= request_key/clone. The generic
parser diagnostic prints parameter NAME, not value; printed mount options hide
the key at639. But that does not establish secrecy inside the decode path.

[net/ceph/crypto.c](https://github.com/torvalds/linux/blob/v5.14/net/ceph/crypto.c)
115 explicitly has a dout call containing the full armored key. Therefore
raw secret= syscall is NOT released as confidential without actual debug-site
qualification. Binary key preparse298-327 calls decode directly, bypassing that
print; decode87-105 contains no payload print and wipes decoded input key bytes.
This suggests a bounded private keyring/key= producer, but its exact ownership,
native effects, worker thread/process scope, uncertainty retention and safe
release need a concrete proposal. Do not rewrite module/debug security policy,
claim universal zeroization, or substitute a caller-provided ready boolean.

## Exact local source copies (SHA256)

- /tmp/lun-ceph-19.2-mount.ceph.c: ba3a8166efad79032229467d3d9448747acfd973c5391293910e3093588406d0
- /tmp/lun-ceph-19.2-mount.ceph.h: b24e6a6cc13d23ebc026dda43e88dc120913deda8b249db5e9f7479ad406d355
- /tmp/lun-ceph-19.2-secret.c: 6c616f8c3fd7a5a74a071b87cd2308d21ff62f56b2e7ba1045068d4a7dff8e8c
- /tmp/lun-ceph-19.2-module.c: da5706fda5be9f18ba7a9e2da896ccd8dea82670f44a66f37b61b065ba12683f
- /tmp/lun-linux-5.14-ceph-super.c: bbf8e4629df5055f4651d6b83d4cdd6ddecb97e680359ea68060baa4f71f915a
- /tmp/lun-linux-5.14-ceph-ceph_common.c: b5d4ed9342d7638625d6f80b827fed47565323bb5725c261f08818e7fe1e49e0
- /tmp/lun-linux-5.14-ceph-crypto.c: a05e632fa92f194e657074c70a1fb09f2d483384d53729bb751587ebc5c2fbfd

No transport implementation is accepted by this note. Original version1
pending rows remain immutable exclusion, never a grant reconstructed for replay.

## Preferred private-thread keyring candidate (proposal requested, not released)

Root investigated Linux5.14 key source as a way to avoid both helper descendants
and raw-secret kernel debug. A fixed privsep helper could use a FRESH original
OS thread, not a green thread or reused executor thread: create its own thread
keyring, add the decoded binary ceph key under an operation/grant-specific
description, and issue one libc.mount with separate name=nova and key=description.
Thread exit then drops its private keyring without altering caller process,
session or user rings. Same-native-thread creation/use and no helper fork/exec
are required. Bounded workers/UNKNOWN retention and exact finite options/source/
ABI/public result still need the author's concrete proposal before source edits.

Primary exact sources:
- Linux5.14 Documentation/security/keys/core.rst139-155: thread ring is discarded
  from a child on clone/fork/vfork/exec; process/session rings differ.367 identifies
  KEY_SPEC_THREAD_KEYRING=-1.427 search order starts with thread. A NULL callout
  does not invoke the userspace request-key helper on a miss.
- security/keys/process_keys.c630-646: current-thread keyring lookup/creation.
- security/keys/keyctl.c74-150: copies input payload, creates/updates in requested
  ring, returns serial, and frees its kernel input copy with kvfree_sensitive.
- net/ceph/ceph_common.c386 and407-412: request_key with NULL callout and then
  clone the selected key; crypto.c298-327 decodes binary payload without the
  base64-printing unarmor path.

This is not permission to mutate ambient thread/session rings or to clean up
storage after UNKNOWN. Late completion can retire only that originally owned
private thread/keyring, never acknowledge, redispatch or unmount the resource.
Do not claim global Python/kernel memory zeroization or real runtime proof.

Additional source-copy SHA256:
- /tmp/lun-linux-5.14-core.rst: bb3107cfb25c22029df9f2aa2784c9aae3218a23f91faacf1f6168adabe56c5f
- /tmp/lun-linux-5.14-keyctl.c: 115e6b3381f5cae0bb298bf3dd14a77b5fd8b7ee9df48dde71c4369bc207838c
- /tmp/lun-linux-5.14-process_keys.c: e660ba5065cb01756037e8315a81f2afc03334d1eb56b96eb8bc10789e1e53d5
- /tmp/lun-linux-5.14-keyring.c: b6c8a76f1a2d76a6c0490b5611f3be57fd45dab83f3465013c63e4b5bd151597


### Root disposition after555: containing-parent projection

Released needed-v2 parent shape (still unreleased; old v1/retained unchanged):
{version, boot_id, namespace, mount_unique_id,
 mount:{version,id,parent,device,root,mountpoint,mount_options,propagation,fstype}}.
Use bounded exact fields, normalized paths, finite fstype token, existing fixed
ordinary mount-flag and propagation-tag grammar. Capture from deepest existing
recipe FD before HARD, selecting the mountinfo record by exact same-FD ordinary
ID; bind its device/unique ID to the sealed existing directory identity. Own
created components remain on that device/unique mount. Reobserve this same parent
projection before/after the one native call. It carries no arbitrary query path,
public raw record, source, super_options, generic option map or hash thereof.

Reason: generic containing-filesystem source/super options are not inherited by
namespace.c's fresh Ceph mount; ordinary parent identity/propagation is the
relevant relation. The existing Ceph _options grammar only denies key/visible
secret and is NOT a credential-safe arbitrary filesystem-option grammar. Do not
journal CIFS/FUSE/other arbitrary source/options or attempt a blacklist. Private
raw input may exist transiently for parsing only, never logged or returned;
there is no need to preserve it in a public evidence field. This parent proof
does not assert unchanged generic filesystem policy or remote export generation.
The fresh Ceph result still preserves the complete existing typed Ceph witness.
Earlier wording 'full parent evidence' means this complete explicit projection,
not unrelated containing-filesystem configuration. Keep actual all-writer and
pre/post identity prerequisites; no weaker source-only equality or no-effect
inference. Include actual parent-parser/output canary coverage and parent drift,
shared/nonshared and newly created component identity controls as applicable.


Fresh mount versus reused Ceph superblock (root source check after559):
ceph-super.c647-683 compare_mount_options checks scalar options, server_path,
mon_addr and client options. ceph_compare_super1230-1265 additionally checks FSID,
fc->sb_flags versus existing sb flags excluding SB_BORN, blocklist and shutdown.
ceph_get_tree1290-1352 can therefore reuse an existing matching superblock/root;
namespace.c vfs_create_mount still allocates a new mount object. New ordinary and
unique mount IDs must differ from the held underlying mount, but do NOT demand
globally new Ceph device/inode numbers. Observe and retain the actual mounted
root identity. Same ceph-super source/hash above; no native mount experiment.


### Needed-result order and known group-ID correction after569

Root source check exposed a concrete positive-path mismatch: _show returns a
sorted semantic option list, whereas needed_mount_result initially compared it
to raw kernel super_options in order. Linux6.8 net/ceph/ceph_common.c604-688
prints name611, hidden secret616, optional crush/read/ms, fsid656; then
fs/ceph/super.c689-735 appends filesystem flags/acl. The selected default ACL
example is rw,name=nova,secret=<hidden>,fsid=<uuid>,acl. A fixture assembled from
options.show repeats the implementation order and misses this mismatch.

Require a source-ordered raw-record regression. Either realize actual printer
order or compare the exact bounded unique option fields semantically only at
needed-policy acceptance. Never drop fields/values, ignore unknown extras, or
rewrite the raw witness. Subsequent exact witness revalidation stays strict;
only the already qualified effective congestion relation normalizes its value.

Related IDA invariant: newly allocated shared group cannot equal any live group
ID named by parent shared/master/propagate_from, not merely parent's shared ID.
Check these finite known values, with a negative shared:9/master:2 -> shared:2
control; no global group scan or guessed IDs.

Source: https://github.com/torvalds/linux/blob/v6.8/net/ceph/ceph_common.c
Local SHA256 f784fd32b27fbbd129f50115f1bdec816fb2d6901cb7ad5a145b7db02477f59e.
Other source hashes above unchanged. No native call/root test rerun.


### Local boot incarnation and settled reference restoration after581

Exact Linux v6.8 drivers/char/random.c1600 stores sysctl_bootid in kernel static
storage. proc_do_uuid1607-1635 rejects writes with EPERM and initializes this
UUID once under bootid_spinlock; boot_id1673-1678 uses that storage with0444.
This differs from the adjacent uuid endpoint which generates each read.
Source: https://github.com/torvalds/linux/blob/v6.8/drivers/char/random.c
Local /tmp/lun-linux-6.8-random.c SHA256:
edf316271eaf6f5a38303211e4c7c13404bc74d3b802045e4d683a04edb12cbd.
Line numbers here are actual downloaded source; the web renderer removed blank
lines and its earlier1494/1500/1563 offsets are not source-file line numbers.

Bounded inference: under the selected actual kernel/proc/host profile, a changed
observed boot ID classifies an earlier local kernel incarnation. It does NOT
settle outstanding remote/native effects, authenticate a replacement compute,
transfer VM ownership, prove Ironic fencing, or clear any UNKNOWN/quarantine.
A namespace-only change or same-boot absent path is not this proof.

Actual source seam: startup.mount_references returns current validated per-user
confirmed children plus all uncertain children; restore_owned merges physical
Ceph witness at mountpoint level. That incorrectly compares old-boot witness
with a newly confirmed current-boot witness for another logical user, and an
old physical binding also prevents a fresh absent remount after host reboot.

Required direction, concrete local representation pending author's proposal:
retain immutable journal history and logical typed references; distinguish each
confirmed binding's boot from the current actual observer boot. Old-boot settled
logical refs cannot assert a current physical mount. A fresh absent remount
requires a new needed template, current grant, full preflight and current/local
exclusions; no replay of old mount receipt. Current-boot witnesses stay strict.
Mixed old/new reference epochs must restore coherently. No blanket legacy,
witness-less, unknown, same-boot absence, or namespace-change exemption. Stop's
logical release and absence handling must be described before implementation;
no implicit physical cleanup or proof from an empty refcount. Existing flags,
source ownership and Masakari/Ironic/etcd recovery rules remain in force.
