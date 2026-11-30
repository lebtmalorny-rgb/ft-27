# Reached built-in external encryption branches

Root read cached os-brick6.11.1 encryptors/__init__.py, luks.py and cryptsetup.py
as text. No cryptsetup/key-manager/device operation was executed. This narrows
the already-required ordinary-crypto matrix, not a new third-party provider API.

The built-in FORMAT_TO_FRONTEND_ENCRYPTOR_MAP still contains `luks`, `luks2`
and `plain`; legacy class-name aliases map to those forms. The plain encryptor
is deprecated in a log message but remains executable. `get_volume_encryptor`
starts with NoOpEncryptor and selects a real frontend only when a nonempty
control_location.lower() equals `front-end`; explicit known NoOp aliases also
remain. Do not conclude all non-LUKS metadata is unsupported merely from the
interim ordinary contract's two-provider guard. Exact actual reached support
and protected metadata still govern; no new arbitrary out-of-tree qualification.

LuksEncryptor's constructor derives `crypt-<basename>` and may choose old names
after broad `cryptsetup status`/exists checks; those checks are not ownership
proof. It resolves the passed symlink as the raw source. `_open_volume` invokes
one `cryptsetup luksOpen --key-file=- <raw> <name>` with passphrase on stdin.
`attach_volume` combines that open, exit1+isLuks failure -> format -> another
open, then `ln --symbolic --force`; it cannot be an opaque owned restore helper.
Luks2Encryptor inherits this and only changes the formatter's version.

CryptsetupEncryptor similarly derives/reuses mapper names. Its `_open_volume`
uses `cryptsetup create --key-file=- [--cipher C] [--key-size K] <name> <raw>`.
It has no LUKS header by design; header-required proofs for LUKS must not silently
be used as a generic plain-device check. It publishes the forced symlink in a
separate command in legacy attach. Unspecified cipher/key-size values rely on
the installed native defaults, which need concrete qualification before a new
bounded producer can claim an exact resulting mapping. Existing observed DM
retention and absent-map creation are distinct cases.

Continue native_new LUKS work first. In the next matrix refresh distinguish
native LUKS, external LUKS2, plain and built-in no-op semantics. If their required
finite representation is not already covered, present the concrete source seam
for disposition; do not hide a required supported branch behind a blanket hold
or invent header/format/key authority. The original no-retry/UNKNOWN/secret
confinement and exact owned symlink rules remain unchanged.

## Root primary-source follow-up: plain native defaults

Cryptsetup v2.7.0 `src/cryptsetup.c` help callback prints the compiled plain
cipher, key bit count and password hash, then exits before action dispatch.
`action_open_plain` takes those defaults when their options are absent.
`src/utils_tools.c:tools_is_stdin` returns true for NULL **and `-`**.
Consequently the installed os-brick `--key-file=-` path still uses the compiled
plain password hash: changing to a named key file or silently setting hash=none
would change the recovered data. `utils_password.c:tools_get_key` reads this
stdin as binary without EOL truncation; preserve existing hex passphrase bytes.

RELEASED producer: qualified absolute cryptsetup binary, C locale, `--help`,
bounded output, exactly one strict plain-default line; extract only typed
cipher/key_bits/hash. Bind native profile/binary identity and revalidate before
open. Explicit metadata overrides cipher/key_bits only when non-null; hash still
needs the actual compiled default even with explicit cipher/key bits. Preserve
the discovered hash by an explicit qualified open option; never invent one.
Missing/duplicate/malformed/unqualified defaults refuse before HARD stop when
available. This release is for the readonly default producer and semantics;
needed-open/publication remains pending the next-consumer trace.

Primary sources (read only; no native cryptsetup execution):
- https://raw.githubusercontent.com/mbroz/cryptsetup/v2.7.0/src/cryptsetup.c
- https://raw.githubusercontent.com/mbroz/cryptsetup/v2.7.0/src/utils_tools.c
- https://raw.githubusercontent.com/mbroz/cryptsetup/v2.7.0/src/utils_password.c

