# Ordinary NVMe source seams — root read-only support, 2026-11-16

Not implementation, acceptance or native qualification. No installed module
import/execution, device probe, helper, socket or host mutation was performed.
Only text read from cached os-brick6.11.1 (METADATA line3) and Nova source.
Root leaves all source edits to sole d2 author. This note is a navigation aid,
not an instruction to repeat all reads or wrap the entire connector.

Installed root: .venv/lib/python3.11/site-packages/os_brick/

## Retention and read-only capture traps

initiator/connectors/nvmeof.py:736 get_volume_paths first returns the supplied
device_info.path or connection_properties.device_path. It does NOT establish
current device presence/identity. The replicated alias return explicitly has a
TODO about confirming RAID presence. Use only as candidate-path selection.

NVMeOFConnProps.__init__:639 accepts dictionary and find_controllers=False;
legacy conversion mutates the passed dictionary via pop at650+, so use a clone.
Targets use uuid/NGUID/nsid; actual Target.__init__:327 normalizes UUID values.
Portal.get_device:191 prefers uuid, then NGUID, then namespace ID; absent all,
it falls back to observed newly appearing devices (explicitly unreliable log).
Target.find_device:488 retries read-only search and caches _device; cached
answer is not fresh proof for later phase. Bind actual block identity and
namespace/subsystem/portal evidence, not a connector return string.

IMPORTANT hidden mutation: Target.set_portals_controllers:386 calls
self.host_nqn or utils.get_host_nqn(). utils.py:225 get_host_nqn creates
/etc/nvme/hostnqn via privileged.create_hostnqn on IOError. The generic getter
is NOT read-only. Use captured read-only host NQN/configured identity or a
separately owned missing-resource producer; do not call it in preflight as a
probe. It also treats missing sysfs hostnqn as utils.ANY at437+, with a warning
that controllers may be mismatched. Preserve exact actual host/portal binding.

Target.set_portals_controllers compares subsysnqn, transport, traddr/trsvcid,
hostnqn against sysfs; if all portals already have controller names it returns
without rescanning. Use fresh objects or explicit fresh proof where needed.
Sysfs accessor:94 catches FileNotFoundError/IOError and returnsNone; this is an
observation gap, never native effect settlement. ANA paths are normalized by
nvme_basename:105, and Portal.get_device_by_property:239 walks controller
namespace paths. Read-only current identity must remain distinct from effect
completion and from claiming a currently unsupported missing legacy mapping.

## Connect effects / catch-retry-cleanup seams

NVMeOFConnector.connect_volume:860 decorators are trace,
connect_volume_prepare_result, synchronized external connect_volume lock,
NVMeOFConnProps.from_dictionary_parameter(find_controllers=True). Body863:
single target goes _connect_target; replicated/unknown shape goes
_connect_volume_replicated. ANY Exception invokes _try_disconnect_all:877.
Thus a whole outer native_call alone is insufficient to preserve uncertainty.

_connect_target:886 is @utils.retry(VolumeDeviceNotFound, interval=2).
It rescans existing LIVE portals; connects missing portals with nvme connect;
catches ProcessExecutionError and may continue or treat exit70/EALREADY/exit1
'already connected' as a race, then checks controller state. It may wait for
CONNECTING controllers; then set_portals_controllers and Target.find_device.
Missing device after a sent command reaches the outer retry. Do not turn that
into permission for a second physical connect or failure cleanup.

run_nvme_cli:1498 delegates to _execute('nvme', ..., run_as_root=True,
check_exit_code=True), without passing caller kwargs through to executor.
rescan:1511 wraps exceptions as CommandExecutionFailed. A suitable owned
executor must poison uncertainty before catches can continue, and guarded
per-portal/rescan helpers must block subsequent sends/cleanup. Preserve real
locking/typed portal arguments and exact single-use intent; do not unwrap all
installed decorators indiscriminately or use method-name signatures as runtime
installation proof. Existing native-adapter machinery may be reused only when
its actual scope and result contract apply.

utils.connect_volume_prepare_result:298 after successful connector may create
an encrypted os-brick symlink via link_root(..., force=True), and on failure
calls disconnect_volume(force=True,ignore_errors=True). This is an additional
native/error-cleanup boundary. Cipher/key reads and crypto resources remain
ordinary typed preparation/owned effects, not an implicit FC-only delegation.

## Replicated NVMe is a separate effect shape

_connect_volume_replicated:990 catches each target exception and continues;
then _handle_replicated_volume/_handle_single_replica may stop/assemble/create
MD RAID. At1025 it may start nvmeof_agent.NVMeOFAgent.ensure_running.
These are NOT hidden details of an ordinary single-namespace connection.
Root did NOT audit MD/agent bodies. Retaining a verified existing array is
different from creating/reassembling it. Escalate this concrete required branch
with its actual current resource evidence if reached; no speculative blanket
adapter or silently completed/unsupported repair claim.

## Disconnect effects (retention avoids incidental teardown)

disconnect_volume:1069 holds external connect_volume lock and unwraps encrypted
path (undo_prepare_result, unlink_after=True). It can return merely on path
absence, end RAID or flush via LinuxSCSI, then _try_disconnect_all. That helper
at1130 suppresses per-portal errors while attempting others; _try_disconnect
at1153 sends nvme disconnect after Portal.can_disconnect. Its namespace-count
check is a current sysfs snapshot, not exclusion against concurrent users.
Ordinary same-owner retention should avoid this incidental lifecycle teardown;
do not reinterpret force=True or absent path as settled device removal.

utils.connect_volume_undo_prepare_result:362 may unlink encryption symlink after
success and suppress unlink errors. Treat exact reached effect separately; no
generic library wrapper that claims completion after caught uncertainty.

## Source limits and useful tests

Nova volume/nvme.py:40 calls connector then changes CI device_path; CI needs
the finite ordinary writer, never vol.save inside unsettled native closure.
The actual installed connector is richer than Nova's thin driver. Useful
controls: candidate path exists but wrong NQN/namespace; missing hostnqn cannot
create during preflight; old dictionary not mutated; stale cached controller;
late/lost connect followed by caught exception performs no retry/disconnect;
encrypted symlink failure performs no cleanup; current identity distinct from
UNKNOWN settlement. Final required branch matrix is owned by d2 brief, not
expanded by this read-only note. Native/installed host validation remains task7.

## Follow-up: exact reached MD wrappers (root text audit)

Root subsequently read nvmeof.py990–1066 and1279–1430. These source findings
refine the earlier unexamined MD section, without authorizing new MD creation.

- `_is_device_in_raid` accepts the first human-readable `mdadm --examine` line
  equaling `path:` and suppresses ProcessExecutionError into False. It does not
  bind array UUID, member role, event count, level, component size or capacity.
- `_handle_replicated_volume` picks assemble if ANY leg has that weak witness;
  otherwise it reaches `create_raid`. A failed observation must not be converted
  into fresh-array creation in the owned lifecycle path.
- `get_md_name` matches a device substring in `/proc/mdstat`, while `ks_readlink`
  catches every exception. Their alias equality shortcut is not full current
  array/member ownership evidence.
- `stop_and_assemble_raid` loops up to five times, can stop another MD name if
  alias resolution differs, and catches assemble exceptions before retrying.
  This cannot be used as one opaque owned effect or as retention verification.
- `assemble_raid` emits `mdadm --assemble --run <path> <drives...>` (optional -o),
  delegates to `run_mdadm(..., True)`, then returns True. `run_mdadm` ordinarily
  returns only the first output line and can suppress process failures.
- `create_raid` uses -C/-R, raid1, internal bitmap, homehost=any, failfast,
  assume-clean, followed by path-exists polling. It is outside the already
  released healthy-retention / metadata-authorized-assemble scope.
- The installed cached source has an optional import of
  `os_brick.initiator.connectors.nvmeof_agent`; no matching agent module/package
  file exists in the cached site-packages inventory. Thus this installation's
  optional `ensure_running` path is unavailable, not a required invented agent
  implementation. A different installed package adding it needs its own actual
  source qualification; no universal absence or readiness claim.

No mdadm, kernel/sysfs, controller, socket or daemon operation was executed.

## Later MD observer preparation after397 (not a producer release)

Root inspected upstream mdadm4.2 source while the author completes shared mount
confirmation. This is a candidate source profile, not evidence of the installed
target version. Existing no-create/no-stop/no-force and one owned assembly scope
remain; no native probe or process was run.

