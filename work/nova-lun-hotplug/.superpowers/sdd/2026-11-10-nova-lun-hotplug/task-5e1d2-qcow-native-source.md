# Reached encrypted NFS QCOW2 source gap — root after305

This is a correction to the in-progress native_new file branch, not a new
backend request. Existing256/257 raw-file tests do not cover this producer.
Root applied systematic-debugging, traced the supplied producer and actual
candidate consumer; author must reproduce with a focused RED before fixing.

## Supplied source chain

Read-only /Users/dmitry/Desktop/cinder/cinder-pvs.zip:
- cinder/volume/drivers/nfs.py129 enables encryption;151-173 returns the actual
  image format as connection_info.data.format (raw or qcow2).
- cinder/volume/drivers/remotefs.py309-319 calls check_encryption_provider then
  _create_encrypted_volume_file440-479, which creates QCOW2 with encrypt.format=luks.
- cinder/volume/volume_utils.py1251-1279 normalizes legacy provider names and
  accepts only luks in this creation path, not plain/luks2.

Nova volume/nfs.py get_config preserves data.format. Current ordinary_storage
prepare_crypto instead maps all NFS native_new to file_luks1; ordinary_luks
_opened/public_header assumes LUKS magic at file offset0. Actual QCOW2 starts
QFI\xfb. The consumer therefore rejects the normal supplied encrypted NFS
producer when the libvirt secret needs initialization. Existing initialized
native-secret precedence is a separate unchanged path.

## QEMU8.2.0 primary sources