LUKS2 audit in progress: crypt_load -> _crypt_load_luks2 -> LUKS2_hdr_read
passes do_recovery=1 even with repair=false. Ordinary isLuks/luksDump/luksUUID
can therefore repair a redundant metadata header. In this version disabling
metadata locking causes LUKS2_disk_hdr_read to clear do_recovery for the normal
blkprobe read path; source qualification must also cover file/loop behavior,
JSON output confinement, activation tokens/reencryption and exact flags. Do not
treat a read-looking CLI command or --readonly alone as a released observer.

## Root readonly LUKS2 and needed-open disposition

Source audit completed for the **cryptsetup 2.7.0 profile**. This is not a claim
about an installed host version or runtime qualification. `hdr_read_disk` uses
O_RDONLY, checks binary framing and metadata checksum, then JSON validation;
`device_check_size(..., 0)` does not allocate space. `device_alloc` defers loop
setup for files; the metadata-read path reads the file itself. Disabled metadata
locking makes device lock/unlock wrappers no-ops and suppresses normal header
auto-recovery. `crypt_dump_json` only serializes the loaded metadata. The output
contains salts/digests/token content and must stay confined to the local helper.

RELEASED readonly producer: qualified absolute binary/profile, fixed C locale,
`--disable-locks --type luks2 luksDump --dump-json-metadata <raw>` and, when UUID
is required, the same profile's `--disable-locks --type luks2 luksUUID <raw>`
without any UUID-setting argument. No debug/dump-volume-key/unbound/repair flags.
Bound output/time, exit=0 only, no catch-all 'not LUKS', no output in process
logs/exceptions or privsep/RPC. Parse locally with duplicate-key rejection and
return only a finite typed public projection. Neither plain nor LUKS1 routes
through this observer. Exact resource identity/capacity and typed projection
must be stable across observations, and fresh at the owned open boundary.
Available headers are checked before HARD stop; unavailable connected resources
remain deferred under the previously approved header_before rule.

The needed-open LUKS2 profile is a software dm-crypt data segment with no token,
reencryption/backup segment, integrity/OPAL or persistent activation requirement.
Require one unambiguous crypt segment; explicitly validate offset/size/sector/
IV/cipher against resource capacity and the existing DM grammar. Validate usable
LUKS2 keyslot-to-digest-to-segment relationships and consistent volume-key size;
compare non-null Cinder cipher/key_size. Empty/unknown or unsupported structures
refuse; do not erase unknown requirements or treat them as defaults. Return only
public typed values and relationships, never salt/digest/KDF secret fields or a
hash of the raw header. cryptsetup remains the native metadata validator; this
is a restriction of supported activation shapes, not a replacement LUKS parser.
Structural validity does not establish that the supplied key will unlock it.

RELEASED owned LUKS2 open for the already qualified block resource: one fixed
`open` command with `--type luks2 --key-file=- --tries 1 --batch-mode
--disable-locks --disable-external-tokens --disable-keyring`, exact raw/name and
no refresh/persistent/format/header/keyring-link options. The disabled-locks flag
also suppresses the open-time normal metadata recovery. Empty tokens plus the
external-token disable flag prevent plugin/token activation; the qualified
header shape excludes reencryption and extra integrity/OPAL effects. Disabling
volume-key keyring use avoids introducing a separate kernel keyring publication.
Use existing owner, volume gate and immutable intent, one dispatch, safe fixed
exceptions, stdin-only existing hex passphrase, returned key-ID validation,
attempt-local value lifetime and UNKNOWN rules. Confirm exact resulting keyless
DM graph before the separately owned custom-link and CI publication.