[Examine.c](https://github.com/md-raid-utilities/mdadm/blob/mdadm-4.2/Examine.c)
71 opens each supplied device O_RDONLY;151-153 chooses export output. Its comment
at122 explicitly allows display even with an invalid checksum. Consequently
successful --examine output alone cannot certify metadata integrity. Keep the
fixed observation independent of scan/config-driven device discovery.

[super1.c](https://github.com/md-raid-utilities/mdadm/blob/mdadm-4.2/super1.c)
667-726 exports level, count, name, human-readable array size, array UUID,
update time, member UUID and events. It does NOT export the role table,
feature flags, exact component/data offset/size or checksum verdict. The normal
formatter at494+ prints checksum correctness; calc_sb_1_csum190-217 defines it.
Therefore an export-only decoder would still leave essential assembly evidence
unobserved; do not treat MD_UUID plus equal events as complete qualification.

[Assemble.c](https://github.com/md-raid-utilities/mdadm/blob/mdadm-4.2/Assemble.c)
1171+ gives explicit runstop==1 a separate path from ordinary enough-members
checks, then may continue an in-progress reshape or start the kernel array.
The installed os-brick --assemble --run wrapper therefore cannot substitute
for explicit member/geometry/reshape/health preconditions. Source body and
helper profile, including reached children, still need a concrete proposal.

[Linux5.14 MD sysfs](https://www.kernel.org/doc/html/v5.14/admin-guide/md.html)
documents per-array metadata/version/geometry/state and per-member state/slot,
with separate sync_action/degraded observations. Active and clean can change
with ordinary I/O; event/update counters are not immutable device identity.
Kernel array state alone does not bind Cinder target namespaces or guarantee
another agent cannot alter membership. Retention and absent-array assembly
need distinct observations and exclusion, not a blanket current-state boolean.

Downloaded source copies (read-only use; SHA256):
- /tmp/lun-mdadm-4.2-Examine.c: 404343dd8239523d485abd2d83d037581c2c02c4a0865ac96ac6393a707540e5
- /tmp/lun-mdadm-4.2-super1.c: 64d0dc36b81dd53421f8b37ee67fbafda7eec604b22a199a4829c53ac810486c
- /tmp/lun-mdadm-4.2-Assemble.c: 7782db4446f68e2036dc5f17ebcb27c3bbd2966933b1f88f3b2d8eaf64889851

## Bounded MD1 observer source preparation after416 (still no producer release)

Root read the same pinned super1.c34-217,2187-2378. A future readonly producer
can decode the bounded raw public metadata instead of treating --examine export
as integrity proof. MD1 header is256 bytes plus2*max_dev, maximum4096 bytes
(max_dev1920). Magic0xa92b4efc and major1 are little-endian. data_offset begins
at128, utime at192; sb_csum216 and max_dev220. dev_number160 indexes dev_roles
at256: it is a permanent device identifier, NOT its RAID role. Spare0xffff and
faulty0xfffe are not ordinary active roles. set_uuid, device_uuid, full role
table, component/data geometry and feature_map are distinct public evidence.

Checksum190-217 zeros the checksum field in its local copy, sums little-endian
u32 words over256+2*max_dev bytes plus a finalu16 if needed, then folds high32
into low32 modulo32bits. It is not CRC32. Exact size/overflow/role-index checks
must precede reads/interpretation. load_super1 reads4096 at metadata1.1 offset0,
1.2 offset4096, or1.0 sector offset ((device_sectors-16)&~7); minimum24sectors.
It validates super_offset but does NOT reject a bad checksum. Its auto-detect
chooses the newest ctime among readable metadata versions; that heuristic is
not ownership proof and must not silently resolve ambiguous old signatures.
All reads must bind the same actual Cinder namespace/block descriptor/size;
no data-area read/write, metadata repair or probe that creates an array.

Feature bits include internal bitmap, recovery/reshape/new offset, replacement,
bad blocks, journal/PPL. These cannot be ignored for assembly. In particular,
the standard os-brick create path uses an internal bitmap; blanket feature_map0
would exclude its normal array. load_super1 may clear its in-memory bitmap flag
when bitmap header/UUID is unreadable or invalid; an owned observer must retain
the original evidence and fail, not silently drop that dependency. Bitmap
header validation/clean-state interpretation remains a separate source seam.
Events/utime/resync progress can change under normal I/O; do not freeze active
retention counters as immutable array identity. Absent-array assembly needs its
own sealed stable member metadata, complete roles and synchronized geometry.

Additional exact helper caveat: Assemble.c1904-1930 updates the mdadm map before
start_array, and if rv==1 on a newly created kernel MD device invokes STOP_ARRAY
as cleanup. start_array1215 calls sysfs_rules_apply after RUN_ARRAY. Therefore a
single process invocation still has known compound/cleanup/config side effects;
do not describe it as one effect solely because attempts=1. The already-required
concrete assembly proposal must account its selected native sequence and errors
or use separately owned fixed leaves. This is evidence for the existing no-opaque-
retry/no-stop rule, not authorization to execute or patch mdadm or widen scope.

## Internal bitmap bounded source preparation after440 (no MD producer release)

Root read mdadm4.2 bitmap.h and Linux6.8 drivers/md/md-bitmap.{h,c};6.8 matches
the already-selected C3 host candidate. A bitmap header is256 bytes, magic
0x6d746962, little-endian numeric fields, array UUID at8, events24,
events_cleared32,sync_size40,state48,chunksize52,daemon_sleep56,write_behind60,
sectors_reserved64,nodes68,cluster_name72..135,pad136..255. Version3 bitmap bits
are host-endian;4 little-endian;5 clustered. Header has NO checksum field: do
not borrow the MD1 checksum or claim a valid header proves bitmap data integrity.

Kernel md-bitmap.c666-765 validates magic, version3..5, chunksize power-of-two
>=512, daemon period (seconds multiplied by HZ) in range, write_behind<=16383,
and persistent-array UUID. For nonclustered arrays events<mddev.events sets
STALE and forces full recovery; it does NOT merely return a benign no-bitmap.
Header comments saying events must be equal or exactly one larger are stricter
than this actual consumer, so do not present them as the implemented rule.
Actual lifecycle policy can require stable complete evidence but must explain it.

Kernel enum values are BIT POSITIONS: STALE1, WRITE_ERROR2, HOSTENDIAN15;
state masks are therefore0x2,0x4,0x8000. mdadm's older enum has literal ACTIVE1
and STALE2 masks; do not confuse these two representations. md_bitmap_read_sb
ORs the on-disk state into runtime flags and updates the in-memory sync_size to
actual resync_max_sectors, so require original range/geometry evidence rather
than relying on a later normalized observation. Clustered header can trigger
md_setup_cluster; it is not an interchangeable ordinary single-host bitmap.

super1.c2618-2644 locates bitmap at signed relative sector offset:
super_offset + (int32_t)bitmap_offset, times512. Check signed bounds/overflow,
reserved region/metadata/data-area separation and the same pinned block/member
identity before any bounded read. Data length in bits is ceil(sync_size sectors /
(chunksize bytes/512)); total storage is256+ceil(bits/8), with allocation alignment
separate from meaningful bits. Validate bound before reading; no unbounded
whole-device scan. Existing active-array bitmap/events can change during I/O and
are not immutable retention identity.

md-bitmap.c1100-1207 loads meaningful bitmap bits; dirty bits drive resync.
STALE causes it to fill bitmap pages with ones and WRITE them, then recovery.
Thus header-valid/state0 alone does not prove a clean or side-effect-free
assembly. A later exact assembly proposal must account bitmap/recovery behavior;
no automatic bitmap repair/full resync, forced assembly, fresh array creation,
STOP_ARRAY cleanup or opaque mdadm retry is released by this source note.
The existing normal internal-bitmap profile remains required, not blanket
feature_map0. No native MD/bitmap/sysfs/device process or reads performed here.

Exact source copies and SHA256:
- /tmp/lun-mdadm-4.2-bitmap.h: d964351c99be3ab927809fe584ba2fe4d2e412925ba13955a1297fe902590967
- /tmp/lun-linux-6.8-md-bitmap.h: e1df0f4c7476bfb79fda057b8259383f41dcd7e27df37a903f73a0ed7f6cd253
- /tmp/lun-linux-6.8-md-bitmap.c: bce23141ef28277332976c0916ae26e34f72dbea30eea4460c87dbe455075835
Sources: https://git.kernel.org/pub/scm/utils/mdadm/mdadm.git/plain/bitmap.h?h=mdadm-4.2 and https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/+/refs/tags/v6.8/drivers/md/ .

## Linux6.8 core source — observer opening trap, after641

Downloaded exact https://raw.githubusercontent.com/torvalds/linux/v6.8/drivers/md/md.c
to /tmp/lun-linux-6.8-md.c, SHA256
78a28f56bb8a2d03d262fe5d12a72bdd0300e5d56807bccb2944fcb541157250.
Local lines298–305 document creation by opening MD device node and default
create_on_open=true; md_probe5842 and add_named_array5850 need separate effect
qualification. Retention observer release explicitly forbids opening MD nodes;
uses selected NVMe member FDs + current array sysfs/holders/alias stat instead.
No host setting changes, native device/sysfs reads/writes or helper execution.
Fixed assembly source direction still under read-only qualification.

## Fixed assembly direction from Linux6.8 core (source only, no release)

Use the exact md.c copy/hash above. A candidate sequence is separately owned
new_array → metadata_version → each new_dev → array_state start.

- add_named_array5850–5878 accepts md_* or mdNNN; mddev_alloc804–851 and
  md_alloc5740–5828 reject existing device/name and expose a kernel-created disk.
- metadata_store4790–4850 selects persistent superblock format with no members.
- new_dev_store4632–4690 imports selected dev_t and binds members;
  md_import_device3763–3828 claims read/write access and loads existing metadata.
- super_1_validate1865+ loads geometry/roles/internal bitmap offset. Do not
  separately invent bitmap placement or SET_ARRAY_INFO with raid_disks>0
  (that initializes0.90 metadata:7211+).
- array_state_store4483–4595 active/readonly calls do_md_run6175–6207. It
  analyzes members, starts personality, loads bitmap and can update metadata.
  Error does not prove absence or permit stop/retry. analyze_sbs3832–3889 can
  discard inconsistent/stale members; require complete matching proof first.
- md-bitmap.c1968–2024 always reaches update_sb474–510 after successful load;
  write_sb_page279–296→md.c1026–1063 issues metadata writes without an array-ro
  guard. readonly is not a harmless trial. Normal kernel metadata bookkeeping
  belongs to the owned start effect; no fresh metadata/bitmap initialization.

Candidate still needs exact identity-pinned sysfs leaves, each grant/result,
exclusion, clean bitmap/member prerequisites, partial/error ownership and alias
publication proposal. Never write inactive/clear, force, repair, retry, or run
mdadm cleanup. Runtime/kernel/udev/module/all-writer qualification is unproved.

## Feature 0x100 clarification after643

Exact Linux6.8 include/uapi/linux/raid/md_p.h:324 names bit256
MD_FEATURE_CLUSTERED, not ordinary bitmap versioning. Local copy
/tmp/lun-linux-6.8-md_p.h, SHA256
13d254e31e493c72d22cbde76e461ead9e57a8e7e77da5d5e7993201339fabfe;
source https://raw.githubusercontent.com/torvalds/linux/v6.8/include/uapi/linux/raid/md_p.h .
mdadm4.2 super1.c:2601–2603 sets its older BITMAP_VERSIONED name only when
st->nodes is nonzero. Linux md-bitmap.c:700–705 consumes clustered bitmap v5
nodes/cluster_name. Therefore permitting feature_map0x101 together with the
selected ordinary v3/v4 nonclustered bitmap is inconsistent evidence. Reject
0x100 also when normal bitmap-offset bit0x1 is set; preserve ordinary bit0x1
support. Root sent this concrete finding to sole author for a negative test and
fix. No new profile, runtime qualification, or absent-array release.

## Reserved metadata extents from the same MD sources after647

md_p.h:281–289 explicitly reserves a badblock log when both offset and size
are nonzero, even without feature8 (nonempty badblock list). mdadm4.2
super1.c:2068–2101 normally reserves8sectors:1.0 relative offset−8;
1.1/1.2 after bitmap or immediately before payload. Validate that signed range
against capacity, payload, superblock and bitmap; exclude it from alternate
signature probes. No badblock-content read needed for ordinary feature8-absent
retention. An absent feature bit is not proof the reserved extent is unused.

Linux6.8 md.c:1758–1767 rounds (256+2*max_dev) up to the namespace queue's
logical block size before checking data overlap. The public checksum spans only
the unrounded header+roles; retained physical metadata extent must account for
that alignment, using the already-bound member's actual logical block size.
md_run:5945–5964 also rejects metadata/data overlap. The fixed parser currently
models header_bytes separately, which should remain distinct from the aligned
reserved extent. Do not infer alignment from512 merely because all MD offsets
use512-byte sectors. Current healthy-array proof and synthetic4Kn controls still
needed; this is source qualification, no native device calls.

## State-transition comments versus actual implementation

md.c:4382–4421 documents array states, but its comment that writing clean to
an inactive array starts without resync does NOT match this6.8 implementation:
array_state_store:4560–4573 returns EINVAL when clean is written with no existing
personality. Likewise action_store:4952 requires a running personality and
sync_request before accepting sync_action=frozen. Do not design a no-resync
start around either assumed pre-start write. Candidate normal start still needs
complete clean members/bitmap evidence and separately owned effects as above.

array_state_show:4440–4475 dynamically reports clean/active/active-idle from
in_sync/safemode; these states need health-policy handling, not immutable identity
equality. read-auto reports MD_AUTO_READ, and a write can transition it to normal
active behavior. This note releases no writes or assembly implementation.

## Actual MD sysfs units/format for the retention producer

Linux6.8 md.c:4730 component_size returns dev_sectors/2 (KiB), not sectors;
rdev_size_show:3390 likewise returns rdev->sectors/2. dev-*/offset:3306 returns
512-byte sectors. array_size:5412 normally returns the literal default, or KiB
when external_size is set; block sysfs size supplies the actual sector count.
uuid_show:4289 emits %pU UUID formatting; compare normalized bytes, not mdadm's
colon-separated words. slot_show:3206 returns the current member role, not the
MD1 device_number index. These are source facts, not runtime observations.

## First legacy-absent format classification source after666

Installed os-brick6.11.1 create_raid1384–1416 passes internal bitmap, homehost=any,
failfast and assume-clean, but NO explicit metadata format. CI cannot establish
the historical MD1 version from connector shape. _handle_replicated_volume
1049–1053 uses protected alias as device/name, which alone is not identity.

mdadm4.2 super1.c:2201–2237 tries minor versions0,1,2 then selects latest ctime.
The actual offsets at2257–2276 are the same three fixed MD1 locations already
qualified. It reads4096 bytes at each (2291+) and subsequently a bitmap header;
this may touch guest payload at nonmatching format offsets. The owned classifier
must explicitly acknowledge that limited read, avoid raw bytes/digests/logs,
validate checksum/ranges/features unlike this loader, and reject ambiguity rather
than choose ctime. Source URL additionally verified via official project mirror:
https://github.com/md-raid-utilities/mdadm/blob/mdadm-4.2/super1.c .
Earlier kernel.org/googlesource web render requests failed; cached exact file
and its already-recorded SHA256 supplied the line-level source evidence.

This source fact supports a separately scoped finite format-classifier read
policy; it does not retroactively allow active-retention payload probes or any
assembly write. See explicit release at END D2 brief after666.

## Kernel module-request semantics inside MD start, after668

Author correctly identified md.c:5921 unconditional request_module before
find_pers:5990. For already-qualified level1 this request is md-level-1.
array_state_store and RUN_ARRAY:7832 both reach do_md_run; no non-request public
start route was found in the reviewed Linux6.8 source. Existing RAID1 module
presence does not suppress the request at this call site.

Exact Linux6.8 kernel/module/kmod.c downloaded read-only to
/tmp/lun-linux-6.8-kmod.c, SHA256
8f22395c8168bfc196dd4e64045a82f2e5e7652b79f63037442979e3705db937;
https://raw.githubusercontent.com/torvalds/linux/v6.8/kernel/module/kmod.c .
__request_module:123–168 may reject disabled/security/rate-limit cases or join
a duplicate request, otherwise invokes call_modprobe with UMH_WAIT_PROC for
synchronous request. call_modprobe:66–105 uses configured modprobe_path and
fixed argv -q -- <module>, with UMH_KILLABLE. It is a real kernel-triggered
usermode helper possibility, not a no-op proof from loaded-module presence.

Model the actual kernel request along with sync_blockdev/invalidate and normal
MD/bitmap metadata bookkeeping inside the separately owned start effect. It is
not a process-free/no-write trial. Proposal must carry actual host loader/config/
module/udev profile and failure/uncertainty qualification; custom helper/hooks
cannot silently inherit evidence for the standard profile. No direct modprobe,
autoload disabling, host setting change, or native operation is authorized.
All of this is source evidence; exact full assembly proposal is still pending.

## Root assembly proposal corrections after670 (now released at END brief)

Empty freshly allocated mddev is observed as clear, from md.c4440–4475 and
zero/empty initial state; proposal's inactive expectation was corrected.
No write of clear is allowed. Python3.11 os.write docs explicitly state automatic
retry on interrupted syscall when signal handler does not raise:
https://docs.python.org/3.11/library/os.html#os.write . A claimed one-send sysfs
effect therefore needs a fixed non-retrying libc/syscall leaf, not merely one
Python os.write invocation. Source qualification and fake ABI controls required;
no actual syscall was issued here.

The full after670 assembly proposal is implementation-released with seven
corrections/details at END D2 brief. Earlier statements above that the proposal
is pending are historical. Retention, classifier, allocation/metadata/member/
start/alias and later-consumer obligations remain separate; no native acceptance.

## Meaningful clean bitmap bits for absent restoration

Same Linux6.8 md-bitmap.c:780–796 adds sizeof(bitmap_super_t)*8=2048 bits to
chunk index, so data starts at byte256. storage_alloc:817 uses ceil(chunks/8).
md_bitmap_init_from_disk:1191–1201 tests only indices i<counts.chunks: native
test_bit for BITMAP_HOSTENDIAN, otherwise test_bit_le. read_sb:729–732 ORs the
header state and additionally sets HOSTENDIAN for version3. Under the selected
x86_64 host profile native and little bit ordering agree; only the low-order
meaningful bits of the final partial byte count. High padding bits and the rest
of the reserved region need not be zero. Other architectures are not qualified
by this source/fake profile. Active retention still does not inspect/freeze bits.
Absent restoration streams only validated bitmap metadata extent and returns
finite counts/clean proof, never raw bitmap data or a payload digest.

## Actual module-helper and udev profile source after688

Read official pinned source via web; five-file curl attempt failed DNS and
created no usable local source copies. No hashes are claimed for these files.
Linux6.8 kernel/umh.c60-105,119-162 documents init-root FS inheritance and
executes helper from an unbound workqueue, not directly in the requesting
container task. Container /sbin/modprobe and /etc are therefore insufficient
evidence when they differ from the kernel helper's host root. Source:
https://raw.githubusercontent.com/torvalds/linux/v6.8/kernel/umh.c

kmod31 modprobe.c797 consumes MODPROBE_OPTIONS before argv. -D sets dry_run,
ignore_loaded and do_show (846-850); print_action517-538 can emit private
install-command/options text. libkmod-module.c1350-1363 skips both install
execution and insertion under DRY_RUN. A bounded fixed --show-depends query
may observe the positive dependency graph, but only with actual helper-root
executable/config identity and fixed environment. Capture valid stdout/stderr
privately; never log/hash/serialize rejected command/options. Empty success,
blacklist filtering or version text alone does not qualify the graph. Native
probe implementation is not yet released; no process has been run here.
https://raw.githubusercontent.com/kmod-project/kmod/v31/tools/modprobe.c
https://raw.githubusercontent.com/kmod-project/kmod/v31/libkmod/libkmod-module.c

libkmod.c59-64 default directories: compiled SYSCONFDIR/modprobe.d,
/run/modprobe.d, /usr/local/lib/modprobe.d, /lib/modprobe.d. Module index
families are listed49-58. libkmod-config.c837-904 also reads modules.softdep
and /proc/cmdline; duplicate basenames follow effective-directory precedence.
Do not fabricate an /etc manifest or claim one configuration filename covers
the actual loader. Public identity observations must remain distinct from
unqualified/custom configuration contents and runtime immutability assumptions.
https://raw.githubusercontent.com/kmod-project/kmod/v31/libkmod/libkmod.c
https://raw.githubusercontent.com/kmod-project/kmod/v31/libkmod/libkmod-config.c

mdadm4.2 udev rules are NOT alias-only. arrays.rules18 invokes mdadm detail,
26 builtin blkid,33 requests mdmonitor.service. assembly.rules30 invokes
incremental on add/change,32-33 invokes mdadm -If on remove. Exact conditions,
effective rules/configs and monitor behavior matter; filenames/digests alone
do not establish harmless side effects or participation in Nova reservation.
No udevadm test/control, host configuration change, daemon or device action
was performed. Full external/all-writer qualification remains explicit.
https://raw.githubusercontent.com/md-raid-utilities/mdadm/mdadm-4.2/udev-md-raid-arrays.rules
https://raw.githubusercontent.com/md-raid-utilities/mdadm/mdadm-4.2/udev-md-raid-assembly.rules

Finite event follow-up: Linux6.8 md.c5799 calls add_disk, which emits disk ADD
in block/genhd.c483; md.c5817 additionally emits MD-kobject ADD. Member bind
2486/new_dev4632 creates kobjects/links/holders, without an explicit namespace
block CHANGE in those functions; block/holder.c has no uevent call. do_md_run
6201 emits MD disk CHANGE after capacity notification. This does not prove
absence of every indirect event. mdadm arrays.rules clear/inactive readiness
check is relevant to initial ADD; assembly.rules has no KERNEL md exclusion.
Its ID_FS_TYPE test can match nested MD payload after blkid on an active array.
No payload probe or blanket alias-only profile is justified by these sources.
https://raw.githubusercontent.com/torvalds/linux/v6.8/block/genhd.c
https://raw.githubusercontent.com/torvalds/linux/v6.8/block/holder.c

Monitor.c238-243/910+ can move spares and supports configured alert commands.
Incremental.c213 calls conf_test_metadata only without matching ARRAY entry;
config.c992-1015 applies yes/homehost/no precedence. AUTO -all alone therefore
does not qualify all incremental outcomes. Actual effective rules, root,
configuration and external actors remain deployment requirements. Candidate
loader observer now implementation-released at END brief, native testing not.
https://raw.githubusercontent.com/md-raid-utilities/mdadm/mdadm-4.2/Monitor.c
https://raw.githubusercontent.com/md-raid-utilities/mdadm/mdadm-4.2/Incremental.c
https://raw.githubusercontent.com/md-raid-utilities/mdadm/mdadm-4.2/config.c

Linux md_new_event335-345 increments a counter and wakes /proc/mdstat poll
waiters; it is not itself a kobject uevent. This still allows existing monitors
to observe member changes, so it is not evidence that no external actor runs.
kmod31 tools/kmod.c147-168 dispatches compatibility commands from argv[0]
basename. Preserve actual modprobe call-path when hashing/pinning its resolved
kmod executable; executing resolved kmod with modprobe options selects another
dispatcher. A finite symlink/parent/binary identity relation is needed.
https://raw.githubusercontent.com/kmod-project/kmod/v31/tools/kmod.c

Odd-sector clarification: md.c3390 and4730 expose member/component KiB via
integer sectors/2. Header data_size and size remain exact sectors (1861,1888).
Compare the sysfs floor with exact header counts, retaining actual block size;
do not reconstruct an exact low sector bit from KiB or assert legal MD1 RAID1
counts are always even without source evidence. Author independently flagged
this issue and has received these source locations.

kmod31 version query seam: modprobe.c900-904 emits PACKAGE/version then
KMOD_FEATURES and jumps to done, before log_open927, kmod_new954,
load_resources962 and module probing. Environment option parsing797 occurs
earlier, so the fixed environment remains required. configure.ac1-5 identifies
package kmod/version31; feature construction calls list ZSTD86, XZ96, ZLIB106,
LIBCRYPTO116, EXPERIMENTAL136 and define KMOD_FEATURES258. Exact feature macro
implementation was not retrieved (web cache/access failures), so no exact
second-line literal or universal build configuration is claimed. Observed
version text plus binary identity is candidate evidence, not vendor proof.
https://raw.githubusercontent.com/kmod-project/kmod/v31/configure.ac

print_action517-537 further qualifies builtin output: NULL path plus BUILTIN
initstate emits builtin and module name; an unresolved nonbuiltin alias emits
nothing. Loadable insmod output contains a separator before options even empty.
Do not invent builtin dependency graph from loadable MD/raid1 shape. Exact
CC_FEATURE_APPEND macro remained unavailable on official raw/tree/mirror routes;
root stopped that lookup. A strict five-signed-known-token admission parser is
our finite supported candidate format, not verified universal build output.
Actual binary/output compatibility stays UNRUN; no general parser is required.

## Alias parent creation policy after716

Installed os-brick6.11.1 nvmeof.create_raid1384-1428 delegates to mdadm and
does not set a /dev/md directory mode. Exact mdadm4.2 config.c185-196 defaults
mode0600, or0660/gid6 under DEBIAN; CREATE owner/group/mode can override242-290.
Exact tagged4.2 mdopen.c fetch failed. Primary-source excerpts at other commits
show non-udev mkdir0700 followed by configured chown/chmod, but no exact4.2
mdopen source qualification is claimed from those adjacent revisions.
https://raw.githubusercontent.com/md-raid-utilities/mdadm/mdadm-4.2/config.c

Chosen explicit ordinary udev-profile policy derives from systemd255:
udev-node.c66-90 node_symlink requests mkdir_parents_label(slink,0755) before
relative alias publication; udevd.c327-332 requires root and sets umask022.
mkdir-label.c14-22 additionally handles SELinux/Smack; basic/mkdir.c33-35
can chmod/chown. Our one-component mkdir cannot claim this whole MAC behavior.
Missing parent policy0755/0:0 is released at END brief, with actual worker
filesystem IDs/umask and parent ownership/no-SGID prerequisites and postcheck.
Existing directory retained unchanged; no hidden chmod/chown/global umask change.
https://raw.githubusercontent.com/systemd/systemd/v255/src/udev/udev-node.c
https://raw.githubusercontent.com/systemd/systemd/v255/src/udev/udevd.c
https://raw.githubusercontent.com/systemd/systemd/v255/src/shared/mkdir-label.c
https://raw.githubusercontent.com/systemd/systemd/v255/src/shared/mkdir-label.h
https://raw.githubusercontent.com/systemd/systemd/v255/src/basic/mkdir.c

CPython3.11.15 posixmodule.c4368-4395 uses one mkdirat when dir_fd supplied;
8404-8434 uses one symlinkat. Neither POSIX branch has an EINTR retry loop.
Do not transfer os.write's automatic retry semantics to these two functions.
Linux6.8 fs/proc/array.c163-187 reads task fs umask and emits four UID/GID values
including filesystem IDs. Private /proc/thread-self/status observation can
qualify the actual worker without mutating process-global umask.
https://raw.githubusercontent.com/python/cpython/v3.11.15/Modules/posixmodule.c
https://raw.githubusercontent.com/torvalds/linux/v6.8/fs/proc/array.c

## Alias target identity source follow-up after726

Root source review: `normpath` of retained target permits intermediate path
components whose symlinks can change actual VFS resolution. Direct MD array
observation alone does not prove such retained alias target. Prefer finite
exact `../<name>` or `/dev/<name>` syntax under pinned /dev and /dev/md, or
prove every traversed component; this is a correctness finding, not a new
native source gate. `readlinkat` with empty path operates on the held symlink
FD obtained using O_PATH|O_NOFOLLOW since Linux2.6.39, as documented at
https://man7.org/linux/man-pages/man2/readlink.2.html lines68–71. No actual
filesystem syscall test performed. Native/fake ABI coverage belongs to author.

After730: concrete finding corrected and root checked four scoped fake tests
(.174s, exit0): finite exact target ../name or /dev/name, content read through
held link FD using empty-path readlink.728 resolved alias check alone was not
sufficient because observe accepts candidate absence. Full durable publication
and later consumer remain unaccepted. Installed os-brick nvmeof.py1431–1449
end_raid loops up to10 stop attempts then remove_raid/os.remove;1071–1124 uses
/dev/md/ prefix and additionally disconnects controllers. This composite cannot
be claimed one fixed native effect. No runtime syscall or connector invoked.

## Readonly source preparation for explicit later MD disconnect after732

Existing pinned Linux6.8 md.c (same SHA256 recorded above), not executed:
array_state_store4525–4533 maps inactive to do_md_stop(mode2,NULL), clear to
mode0,NULL; STOP_ARRAY ioctl7754 uses mode0,bdev. do_md_stop6450–6525 freezes
recovery and calls stop_sync_thread before checking openers/sysfs activity and
returning EBUSY. Thus failure cannot universally mean no prior effect. Success
uses __md_stop_writes6316–6343 (bitmap flush, possible clean superblock update),
__md_stop6360 (bitmap/personality teardown), capacity0, then export_array and
md_clean for mode0, plus notifications. These intrinsic effects need the owned
explicit disconnect boundary and uncertain-result policy. This source note does
NOT release clear/inactive as setup compensation or cleanup, nor choose a final
disconnect ABI. Actual native test/runtime/all-writer evidence remains absent.

## Native consumer seam inventory after737

Current local Nova source: LibvirtDriver._get_volume_driver2106–2161 returns
cached ordinary NVMe without _storage_mutation_scope; scoped storage_adapters
volume_driver786–825 rejects NVMe. _connect_volume2163 directly calls connect
and has encryptor-failure rollback disconnect; _disconnect_volume2231 performs
_detach_encryptor before volume driver. Therefore actual volume/nvme.py39–63
connect/disconnect is the narrow shared connector boundary, with earlier crypto
boundary still requiring the owning flow's check. Extend is also a writer:
volume/nvme.py57–63 calls connector.extend_volume; installed os-brick
nvmeof.py1234–1237 calls mdadm --grow --size max for /dev/md/. Include all three
in current guard inventory, including feature-OFF persisted reservations.
Existing volume/mount.py139 and wrappers1070–1099 provide an analogous fixed
reader-refresh under local host gate, not MD-specific qualification. No actual
connector, syscall, DB test or process invoked by root.

## Legacy CI and additional consumer evidence after752

Installed nvmeof.py53–74: original keys nqn/transport_type/target_portal/
target_port, optional volume_nguid/ns_id/host_nqn.648–678 converts only when
volume_replicas and target_nqn are both absent, sets vol_uuid=None and replaces
old fields with target_nqn/portals; alias and device_path remain. No replicas
means is_replicated=False, not no MD consumer: get_volume_paths736–771 prefers
device_info.path then device_path before replication checks. Thus protected
no-list old/modern device_path=/dev/md/... still reaches end_raid or grow. Pure
guard must not instantiate Props: Target.__init__330–365 may glob devices when
selectors are absent; from_dictionary_parameter688–700 discovers controllers.
_connect_target904–916 rescans LIVE controllers, broader than namespace selector
equality; incomplete selectors cannot silently exempt the same subsystem.

PVS source correction: kind volume_extended, phase compute_volume_extended,
intent binding/baseline/source/requested_bytes/encryption. But current
compute/pvs_resize.py21 PROTOCOLS=iscsi,fibre_channel,nfs,rbd and source() rejects
NVMe before dispatch; storage_adapters.extension_volume_driver828–841 also
returns an adapter which rejects NVMe. Accepted _pvs_resize_scope→NVMe is NOT
shown by current source. Do not widen PROTOCOLS; ordinary unscoped NVMe extend
remains a real writer.

Actual-host evidence: manager._get_instances_on_driver748–766 reads DB instances
by hypervisor UUID without host filter; _destroy_evacuated_instances786–863 on
source invokes destroy for an instance that may already name destination host.
Driver cleanup1817 calls disconnect. The earlier lun_source_cleanup boundary
may guard particular owned paths but does not make instance.host local authority.

## Legacy consumer swallowed uncertainty source after792

Readonly installed dependencies under .venv/lib/python3.11/site-packages; no
native execution. This is why wrapping only the whole connector call cannot
prove that all its effects have settled, even when it returns normally.

- os_brick/initiator/connectors/nvmeof.py1431–1449 end_raid catches Exception
  around repeated stop and remove/unlink. run_mdadm1279–1293 and
  is_raid_exists1458–1475 can suppress ProcessExecutionError.
- oslo_privsep/comm.py49 defines PrivsepTimeout(Exception); Future.result121–129
  converts elapsed waiting into ERR, and send_recv182–200 drops the pending reply
  entry. It does not cancel daemon work. daemon.py207–222 imports/raises the ERR
  class. A late effect can therefore outlive the local timeout.
- os_brick/exception.py229–236 ExceptionChainer.__exit__ returns True whenever
  catch_exception is true for ANY exception class. A private BaseException abort
  escapes end_raid's Exception loop but can still be swallowed by forced chainer
  blocks. Check sticky state after each suppression and before every next effect.
- os_brick/utils.py325–350 encrypted connect result uses global link_root and on
  exception calls disconnect_volume. Undo wrapper394–425 uses global unlink_root
  after an inner normal return and suppresses its exception. A connector executor
  copy cannot intercept these global calls; finite private decorator handling is
  required, without shared/global mutation.
- os_brick/exception.py239 ExecutionTimeout extends ProcessExecutionError.
  privileged/rootwrap.py135–160 defaults raise_timeout to check_exit_code; false
  can convert timeout into a normal ('', msg) return. Private qualified executor
  must preserve timeout as explicit uncertainty independently of expected settled
  nonzero read-probe handling. Root suggested source-backed raise_timeout=True,
  author must cover its exact native-leaf contract with fakes.

The new receipt reports a fixed legacy call's completed local lifetime, not one
syscall, MD identity, resource absence, or permission to retry. Full source seam
inventory/late-worker controls remain required; actual typed MD detach is separate.

## Owned upper crypto MD header-open source after870 reconnect

Root read existing pinned local Linux6.8 md.c:5842 md_probe, 5770+ allocation,
7907 md_open and 6450+ do_md_stop. md_probe can create a disk and emit ADD events
when create_on_open is true. md_open checks MD_CLOSING and increments openers,
not the proposed active-state precondition. Holding an open descriptor later
participates in stop exclusion but does not close the race before initial open.

Primary source read through web, no new local source/hash claimed:
https://raw.githubusercontent.com/torvalds/linux/v6.8/block/bdev.c
blkdev_get_no_open invokes blk_request_module if the inode is absent and
CONFIG_BLOCK_LEGACY_AUTOLOAD is enabled. bdev_open_by_dev calls this before
bd_prepare_to_claim, so O_EXCL does not prevent that initial autoload/probe.
Release also reaches device-event checks and possible last-close sync. This is
source qualification only; no native open, syscall, device or host-setting test.

Root read actual ordinary_luks._opened and libvirt.probe_luks_header_regions:
both open O_RDONLY after stat/realpath, then verify descriptor/path identity.
Those checks do not alone prove no intervening MD create/reuse effect. Proposed
selected sysfs active-state witness is useful as a fail-closed prerequisite,
not sufficient to promote MD-node opening into the pure retention observer.
The separate owned upper consumer may execute bounded header leaves inside its
already DISPATCHED private permit and retain UNKNOWN on any drift/uncertainty.
Native runtime still requires actual kernel/config/all-writer/event qualification.

Readiness refinement: local md.c array_state_show4435+ returns active-idle for
an active personality in safemode; it is not an inactive object. write-pending
represents pending superblock change and must be classified explicitly, not
interpreted as device absence. The released short active-state list was not
intended to exclude normal active-idle. No array_state writes are added.

## Remaining direct unlink seam found after873

Root read current connector_copy and installed os-brick6.11.1 end_raid1431–1447.
The private copy replaces _execute, LinuxSCSI executor and _try_disconnect_all,
but end_raid still invokes os.remove(device_path) directly inside a broad
Exception catch. An unlink failure can be swallowed and outer disconnect can
continue to controller disconnect; command-timeout coverage825 does not cover
this direct native effect. disconnect1108 also uses os.path.exists, which may
collapse access/stat errors to false. Author accepted finite private method/
strict-existence handling before common upper activation, with actual forced
end_raid unlink failure and no-next-effect/confirmation controls. No shared
module/global patch; no new managed MD teardown/compensation release.

## Outer exception cleanup before common activation after907

Current LegacyCall.__exit__ converts private Uncertain to ordinary conflict after
UNKNOWN handling and clears instance._ordinary_nvme_invocation. Existing unscoped
DriverVolumeBlockDevice._legacy_volume_attach648–661 catches Exception and calls
unwrapped Cinder terminate_connection; _volume_attach753–766 calls
attachment_delete. Manager _attach_volume8375+ can then perform a second
attachment_delete/unreserve. Cinder API terminate_connection has a500 retry
decorator; attachment_delete retries500/504. A local driver-only rollback guard
is therefore insufficient to suppress remote compensation after UNKNOWN.

Initial build: _build_resources yield2959/except2960+ invokes
_shutdown_instance2975. It calls driver.destroy3225 then Cinder
attachment_delete3271 or terminate/detach3278+. Driver destroy/cleanup are guarded
by lun_startup.driver_boundary: do NOT infer they necessarily execute through
retained authority. But _build_resources converts cleanup failure to
BuildAbortException2985; _build_and_run_instance generic Exception2807+ can also
convert errors to RescheduledException. Outer _do_build_and_run_instance2586+
then calls _cleanup_volumes2590 and nils host/node before error state.
_cleanup_volumes3322–3349 catches failed _detach_volume and nevertheless calls
Cinder delete for delete_on_termination. Thus even a refusing destroy/detach
backstop does not by itself block all cleanup. Reschedule paths can also nil
host/node, delete Placement allocation and cast build again.

Author proposed a fixed safe public NovaException subtype for unresolved
ordinary NVMe calls, retaining no raw/key text and never sending private
BaseException over RPC. Exact proposal must preserve it through cleanup and
conversion boundaries, including enter/publication/confirmation-loss cases,
and explicitly retain current owner/resource state until resolution. Ordinary
unrelated failure handling should remain. Proposal pending before activation;
normal format work independent. This is source-only, not integration proof.


### Root cross-cell outer consequence source trace after1013 (not activation)

Read in current source, no tests/code changed by root:
- conductor/tasks/base.py18–26 rollback_wrapper catches all Exception and calls
  self.rollback; TaskBase.execute applies it. Fixed ordinary incomplete currently
  reaches that destructive rollback chain unless explicitly preserved.
- tasks/cross_cell_migrate.py CrossCellMigrationTask._execute816 calls subtask
  execute; rollback853 visits all completed tasks in reverse order.
- TargetDBSetupTask.rollback201 hard-deletes target Instance and cascading BDMs.
- PrepResizeAtDestTask._execute308 creates port bindings then attachments BEFORE
  compute RPC; rollback351 deletes port bindings and newly created attachments.
- PrepResizeAtSourceTask._execute420 stores state/flavors, creates snapshot image
  then RPC; rollback449 deletes that image.
- FinishResizeAtDestTask._finish_snapshot_based_resize_at_dest505 catches generic
  Exception at533 and clears source task_state/sets ERROR/saves before rethrow.
- ConfirmResizeTask.rollback1055 and RevertResizeTask.rollback1436 change migration
  and instance state and send notifications on any exception.
- tasks/migrate.py301 invokes CrossCellMigrationTask.execute. Its rollback395
  marks migration error then reverts held Placement allocations.
- conductor/manager.py _cold_migrate379 generic catch412 refreshes instance then
  clears task_state and notifies; migrate_server331 wraps in existing EventReporter.
  confirm/revert_snapshot_based_resize2189/2208 call task.execute under existing
  wrap_instance_event. Those event wrappers were already typed-safe locally.

Finite remaining consequence preservation needs task wrapper + actual task inner
finish handler + conductor outer handler, and direct completed-task rollback
entrypoints must not undo exclusions when passed the fixed incomplete type.
Earlier live-only/new receiver checks cannot cover this chain. Readiness must
use each existing source/target context before its first resources are created,
not target-cell router for source. This note is source evidence, not release of
common activation, ordinary cross-cell runtime proof, or managed cross-cell
support (new LUN feature still rejects cross-cell by plan).


### Root same-cell preparation and confirm source trace after1030

Conductor tasks/migrate._preallocate_migration136–165 creates source_compute,
source_node, instance/type/status pre-migrating; destination is not yet assigned.
Reschedule reuses a pre-migrating record, possibly with previous destination.
manager._prep_resize6374+ stashes flavor/old_vm_state/saves, can update PCI request
allocations, then RT.resize_claim; RT._move_claim267+ calls
_claim_existing_migration410–425 to set destination/self/node/id/host and save.
Therefore early prep compatibility cannot require a pre-existing fresh destination
binding as the live helper does. Use actual selected receiving self/node and
fresh source/cell correlation; don't prewrite destination to manufacture proof.

Actual cold source _resize_instance6810+ changes migration/status and instance
then powers off/transports; after source cleanup it saves Instance.host/node to
destination, status RESIZE_MIGRATED and casts finish. Confirm runs on source with
current Instance on destination; revert runs at destination then finish_revert on
source. Phase-specific current-location checks required, not live helper reuse.

Current manager.confirm_resize do_confirm_resize5490–5525 has unconditional
finally after _confirm_resize: deletes source Placement allocations, scheduler
instance info and stashed flavor even when fixed incomplete escaped. Existing
internal typed guards do not cover this outer finally. Included in already
released finite consequence-retention work: preserve exact fixed incomplete,
keep ordinary success/error cleanup behavior; actual wrapper regression needed.


## Root selected Linux6.8 later-detach source qualification after1141

Read-only source lookup 2026-11-18; no syscall, device, service or remote storage
operation executed. New local caches and SHA256:
- /tmp/lun-linux-6.8-nvme-sysfs.c: 45bf424bb8bb36e026da86e5350a7ba150b2c60ce94ed3bb3899dde1d963466d
- /tmp/lun-linux-6.8-nvme-core.c: 11a918e7ddacde7f3644375d2f34f2795a4ff1e459dfd73e8fc469e5797f497e
- /tmp/lun-linux-6.8-nvme-tcp.c: d08f43df773ad401d55d109ff54ee684dc13400980e91d1aa9256a5ff6af9539
- /tmp/lun-linux-6.8-nvme-rdma.c: adf334030e64346a8243457514ea394a28f53616112170682ffc6816fdd40e9c
Existing md.c SHA256 reconfirmed 78a28f56bb8a2d03d262fe5d12a72bdd0300e5d56807bccb2944fcb541157250.
Line numbers below refer to these actual raw files (web text line numbers differ).

[sysfs.c341-354](https://github.com/torvalds/linux/blob/v6.8/drivers/nvme/host/sysfs.c#L341):
nvme_sysfs_delete requires STARTED_ONCE, removes its own sysfs attribute, and calls
nvme_delete_ctrl_sync. Thus the selected sysfs entry is synchronous, unlike the
separate async nvme_delete_ctrl entry. It returns count even if self-removal did
not win. Attribute disappearance alone is NOT controller teardown completion.

[core.c212-252](https://github.com/torvalds/linux/blob/v6.8/drivers/nvme/host/core.c#L212):
_sync only executes deletion if change_ctrl_state succeeds; the void API does not
report losing that transition. The deleting path flushes reset work, stops
controller workers, removes ALL its namespaces, invokes transport deletion and
unregisters the controller. core.c3793-3836 and4067-4105 also remove namespace paths,
synchronize readers and stop the last multipath head; deleting one controller can
affect every attached namespace. core.c4475-4485 cancels/stops auth, keepalive,
failfast and event work. core.c4513-4520 removes the controller device. The success
condition for a userspace caller therefore also needs exact terminal observations,
not just a full write return. core.c2294-2316 shutdown can fail internally.

[TCP teardown](https://github.com/torvalds/linux/blob/v6.8/drivers/nvme/host/tcp.c#L2124)
and [RDMA teardown](https://github.com/torvalds/linux/blob/v6.8/drivers/nvme/host/rdma.c#L929):
TCP2124-2150,2295-2306 and RDMA929-959,2149-2160 quiesce/synchronize queues, cancel
requests and release transport queues. Their shutdown callers ignore the return
from nvme_disable_ctrl. Even positively observed local controller removal is not
proof of remote data persistence or SAN fencing. Stop callbacks TCP2335-2339 and
RDMA960-966 flush error work and synchronously cancel reconnect work. Intrinsic
kernel work remains inside the selected owned effect; do not substitute a CLI
wrapper with retries or claim one syscall has no downstream effects.

[MD lifecycle](https://github.com/torvalds/linux/blob/v6.8/drivers/md/md.c#L6450):
Existing clear analysis after732 remains applicable. do_md_stop mode0 disassembles;
md_clean6259+ clears size, level, metadata and timestamps. mddev_unlock864-920
removes member kobjects and releases their block references before store returns.
md_attr_store5666-5685 then drops its active reference. When unused, __mddev_put682+
marks MD_DELETED and queues delayed deletion;5713+ drops kobject, and5688+ removes
the gendisk. A correct post-clear observation must allow either the SAME empty
clear object or its complete disappearance, without requiring readable
array_state after deletion began. Membership/holder removal follows2587-2628.
No MD block-node open may be used to hold/probe the object: that can recreate it.
Successful stop is not a promise that member metadata bytes stayed unchanged.

Root design disposition (implementation inference, not an ABI runtime proof):
- One fixed clear/write or selected-controller delete/write may be included in
  the existing sealed compound detach receipt, with each result settled before
  the next step. Separate replayable child phases are not required.
- Accept local terminal absence only after the SAME owned write positively
  returned and exact pinned preidentity was checked. Timeout, short write, EINTR,
  lost worker result, replacement or unclassified state retains UNKNOWN even if
  a later scan looks absent. Never resend the write or compensate.
- A bounded readonly wait for exact terminal state is distinct from effect retry.
  Attribute absence alone and udev alias disappearance are insufficient. Any
  replacement identity fails closed; no adoption of the replacement.
- Kernel source does not close userspace exclusivity, alias unlink TOCTOU,
  shared-namespace consumers, compiled profile or all-writer qualification.
  Installed Portal.can_disconnect266-292 checks only namespace count/identity;
  it supplies no guest, BDM, migration, mount or process ownership proof.
- Current-use query remains a separate design boundary: Service first, own
  Instance/journal, bounded scalar BDM pages; no peer Instance locks. A fresh RR
  session does not make later plain SELECTs current after an earlier consistent
  read, nor serialize nonparticipating host-assignment writers. Local-positive,
  definitely-remote and unresolved-source states must remain distinct. All-cell
  retention is a conservative intermediate, not exact local compatibility.
No typed teardown implementation/native execution released solely by this note.


## Root-confirmed swap writer gap after1148 (current Nova source)

Author found, root fullread: LibvirtDriver.swap_volume2662-2718 connects newCI,
then performs guest copy/pivot and disconnects oldCI. Its new common connect
receipt has completed before the guest switch. ComputeManager._do_swap_volume
8950-9053 only saves new BDM after _swap_volume returns. Existing BDM can still be
FC and there need be no Migration record. Thus exact current BDM/domain inventory
alone does not close this incoming native-use gap under the host MD gate.

Actual libvirt _swap_volume2585-2660 sends best-effort abort_job when unscoped,
undefines persistent configuration, copies/polls/pivots, converts copy exceptions
to VolumeRebaseFailed and unconditionally writes configuration in finally.
Outer swap disconnects new target on that error. Manager _swap_volume8786-8927
ordinary catch compensates Cinder and its finally terminates/deletes connection
and completes migration. BDM save happens later at9046. A wrapper only around
connect, only around driver swap, or an outer normalization after those catches
is insufficient. Existing native-LUKS swap refusal is intentional compatibility.

_init_volume_connection8731+ initializes/updates the Cinder attachment before
new target protocol is known. A finite reservation design must state its
pre-discovery potential-resource boundary. Existing Cinder *_once methods can
avoid client retry, but storage_adapters.CinderAPI expects typed removal proofs;
blind reuse as an arbitrary call wrapper is not accepted. Author prepares exact
fixed lifecycle proposal before implementation. No root source/tests edited.

### Root complementary incoming-use source map after1167

Read-only map, NOT all-writer qualification or typed MD teardown release.
Actual ordinary Libvirt connect callsites are attach_volume, swap_volume,
_get_guest_storage_config, _create_domain_setup_lxc and pre_live_migration.
The active finite swap implementation addresses its separate old-FC/new-NVMe
interval;1167 only verifies connect_new one-use, not the entire manager path.

Ordinary attach: compute.API._create_volume_bdm5019+ reserves a BDM before
RPC attach. DriverVolumeBlockDevice._legacy_volume_attach633+ and
_volume_attach716+ call actual virt_driver.attach_volume BEFORE saving returned
CI to BDM. Libvirt attach_volume2501+ completes common _connect_volume before
guest.attach_device. Therefore a local volume BDM with missing/malformed CI is
potential unresolved use throughout this interval; it must never be classified
as known non-NVMe or as no user. Initial positive record alone does not establish
the native lifetime. API._attach_volume5150+ destroys BDM on send exception,
manager attach_volume8497+ has generic-error BDM deletion, and legacy publication
_correlation permits call_only for absent/nonmatching BDM. Need explicit source
argument for any absent-row incoming path before claiming a destructive negative;
this is a question to resolve, not an asserted reached transport race or new fix.

Boundary reminder: merely requiring BDM presence at common-connect publication
would not by itself span later BDM deletion after that transaction. The intended
negative-use proof must account for the full native-use interval until guest/BDM
publication, or a source-qualified shared writer exclusion across that interval.
Do not turn a fresh current-row observation into a lifetime ownership claim.

Initial build: manager._prep_block_device2260+ uses attach_block_devices without
do_driver_attach; update_db42+ and _legacy_volume_attach/_volume_attach save CI
before later guest-storage preparation. refresh_connection_info854+ is likewise
decorated with update_db, so its returned current CI is saved before continuation.
That helps locate incoming use but is not peer-assignment fencing. LXC setup
connects before disk_api.setup_container; current BDM/protocol and actual mount
dependencies must remain in the final source map, not omitted because no QEMU.

Live destination: manager.pre_live_migration9874+ updates attachment_id first,
refreshes CI, calls driver.pre_live_migration12337+ and saves driver-mutated CI
afterwards. Its current Migration destination is necessary potential-use evidence
even if earlier BDM CI is known non-NVMe. Destination connection may complete
before any local domain exists. Fresh readiness probes themselves grant no
lifetime fence. On success _post_live_migration10622+ performs source driver and
Cinder cleanup, destination publication, and only then marks Migration completed.
Exception/source uncertainty remains separate from this successful ordering;
post_live_migration_at_destination can assign host in finally, so host alone is
not proof of old-source absence. No peer-state classification has yet been frozen.

Guest source reminder: BlockDevice.is_job_complete816+ explicitly treats absent
job as complete without proving success. The selected finite swap must keep its
positive mirror/target/pivot proof and bounded observation, not inherit that
ordinary absent-job shortcut. No new native operation was performed for this map.

### Root libvirt10 swap source/type/auth qualification after1181

Primary pinned source: https://github.com/libvirt/libvirt/tree/v10.0.0 . Raw
files downloaded read-only to /tmp; no compilation, libvirt/QEMU execution or
claim that deployed libraries match this candidate. Context7 lookup failed with
fetch error; direct upstream source supplied the evidence. Line numbers below
are raw-file lines, not web-rendered lines.

`/tmp/lun-libvirt-10-qemu_driver.c`, SHA256
`b7698ae7880e9b9c68d5b155588b13dc73d00e74bd439df2b82b0259b5804780`:
14482–14555 parses destination as a storage source, not replacement frontend.
14079–14398 validates current disk, prepares the mirror chain, starts mirroring
and records the mirror. Full REUSE_EXT copy need not preserve old backing chain.
Failure can perform libvirt internal cleanup; outer lost result is not no-effect.
13692–13794 non-ASYNC pivot waits for job termination, reports pivot failure;
lost/timeout return still cannot be retried or inferred successful from no job.
Additional reached-source hazard6477–6612: undefine with MANAGED_SAVE deletes
an existing save file, and NVRAM deletes the local NVRAM path even while active.
KEEP_NVRAM prevents that deletion. Active VM keeps running but becomes transient;
configuration/autostart records are removed. XML equality cannot prove retained
firmware-file contents. New private swap needs non-destructive flag selection;
existing ordinary helper flags do not supply resource authority.

`/tmp/lun-libvirt-10-qemu_blockjob.c`, SHA256
`6725ecd64f344a363f75aadf400e8776a81e388f1f91a67d914c4fde1988b9f7`:
1215–1246 successful copy pivot replaces the whole disk storage-source pointer
with mirror, keeping the disk frontend object. 640–685 attempts persistent-source
rewrite only for matching original location;613–623 strips runtime fields,
including source id, from the persistent copy. Existing temporary undefine means
this helper does not replace Nova's explicit later definition. XML observed
after pivot must bind the new source, not merely absence of a block job.

`/tmp/lun-libvirt-10-domain_conf.c`, SHA256
`ef46263472e4e681425f3106ea6a54131e1dc8f64278eb97b5726ea8a3853765`:
7935–8015 source parsing accepts auth at disk or source level, rejects duplicate
locations;8130–8145 preserves diskElementAuth placement on the disk object.
14089–14120 also parses driver format/metadata-cache into source.22687–22788 emits
driver format and metadata-cache from source, other driver settings from disk.
22874–23004 derives disk type from source and places new source auth according
to retained diskElementAuth. Thus RBD→block drops old auth; block→RBD may emit
auth inside source although Nova generated it at disk level.22559–22560 emits
nonzero source index.22789–22849 mirror includes format and indexed source,
auth in source. BackingStore is storage-source data, not stable frontend.

`/tmp/lun-libvirt-10-storage_source_conf.c`, SHA256
`2fe99b0942de6f0bb0be086b16d5d3b55fc0bd9e60926df705d5a16d962cd0e1`:
997–1010 copies old shared/readonly to new source and optionally security labels.
Generated destination readonly/shareable cannot authorize changing the old disk's
mode; preserve that mode in the before/after comparison.

`/tmp/lun-libvirt-10-qemu_domain.c`, SHA256
`a0d5d1ec18c5ea6c8f8c0544dad5774296b32fdfd888cba1908f3839d90f6591`:
11167–11178 allocates source id before preparing the mirror.11107–11163 resolves
auth/encryption and other storage prerequisites;10961–10981 propagates original
disk cache/io/discard policy. A private source projection must handle validated
runtime indices separately and bind the observed mirror identity through pivot;
arbitrary new source/auth changes are not equivalent runtime noise.

`/tmp/lun-libvirt-10-libvirt-domain.c`, SHA256
`9ae8afbbfd53f70b6936329f2a276f72f1648766a59d0a16dedf833677f77783`:
11045–11128 documents source-only destination XML, explicit format, REUSE_EXT,
copy→ready→pivot and ready mirror semantics. Returning zero starts the job; it
does not prove copying completed. This source supports a private swap projection,
not weakening existing generic detach/replacement descriptors or old DTOs.

Local Nova source corroboration: LibvirtConfigGuestDisk.format_dom1299–1413
generates disk-level auth; LibvirtNetVolumeDriver._set_auth_config_rbd31–70 reads
exact CI auth with existing configured fallback, and _get_net_config78–87 binds
protocol/name/hosts/ports. That projection construction does not itself prove
secret/native readiness. Existing ordinary_xml.storage_indices provides bounded
nonzero uint32/unique-id validation, but its traversal does not include mirrors.

### Root SCSI crypto reuse boundary and incoming attach follow-up after1209

Local source only; no native call or test rerun. ordinary_storage.scsi_reference
510–521 invokes privsep ordinary_storage._inspect_scsi18–128 and validates with
ordinary_power_contract.scsi_evidence1284–1323. The observer twice compares a
bounded graph: SCSI WWID/target/LUN, partition bounds, DM table/slaves and exact
device numbers. Each leaf must match connection_mapping transport. This can
bind a selected FC/iSCSI realization, but is not itself a raw pathname/alias
observation or proof that a different existing mapper belongs to that volume.

The existing NVMe crypto helper cannot be reused by only changing the permit's
realization method: ordinary_nvme_header._ready29–48 rejects everything except
MD or an NVMe namespace. ordinary_nvme_crypto.open_mapping362–381 and
_link_context390–400 call that same private readiness function internally;
unlink/publish then require the exact os-brick encrypted-link relation and
original inode/device/target. Any finite SCSI extension must bind the selected
SCSI graph and path at all these rechecks. Do not replace the NVMe regex with
an arbitrary block-device allowance. Native-LUKS swap remains pre-connect
refusal, matching the original swap limitation. Plaintext FC/iSCSI integration
is separate work and does not establish encrypted-half support.

Incoming attach production call map: only virt/block_device.py633–817 calls
LibvirtDriver.attach_volume (other non-test attach_volume references are API,
manager/RPC or VMware). Driver attach2501–2583 currently finishes the local
Initialization/common-connect lifetime before choosing disk/controller XML,
Guest.attach_device and instance.device_metadata/save. Ordinary manager
attach8500+ holds the existing instance UUID lock; _attach_volume8520+ calls
DriverBDM.attach. Legacy BDM path saves CI before Cinder attach only after the
guest call; new API path saves CI then completes the attachment. The update_db
decorator also saves on normal return. Failures outside the fixed incomplete
exception can run detach, Cinder cleanup and BDM destruction.

Therefore publication-time current BDM presence alone does not close a later
API deletion or delayed RPC race. Compare a fixed private native-attach
lifetime through positive live+inactive Guest proof/metadata with a whole
manager parent including Cinder/BDM completion; if choosing the narrower form,
prove all later compensation/native writers and persisted-domain current-use
coverage. Manager lifetime has a direct precedent in SwapCall but needs attach
semantics, including existing initialization capability, volume AZ/multiattach,
device metadata and both Cinder APIs. No implementation choice is released by
this note; the incoming-use gap remains open before destructive MD detach.

### Root finite NFS source graph and full-copy destination boundary

Local compute.ordinary_nfs_graph.backing73+ constructs explicit backingStore
only from validated privsep.ordinary_nfs_graph.observe output: bounded Cinder
.info map, actual QCOW header edges, inode/mount identity, repeated observations.
LibvirtNFSVolumeDriver.get_config29+ itself emits only path and format, so that
generated object cannot substantiate an actual old backing graph by itself.
Current private Proof permits explicit chains but actual producer remains WIP.

Pinned libvirt10 qemu_driver.c14045–14070 validates mirror backing before copy:
without SHALLOW, an explicit nonempty destination backingStore is rejected.
Absent destination chain is terminated for deep copy;14176 calls this before
later mirror detection at14280. Thus full-copy source may have a chain, but
blindly copying a discovered destination chain into mirror XML does not work
with fixed flags6. Do not change to SHALLOW to silence this error or claim a
pure XML unit test proves actual NFS producer compatibility. Existing Cinder
prepared destination and actual metadata need source-qualified validation;
unsupported backed destination is distinct from ordinary old-source chain.
No QEMU/NFS runtime test was performed.

### Root initial-build observation is not an all-writer lifetime proof

Further local source read: LibvirtDriver.initial_volume_build5366–5379 keeps
Initialization active around spawn, but Initialization is a local provenance
object, not a host journal reservation. spawn5436+ obtains XML before
_create_guest_with_network. _get_guest_storage_config6693+ calls the common
_connect_volume, whose individual LegacyCall can confirm/release, then vol.save;
only later can the guest be created. Existing current BDM CI is useful ordinary
evidence, but cannot be treated as immutable until native launch.

Compute API _local_cleanup_bdm_volumes2650+ can destroy BDMs; _local_delete2687+
uses it and destroys Instance when the host is considered down. This path does
not acquire the source compute's native instance UUID lock. This is an actual
writer/source boundary, not a claim of a reproduced runtime race. Same-host
normal locked delete and unfenced deleted/moved source must be distinguished.
Typed last-user MD proof still needs a lifetime argument for initial build,
pre_live_migration and LXC as well as the already identified ordinary attach.
Fresh BDM/Instance/Migration reads do not fence an already-running source worker.
No additional implementation dispatch or destructive release follows this note;
the sole author remains on finite swap crypto first.

### Root SCSI encrypted-result decorator source after1226

Installed .venv os_brick/utils.py298–347 creates encoded custom link from
os.path.realpath(raw) with global priv_rootwrap.link_root(force=True), and on
Exception calls forced disconnect. privileged/rootwrap.py229+ removes an
existing link-name even when it is not a symlink before os.symlink. Exact
installed FC/iSCSI/base and Nova volume driver bodies have no other encrypted
field readers (root rg verified). The private SCSI seam released in ENDbrief
passes False only in the transport call copy, preserves original CI, then
owns graph-bound no-clobber link publication. This avoids global patching and
does not change ordinary shared adapter policy. Existing NVMe fixed decorator
handling is separate and is not silently changed by this SCSI refinement.

### Root LXC disposition is not implied by public LUN KVM scope

Further source-only check while author finishes SCSI: LibvirtDriver.__init__
installs ordinary_nvme_guard.Guard unconditionally (driver.py498).
Guard.require_driver verifies exact driver/Host ownership, not virt_type;
qualify checks serving cell/Service version, not KVM. Common _connect_volume
uses this guard on the LXC root-volume path as well. initial_volume_build is
explicitly KVM-only, so its local Initialization wrapper does not cover LXC.
_create_domain_setup_lxc8879+ connects then setup_container mounts the root;
_create_domain_lxc dispatches it when CONF.libvirt.virt_type == 'lxc'.

Typed ordinary detach routing is broader than public LUN: API._detach_volume
selects storage_mutation.detach whenever the typed transport exists; its
capture_unmanaged/_ordinary_root proof has UUID/devices checks but no KVM
restriction. Therefore public whole-LUN KVM-only policy alone cannot discharge
the ordinary LXC incoming-use row. This is not a claim that a destructive typed
MD detach already exists or that a runtime LXC race has been reproduced.
Before releasing that future leaf, either establish a narrower actual caller
exclusion or cover the LXC connect-to-mount/use lifetime in its source proof.
Do not disable ordinary LXC globally to close this checklist item. No new
implementation dispatch; current sole author remains on finite SCSI Plain.

### Root NFS next-half call map after1266

LibvirtMountedFileSystemVolumeDriver.connect_volume(fs.py107+) already accepts
mutation_scope and returns mount.mount's result, then publishes device_path.
disconnect_volume128+ passes CI when scope.nfs_mount exists. Ordinary wrappers
mount.mount1067+/umount1086+ acquire lun_startup.mount_gate before manager state
and refresh reservations only when no scope is supplied. Scoped callers are
explicitly required to own that gate already. Current SwapCall.__enter__ owns
secret gate then ordinary_md_runtime.gate, not mount_gate. Do not merely pass
an arbitrary private scope or nest the unscoped wrapper while holding its gate.
Any extension must preserve the established global gate/manager-use-count order.

Existing old NFS removal _umount_bdm_owned931+ expects nfs_mount/snapshot,
ordinary.nfs_removal validation, exact original BDM reference and mount identity,
then _release_owned; an old typed-detach intent cannot simply be claimed by swap.
Existing ordinary_storage.nfs_reference34+ supplies finite path/file/mount and
optional exact registry reference under manager locks. Actual old backing chain
still needs ordinary_nfs_graph's validated producer; get_config does not read it.
This is a source map for author's next finite proposal, not a new implementation
release or permission to use generic mount/unmount compensation under SwapCall.

## Post-swap original frontend serial and next consumers (root source read)

Current swap preserves the guest frontend serial while replacing the protected
BDM/connection volume ID. The optional NFS v2 reference already records that
original frontend serial separately. Source read at HEAD 93c65cea with current
uncommitted D2: ordinary_md.replica_source (lines 11-27) requires the selected
disk also be the unique disk whose serial equals binding.volume_id;
ordinary_nvme_crypto._extend_disk (157-172) first selects the current source path
then rejects a present serial differing from the replacement volume ID;
storage_contract.removed_metadata (331-340) removes tagged DiskMetadata using
binding.volume_id. These are concrete next-consumer compatibility questions
after a swap whose old frontend serial is present, not a claim that every
consumer is broken or that serial checks should be removed.

The already required actual swap-to-next-consumer matrix must cover a present
original serial, current authoritative receipt/BDM association, extension,
restoration/start, detach and tagged metadata. A source path alone or a stale
historical receipt cannot replace the missing identity correlation. Root sent
the finding to the sole author while 1312 failure diagnosis was in progress;
root did not change implementation/tests or repeat author tests.


### Root runtime source index also applies to file/block after1419

Re-read pinned libvirt10 domain_conf.c22559-22560,22935-22938 and
qemu_domain.c11167-11178,11193-11198. Source hashes still match earlier notes:
domain_conf ef46263472e4e681425f3106ea6a54131e1dc8f64278eb97b5726ea8a3853765;
qemu_domain a0d5d1ec18c5ea6c8f8c0544dad5774296b32fdfd888cba1908f3839d90f6591.
Top disk source formatter passes attrIndex=true for all source types. Blockdev
preparation assigns src->id before nodename preparation, loops all disk source
nodes. This is not an RBD-only representation. Current actual-chain fixture
emits runtime indices in RBD branches, but new NFS and FC/iSCSI source/mirror
branches are index-free. Their generic PVS capture still compares literal
source against current CI source without an index, so1419 cannot close this
normal source shape. Need source-realistic finite file/block indices controls,
then PVS-only current path/source corroboration allowing precisely qualified
index while preserving full actual target hash and global index uniqueness.
Generic attach/detach source normalization is not released. New scoped restored
NFS detach must likewise prove real indexed source; index-free fixture alone
is insufficient. No native execution or deployed-version claim.