[QCOW2 format](https://github.com/qemu/qemu/blob/v8.2.0/docs/interop/qcow2.txt):
big-endian; versions2/3; cluster_bits9..21 under QEMU limit; virtual size at24,
crypt_method at32 (LUKS=2). Header length72 forv2; v3 length at100, minimum104,
8-byte aligned. Extension records have8-byte prefix and padded8-byte payload;
type0 ends the list, unique0x0537be77 has16-byte payload: crypto offset/length.
Crypto offset is cluster-aligned. Physical file size is not virtual size.

[block/qcow2.c](https://github.com/qemu/qemu/blob/v8.2.0/block/qcow2.c):
qcow2_crypto_hdr_read_func89+ bounds every relative read against crypto length,
then adds crypto offset. qcow2_read_extensions263+ requires crypt_methodLUKS,
exact extension size and aligned offset, then opens crypto with this callback.
qcow2_crypto_hdr_init_func112+ stores requested headerlen, allocates clusters
and records their offset. A normal close/inactivate can change dirty metadata;
dirty bit is not immutable crypto identity. Corrupt bit prevents writable open.

[crypto/block-luks.c](https://github.com/qemu/qemu/blob/v8.2.0/crypto/block-luks.c):
check_header428+ retains payload>=8 and slot bounds. create1421-1432 calls init
with payload_offset_sector*512 as headerlen. For a QEMU-created QCOW2 crypto
extent, payload offset therefore equals extent length, with encrypted guest
data elsewhere in the container. Raw payload<device-capacity cannot be applied
unchanged to this metadata extent. No native QEMU/image/device was run.

## Released correction boundary

Use a distinct protected format-selected file_qcow2_luks1 variant, not a
file-offset guess or a relaxation of block_luks1/file_luks1. Read only bounded
QCOW2 structural fields/extension prefixes and required crypto pointer, then
the existing selective public LUKS ranges rebased within that extent. Do not
read/hash/serialize salts, key material, whole crypto header or guest payload.
Validate integer bounds, file extent, alignment, duplicate/missing/malformed
crypto extension and provider/format agreement before secret effects/HARD stop
when available. Revalidate after a genuinely deferred mount. Observer itself
never invokes repair, format, conversion, loop setup or qemu writable open.

Keep physical size, virtual size and crypto extent length distinct. Reuse LUKS
policy/slot checks with an explicit extent mode allowing payload<=extent length;
all reads/slot ranges remain within that extent. No synthetic extra data byte,
fake capacity or weakened raw/block test. Bind FD/path/inode and typed container
layout plus public crypto fields to the protected NFS resource. QCOW2 file
growth/dirty-bit changes during an already running VM's I/O must not be confused
with crypto replacement: compare the explicit stable crypto/layout projection,
check extent containment against fresh physical size each time, and retain
known mutable observations separately if recorded. Do not equate physical and
virtual sizes or freeze all allocation metadata as crypto identity.

This is structural crypto evidence, not a full QCOW2 allocation/backing-chain
validator or password proof. Do not follow arbitrary backing/external paths in
this reader. Actual reached NFS snapshot/backing resources retain their separate
ordinary ownership requirements; do not declare them supported from top-header
inspection alone or introduce a blanket no-backing rule as completion.

Cover actual format=qcow2 API/conductor/FD path and pre-HARD available failure;
deferred mount; header extent equal to payload size; bad pointer/length/duplicate,
cross-boundary reads, substituted format/resource/policy and stable public
projection across normal file growth. Canary read tracing must show skipped
LUKS private fields. Existing raw/block/file positives remain controls. Record
native QEMU/QCOW2 password and runtime I/O qualification as UNRUN.

## Root exact grammar answer after334

Fresh read-only QEMU v8.2.0 source copies are available at
`/tmp/lun-qemu-8.2-qcow2.c`, `/tmp/lun-qemu-8.2-qcow2.h`, and
`/tmp/lun-qemu-8.2-qcow2-format.txt`. These are source only; no QEMU was run.

`qcow2.c:1417-1427`: reject backing_file_offset above cluster_size; extension
end is the nonzero backing_file_offset, otherwise cluster_size. Start is
header_length. `qcow2_read_extensions:205-248,459` reads an eight-byte prefix,
checks prefix and payload against end, then advances by padded payload length.
Our bounded observer must check BEFORE reading and must not read padding or
unknown payloads. The type-zero marker ends the list. The spec says types are
unique unless otherwise specified, unknown extension types can be ignored,
and header_length is eight-byte aligned; no blanket unknown-extension refusal.
`qcow2.c:1719-1738`: nonzero backing offset permits a name length at most
min(1023, cluster_size-offset); the observer can validate these public bounds
without opening the backing path. Offset zero means size is undefined: do not
invent a requirement that the unused size be zero. Backing offset/name bounds
belong to the stable layout projection. This crypto observer is not proof of
the backing resource or backing-name contents; existing typed backing ownership
requirements remain separate. Do not add a blanket no-backing completion rule.

`qcow2.h:252-269` defines known incompatible bits 0..4 (mask 0x1f): dirty,
corrupt, external data, compression type, extended L2. `qcow2.c:1451-1484`
rejects unknown bits and corrupt images for ordinary writable open. Extended
L2 itself is a known layout: require cluster_bits>=14 (32 subclusters each at
least512). It does not change where the crypto extension is read. Dirty is
mutable and excluded from crypto/layout equality; observer does not repair it.

`qcow2.c:1281-1316,1440-1448`: absent compression_type (header_length<=104)
means0/zlib; if present, read the single public byte at104. Type0 requires the
compression feature clear. Type1/zstd requires that bit set AND CONFIG_ZSTD in
the actual QEMU build; any other type is unknown in this qualified version.
Thus the structural reader can distinguish0/1 with exact bit/field agreement,
but accepting1 is not a runtime capability proof. Keep the actual-build
qualification requirement explicit; do not silently assume CONFIG_ZSTD or call
native QEMU here. Known extended-L2/nondefault compression are not an excuse to
refuse every nonzero feature mask. Refcount_order public range is0..6 (v2=4),
from `qcow2.c:1486-1495`; this is not validation of the reference-count tables.

External data is also a known bit, not an unknown-bit error. `qcow2.c:1640-1693`
requires a separate child resource (provided through options or the DATA_FILE
extension); absence of an extension does not prove absence of that resource.
Do not follow its filename in the crypto reader or declare whole-resource
support solely from this top header. Any reached external-data execution needs
its separate typed resource/ownership support. Raw-external autoclear bit1
requires incompatible external-data bit2 and conflicts with backing. Beware
the prose spec's mistaken reference to incompatible bit1; source uses bit2.
Compatible bits are safely ignorable; unknown autoclear bits are not a reason
for a read-only observer to write/clear them. These observations do not qualify
QEMU's bitmap/header cleanup effects or allocation/backing graph as covered.

The proposed stable-vs-mutable proof shape is approved: explicit QCOW variant,
resource identity and public crypto/layout fields, separately observed physical
size/dirty status, fresh extent containment each time. Preserve raw/block exact
rules. Normal supplied NFS default-feature/no-backing RED may be fixed first,
but interim unsupported grammar is not the completed d2 compatibility result.

### Supplied NFS backing producer, checked after334

Supplied ZIP `nfs.py:83` inherits RemoteFSSnapDriverDistributed. Its
initialize_connection140-172 returns the active image name, verifies raw/qcow2
and virtual size, then sets data.format. `remotefs.py:1481-1574` explicitly
creates encrypted QCOW2 snapshots with encrypt.format=luks and a backing image,
then rebases the recorded backing to a relative filename. The inspection helper
847-905 allows QCOW2 backing files and validates the backing-name pattern.
Therefore backing is an actual normal source branch, not just hypothetical
imported data; top-header support must not call this out of scope because the
first fixture has no backing. This evidence does not replace typed backing
resource/secret ownership proof and does not authorize executing Cinder's
temporary-key-file producer in Nova. No Cinder or QEMU operation was executed.

### Correction to stable projection after335: header rewrites

This supersedes the earlier suggestion to keep every header position/autoclear
field in immutable crypto equality. Root followed actual QEMU header writes:
`qcow2.c:2905-2960` qcow2_update_header sets v3 header_length to
sizeof(QCowHeader)+unknown_header_fields_size (112+extras), so a valid old104-byte
v3 header can become112 during a normal header update. It serializes extensions
anew and `3131-3148` places the unchanged backing name after them. Thus
header_length and backing-name offset are current bounds/observations, not
durable crypto/resource identity; compare semantic layout and the independently
protected backing resource, not incidental location of its name in cluster0.

Also `block/qcow2-bitmap.c:836-878` clears/re-sets autoclear bit0 around in-place
bitmap directory updates, while `qcow2.c:1765-1769` clears unknown autoclear bits
on writable open. Full autoclear mask equality is not immutable crypto evidence.
Raw-external bit1 DOES select a resource/data interpretation and remains stable
for that qualified typed resource. Read-only observer never makes any of these
writes. Primary additional source: https://github.com/qemu/qemu/blob/v8.2.0/block/qcow2-bitmap.c
and local source `/tmp/lun-qemu-8.2-qcow2-bitmap.c`.

Keep bounded current header/extension/backing validation on every observation;
stable projection includes resource identity, format/version/cluster/virtual
size, crypto offset/length, applicable semantic flags/compression, public LUKS
policy, and separate typed backing/data resource binding. Exclude physical-size,
dirty, current header_length/name-offset, bitmap-consistency and ignored
autoclear observations. Do not solve this by discarding backing identity: name
position is not its identity, and this reader alone still does not validate the
chain. Source-derived ordinary104-to112 rewrite/bitmap-toggle controls are
appropriate; no native QEMU or allocation/backing proof is implied.
## Supplied Cinder export boundary checked after365

Root read the supplied cinder-pvs.zip, without executing its image tools.
The current NFS producer already refuses external-data QCOW2 before returning
connection_info: nfs.py135-172 initialize_connection calls _qemu_img_info;
remotefs.py847-872 delegates to image_utils.qemu_img_info with only backing-file
permission; image_utils.py168-177 invokes the format inspector first and raises
Invalid if it returns no safe format. privsep/format_inspector.py30-38 permits
the QCOW backing exception only via safety_check_allow_backing_file.
image/format_inspector.py347-371 still rejects the external-data feature in
BOTH safety variants. image_utils.py745-771 separately rejects data-file on
its image-check path. manage-existing uses the same _qemu_img_info at
remotefs.py2217-2222, so it does not provide a current supported import bypass.

Therefore do not invent external-data resources to remove that ordinary NFS
hold: refusal is consistent with this supplied current producer. Preserve the
bounded parser's early structural validation and fail before following a data
pointer. Record the exact baseline exclusion, rather than promising future
external-data support as required for the supplied NFS path. This is not proof
about arbitrary older imports, external modifications or another backend.

The same bundled inspector uses I_FEATURES_MAX_BIT=4 and allow_mask=0xf
(format_inspector.py266-267,310-344), excluding extended-L2 bit4 as unknown.
Its data-file test excludes bit2. It allows compression bit3 structurally:
this does NOT qualify a QEMU build with CONFIG_ZSTD. QEMU8.2 qcow2.c1281-1311
and3664-3686 condition zstd on that build macro. Keep zstd build qualification
separate; no current process/binary/runtime evidence was obtained here.

This is a source reachability clarification for the existing resource matrix,
not a new runtime qualification or permission to widen accepted old shapes.

## Narrow possible zstd build witness found after383

Additional primary source investigation, no producer implementation/release:
QEMU8.2 qapi/block-core.json4861-4872 declares Qcow2CompressionType with zstd
conditional on CONFIG_ZSTD. scripts/qapi/introspect.py103-117 emits C build
conditionals,257-264 and287-297 retain each enum member's condition in both
members and values. A fresh query-qmp-schema from the exact qualified QEMU
binary can therefore carry a build-sensitive enum witness. Merely reading the
source schema, seeing a version string, or finding a zstd string is insufficient.

https://github.com/qemu/qemu/blob/v8.2.0/qapi/block-core.json
https://github.com/qemu/qemu/blob/v8.2.0/scripts/qapi/introspect.py

Important parser detail: introspect.py201-226 masks nonbuiltin type names as
opaque numeric names. Follow typed references from an identified relevant
command and its qcow2 compression member; do not assume the returned type name
is literally Qcow2CompressionType or hardcode a generated numeric identifier.
Still bind the evidence to exact target executable/modules/profile and the
admitted lifecycle; a schema from another running guest/binary is not sufficient
for a stopped target. This note authorizes no native QMP call, socket or child
process and does not remove the current zstd execution hold. A concrete finite
producer may use this source evidence when that existing matrix row is reached.