Plain open is likewise RELEASED with the qualified discovered defaults (including
hash) and explicit final cipher/key-size/hash options, existing `create` argument
order/name/raw, binary stdin and batch mode. The library's `_crypt_format_plain`
only initializes an in-memory context; it does not format a header or write data.
Do not add a LUKS-format fallback. Validate zero default skip/offset, sector512
and resulting actual mapping against the qualified plain profile. Unsupported
compiled defaults remain a prerequisite refusal, never guessed compatibility.

These are block-resource open releases. If an actually reached external file
branch needs loop setup, represent that resource as a separate owned phase;
do not hide loop creation inside this open or declare that matrix row complete.
Likewise disabling locks does not exclude an unrelated administrator changing
metadata; all-writer/host-profile qualification is still a deployment gate.
No new native command/device/secret/store execution is authorized by this note.

Primary source details:
- lib/luks2/luks2_disk_metadata.c: hdr_read_disk, LUKS2_disk_hdr_read.
- lib/luks2/luks2_json_metadata.c: LUKS2_hdr_read, LUKS2_hdr_dump_json,
  LUKS2_reencrypt_status.
- lib/utils_device.c: device_alloc, device_open_internal, device_size,
  device_check_size, device_read_lock/device_write_lock.
- lib/setup.c: _crypt_load_luks2, _crypt_format_plain,
  _open_and_activate_luks2, crypt_dump_json.
- src/cryptsetup.c: action_luksDump/action_luksUUID/action_open_luks,
  _try_token_unlock, main; src/cryptsetup_arg_list.h: global disable flags.
All paths above are under https://github.com/mbroz/cryptsetup/tree/v2.7.0/ .
Root inspected primary raw source via web and bounded formatted extraction;
no extracted text was used as executable/byte-exact C and no native run occurred.

Mapping identity refinement: v2.7.0 lib/libdevmapper.c:dm_prepare_uuid constructs
CRYPT-<type>-[<header UUID without hyphens>-]<exact name>. Thus fresh LUKS2
confirmation needs the public header UUID (use the qualified UUID getter), not
just a generic CRYPT-LUKS2 prefix. Plain expects CRYPT-PLAIN-<exact name>.
Reject names whose full DM UUID would truncate; native code logs truncation but
does not itself make it a hard failure. Bind full UUID/name/raw/table/capacity.
Source: https://raw.githubusercontent.com/mbroz/cryptsetup/v2.7.0/lib/libdevmapper.c

The source also shows native create's intrinsic udev handling and a removal
branch after an internal info-query failure. The receipt governs this one
qualified invocation; it is not a syscall-by-syscall receipt or a proof that a
nonzero exit performed no effect. Any unsettled invocation remains UNKNOWN;
Nova must not retry, close, relink or infer absence from its exit. Runtime
qualification must cover the actual cryptsetup/libdevmapper/udev stack.

Supplied Cinder source shape rechecked after272: archive
cinder-pvs.zip/cinder-pvs/cinder/api/contrib/volume_encryption_metadata.py:index
returns db.volume_encryption_metadata_get directly. The DB function in
cinder/db/sqlalchemy/api.py6078-6095 returns encryption_key_id and, when the
type encryption record exists, control_location/cipher/key_size/provider only.
Nova's volume API and installed os-brick forward this metadata. The finite
five-field boundary therefore matches this supplied API; volume_type_id and
arbitrary ORM timestamp fields are not part of that returned metadata.
## Local privileged key transport clarification

Root inspected the installed oslo_privsep request, serialization, timeout and
daemon logging paths. Existing os-brick privileged execute already uses this
local IPC. The source design's no-secret RPC boundary is Nova control-plane
RPC/OVO/journal, not the narrowly scoped local privileged open input. Released
fixed privsep open entrypoint may receive the ephemeral key once, then use the
bounded subprocess runner and stdin. Public-only replies/fixed exceptions are
mandatory because daemon reply/error logging is reached. No generic execute,
new rootwrap filter, remote key transport or raw output return is authorized.
Exact audit and fake-channel canary requirements are in the corresponding brief
appendix; runtime socket/capability/transport qualification remains UNRUN.
Inspected installed versions: oslo.privsep3.6.0, os-brick6.11.1 (metadata lookup,
no helper startup). The secret-bearing local entrypoint is an explicit exception
to prior overly broad root shorthand, not permission for network/broker RPC.

## Root source resolution after292: large sectors and native DM UUID bounds

Retrieved the upstream v2.7.0 source archive read-only from
https://codeload.github.com/mbroz/cryptsetup/tar.gz/refs/tags/v2.7.0 .
SHA256: 3f97673f34bb421ee5a63eeb91a9f5288c1943f1b9eb2ad53acd28ccdb6692b7.
Only lib/src C and header files extracted, no build/install/native execution.
Local source: /var/folders/42/58j27lc523g1bm85nfycfc480000gn/T/lun-cryptsetup-source-ifwnvnew.

Normal restricted LUKS2 open does NOT add iv_large_sectors for sector_size4096.
The full extracted lib/src search found the flag setter only in CLI plain and
BITLK paths (plus table parse/format). src/cryptsetup.c action_open_luks1850+
starts activate_flags=0 and calls set_activation_flags at1898. src/utils_luks.c
75-112 sets IV_LARGE_SECTORS only for the explicit CLI option; the argument
validator src/cryptsetup.c3465-3467 rejects that option outside plain. The fixed
open argv does not request it. lib/luks2/luks2_json_metadata.c2640+
LUKS2_activate initializes dmd, passes crypt_get_sector_size into
dm_crypt_target_set at2722+, loads allowed persistent flags at2742 and ORs input
flags at2744. The persistent_flags array1562-1570 has no IV_LARGE_SECTORS;
our restricted profile requires no persistent flags anyway. lib/libdevmapper.c
572-588 emits iv_large_sectors only when the flag is set, independently from
sector_size:N. Thus512 expects no sector option;1024/2048/4096 expect only the
matching sector_size:N within this restricted software-crypt profile. Do not
scale the header iv_tweak or add the flag based merely on large sectors.
Primary links:
- https://github.com/mbroz/cryptsetup/blob/v2.7.0/src/utils_luks.c#L75-L112
- https://github.com/mbroz/cryptsetup/blob/v2.7.0/src/cryptsetup.c#L1850-L1898
- https://github.com/mbroz/cryptsetup/blob/v2.7.0/src/cryptsetup.c#L3465-L3467
- https://github.com/mbroz/cryptsetup/blob/v2.7.0/lib/luks2/luks2_json_metadata.c#L2640-L2744
- https://github.com/mbroz/cryptsetup/blob/v2.7.0/lib/libdevmapper.c#L572-L588

Correction to root's earlier no-truncation requirement: cryptsetup2.7.0
lib/libcryptsetup_macros.h64 defines DM_UUID_LEN129. lib/libdevmapper.c1142-1174
dm_prepare_uuid uses snprintf, logs truncation but returns success. Its caller
_dm_create_device1284+ uses char dev_uuid[DM_UUID_LEN] and separately sets the
complete name and bounded UUID with dm_task_set_name/dm_task_set_uuid. Therefore
the expected kernel UUID is the first128 ASCII bytes of the normal constructed
CRYPT-PLAIN-name or CRYPT-LUKS2-headeruuid-name. Full legal mapper name remains
independent and MUST NOT be shortened, hashed or silently changed. Rejecting
all such UUIDs incorrectly excludes some valid long FC by-path names.
Primary links:
- https://github.com/mbroz/cryptsetup/blob/v2.7.0/lib/libcryptsetup_macros.h#L64
- https://github.com/mbroz/cryptsetup/blob/v2.7.0/lib/libdevmapper.c#L1142-L1174
- https://github.com/mbroz/cryptsetup/blob/v2.7.0/lib/libdevmapper.c#L1284-L1311

Released compatibility uses the exact native prefix128, NOT UUID-prefix identity
matching. Fresh bounded stable inventory must prove BOTH complete name AND
expected bounded UUID absent before open. Another name sharing that UUID is a
collision and refuses before open (and before HARD stop when raw/header already
available). After open require exactly one full-name/UUID match, selected dev_t,
raw graph/header/table and custom link evidence. Full name/raw/table remain
mandatory even when UUID is truncated. Inventory I/O/change/duplicates cannot
be interpreted as absence. Preflight plus reread does not exclude arbitrary
concurrent host administration. Kernel/native failure remains UNKNOWN, with no
retry, alias adoption or cleanup. Managed whole-LUN NAA grammar stays unchanged.
Cover boundary lengths, distinct full names with equal bounded UUID, full-name
mismatch, actual long-FC path positive and1024/2048/4096 option semantics.

### Exact lazy file-loop source pointers for the later reached file branch

Same extracted v2.7.0 source: lib/utils_device.c830-874
device_internal_prepare calls crypt_loop_attach with offset0/autoclear1 and
retains loop_fd; device_block_adjust876+ invokes it before size/readonly checks.
lib/utils_loop.c118-239 crypt_loop_attach opens the backing file (may downgrade
O_RDWR to O_RDONLY on EROFS/EACCES), obtains a free loop, issues LOOP_CONFIGURE,
and on EINVAL/ENOTTY has a multi-step LOOP_SET_FD/BLOCK_SIZE/STATUS64 fallback.
It retries EBUSY selection and can call LOOP_CLR_FD on later verification error.
Thus an ordinary file path passed to cryptsetup open is not a block-only open;
it introduces loop allocation/retention/error cleanup implicitly. This confirms
the already-required separate owned resource treatment when that actual file
branch is reached. It is a source navigation note, not approval to copy the
retry/cleanup body or a new loop implementation decision. No file-loop runtime
or ioctl was executed. Source link:
https://github.com/mbroz/cryptsetup/blob/v2.7.0/lib/utils_loop.c#L118-L239

### Legacy plain next-consumer trace, while new-link detach is in progress

Root reread installed os-brick6.11.1 encryptors/cryptsetup.py constructor:
default crypt-basename, then old bare basename if a crypt mapping exists, then
multipath_id fallback if distinct. Legacy status/path-exists heuristics are not
the new typed identity producer; the selected current dev_t/full graph must
establish the exact name. attach_volume force-replaces symlink_path with mapper.

Installed utils._device_path_from_symlink only decodes CUSTOM_LINK_PREFIX;
connect_volume_undo_prepare_result leaves old noncustom links unchanged. The
current owned _Disconnect._disconnect_owned similarly changes path only for an
encoded custom link. After close, an old overwritten udev/by-path symlink can
therefore be dangling even though its raw slave remains. A legacy-name proposal
must trace the raw-disconnect consumer as well as mapping lookup. Do not assume
name selection alone repairs that next consumer, guess a historical raw path,
rewrite/restore an unowned udev link or adopt a same-prefix UUID. Any necessary
private connector path realization needs exact sealed source/raw identity and
fresh validation; public BDM/CI remains the original protected input until its
normal admitted detach completion. This note is a source finding for the
author's concrete proposal, not a released generic raw-path override.

### Legacy safe exit-status source after832 reconnect

Root reread the already extracted cryptsetup2.7.0 source at the local path above;
no process/device/privsep call. src/utils_tools.c231–247 translate_errno maps
EINVAL/ENOENT/ENOSYS/default to1, EPERM to2, ENOMEM to3, ENOTBLK/ENODEV to4,
EEXIST/EBUSY to5. src/cryptsetup.c3713–3728 run_action applies this mapping after
handler/check_signal. Thus a finite settled exit code is not an errno identity,
absence proof, or proof that no effect happened.

action_status936+ maps CRYPT_INACTIVE to ENODEV (exit4), CRYPT_INVALID to EINVAL
(exit1). action_isLuks2591+ invokes crypt_load, consistent with the earlier
repair-capable metadata-load warning; a safe transport does not make that probe
readonly. Preserve qualified identity-bound raw evidence and explicit legacy
initialization provenance before any format fallback; no restore-time grant.

### Legacy upper close target-kind source finding after877

Root read current new _selection/paths/detach and pinned cryptsetup2.7.0 local
source. lib/libdevmapper.c1760–1836 dm_status_dmi permits crypt, verity, integrity,
linear, zero and error targets; crypt_status setup.c6288 wraps this generic
status. action_status src/cryptsetup.c936+ may initialize/display a non-crypt
type, and setup.c1586–1683 accepts DM_LINEAR and anonymous UUIDs. action_close839
reaches crypt_deactivate_by_name5923, whose non-LUKS2/non-TCRYPT branch calls
generic dm_remove_device. Therefore settled status0 and matching source/candidate
dev_t do not prove a crypt mapping. Current default-name selection does not
status-check that candidate at all. Missing mapper device node is also not a
proof that the kernel DM name is absent.

Author notified: before close, bind actual selected crypt kind/full identity
and the raw relation needed by this finite legacy boundary, using existing
keyless observation/graph machinery where possible. Do not remove a foreign
linear/unknown default-name mapping merely because the CI path names it.
Never return/log raw key-bearing DM tables; preserve existing ABI/canary rules.
This is source evidence and a before-activation finding, not native testing.
Primary sources: https://github.com/mbroz/cryptsetup/blob/v2.7.0/lib/libdevmapper.c
and https://github.com/mbroz/cryptsetup/blob/v2.7.0/lib/setup.c .

### Supplied encrypted-marker producer and explicit caller trace after897

Root read directly from /Users/dmitry/Desktop/cinder/cinder-pvs.zip, no extraction
or execution. cinder-pvs/cinder/volume/manager.py _parse_connection_options
1866–1936 sets data.encrypted to bool(volume.encryption_key_id) at1911–1914 only
when the returned driver value is None. Driver False is preserved: this is not
proof Cinder universally returns True. initialize_connection2027 and
_connection_create4919 both call that parser; attachment_update4972 calls the
latter. These facts apply to the supplied archive, not arbitrary deployed drivers.

Nova DriverVolumeBlockDevice _legacy_volume_attach632–646 and _volume_attach
737–752 both obtain the explicitly passed encryption via installed os-brick
get_encryption_metadata112–139. That getter returns{} unless CI data.encrypted
is truthy. Generic spawn/swap/pre-live _connect_volume calls default encryption
None and use the same getter. The examined normal chain therefore does not
produce encrypted absent/False plus nonempty explicit frontend metadata.

Installed undo_prepare_result395+ and current private _remove_or_extend both
decode the custom link only when encrypted is true. A device_path-only link
extension while retaining False would lose later getter/decoder semantics.
Author is tracing any actual contradictory caller before proposing an extension.
Root recommends source-bound inconsistent-input refusal for that unsupported
pair unless a real supplied caller is found; no new public marker is justified
merely by synthetic contradictory input. Preserve retained-secret precedence,
ordinary unencrypted/NoOp behavior, and never reproduce raw-block ln --force.
Normal encrypted=True publication work proceeds independently.

Actual custom-link grammar after901: installed os_brick/utils.py36 sets
CUSTOM_LINK_PREFIX=/dev/disk/by-id/os-brick; _symlink_name_from_device_path262–282
concatenates it with path.replace('/', '+'). The docstring's os-brick- wording
is inconsistent with execution. Read the function/roundtrip, not the prose,
for exact namespace.899 failed a legitimate link because the first private
crypto path grammar followed that wrong hyphen;901 fixes the actual +dev+
grammar. No public raw-path matcher/decoder meaning was widened.


### Root disposition after968: complete legacy NVMe extend lifetime

END-work after953 upper-extend proposal released with these refinements. Same
fixed legacy_nvme_extend invocation/phase/request keeps exclusion until lower
selected adapter, exact current guest/disk selection, owner metadata, typed upper
crypto/header and one QEMU resize settle, followed by owner confirmation/ack.
Private lower successful result binds scope/CI/raw path/actual size; never expose
it as journal/OVO capability or accept arbitrary driver callback. Stopped guest
skips upper effects as before. Plain/NoOp retain actual existing unsupported or
failure behavior; no generic NVMe addition to PVS volume_extended PROTOCOLS.

The former extend-no-secret assumption is superseded for this full upper path.
Extend must carry conservative known-volume or nullable hostwide potential-secret
exclusion in publication, readers, both publication orders and local secret-before-
MD gate before metadata/key. Existing pending fixed extend requests are interpreted
conservatively as well; no fake UUID/global mutex or late secret exclusion. All
reached producer/reader compatibility changes belong to the atomic bundle.

Native LUKS1 uses owned selected-ready full public header and capacity/payload
offset bound to actual returned lower size; no broad qemu-img process. External
LUKS1/2 requires exact full UUID/name/dev_t/single crypt/raw graph and explicit
nonshrinking sector target bounded by lower actual size. After resize, identity,
raw graph, cipher, key size, options, IV/payload offsets and readonly state remain
stable; only justified size/segment length/event changes are allowed. Fresh
binding before one tracked QEMU resize; UNKNOWN/nonzero/lost/late response stops
all subsequent effects. No format/open/relink/cleanup/retry on resize failure.

For LUKS2 reuse existing finite _public_luks2 no-token projection and fixed
--disable-locks luksDump JSON/luksUUID producer, wrapped in NEW owned selected
readiness/private lineage. Do not reuse older unchecked _resource opener.
Require dynamic one-crypt segment, empty tokens, no persistent requirements,
reencryption, OPAL, backup or integrity. JSON and key descriptions remain confined
to helper; no raw output or hashes in proof/logs/RPC. Native validator remains
authoritative for full metadata validity. LUKS1 uses full existing public parser.

Root inspected primary cryptsetup2.7.0 src/cryptsetup.c action_resize866–934 and
_try_token_unlock100–170, lib/setup.c crypt_resize3550–3732 and
_open_and_activate4910–4990 in existing readonly extracted source. With empty
tokens and --disable-external-tokens, existing keyring-backed mapping may use
original stdin passphrase followed by intrinsic thread-keyring volume-key load
and native dm reload. This required legacy branch is allowed inside ONE owned
fixed invocation under the shared secret exclusion. Do not add --disable-keyring
(which refuses active keyring mapping), custom keyring-link, token or plugin
options. Fixed resize uses --disable-locks --disable-external-tokens --batch-mode
--key-file=- and explicit --size sector target. Internal native keyring/reload/
udev/error cleanup effects are not individually receipted or claimed absent.
No process/syscall/device ran for source qualification; all-writer/compiled/native
keyring/kernel/helper/guest/SAN qualification remains UNRUN.

Require exact argv/key-confinement, token/profile/refusal, inline and keyring
needed branch, drift/lost result, actual upper lifetime/QEMU ordering and ordinary
behavior controls. This is not common activation, D2 completion or deployment.


### Root disposition after981: selected LUKS1 UUID for resize

New resize observation may read only the public UUID field,40 bytes at offset168,
on the SAME owned selected FD as its full public LUKS1 proof. Primary cryptsetup
2.7.0 lib/luks1/luks.h73–100 defines fixed layout/UUID_STRING_L40 (37 needed);
keymanage.c762 zero-initializes generated header, read at558 forces final NUL.
Require canonical UUID with NUL under supported grammar, repeated full public
header+UUID equality, and exact existing CRYPT-LUKS1 UUID/name/raw binding. Do not
copy digest/salt ranges, hash raw header, invoke another CLI, or rewrite old
persisted public_header DTO. All selected-ready/FD/capacity/post-close/UNKNOWN
checks remain. Strict observation is not proof arbitrary legacy bytes were valid.
