# Libvirt10 encrypted NFS backing source answer after342

Root read author's complete concrete proposal after341 in work.md. All sources
below are read-only libvirt v10.0.0 or the supplied Cinder ZIP. No libvirt/QEMU,
mount, storage or secret operation was executed.

## Secret inheritance is not provided by the qualified blockdev path

1. src/storage_file/storage_source.c:470-540 builds a detected backing child and
   calls virStorageSourceInitChainElement. src/conf/storage_source_conf.c:997-1009
   copies labels/shared/readonly only, not encryption secrets.
2. src/storage_file/storage_file_probe.c:908-925 detects encryption format and
   payload offset; a newly allocated encryption record has no secret lookup.
3. src/qemu/qemu_domain.c:1411-1439 prepares secrets only from that source's
   own encryption.nsecrets. 11105-11150 prepares a blockdev source and
   11194-11197 iterates each backing node independently.
4. src/qemu/qemu_block.c:1207-1265 emits encrypt.format/key-secret from that
   node's private encinfo. Top-disk secret is not copied to discovered children.

Explicit per-node source encryption IS supported. domain_conf.c:7536-7537
parses encryption inside source; virDomainDiskBackingStoreParse7570-7623 parses
format/source recursively, marking backing sources readonly. Required form:

```xml
<backingStore type='file'>
  <format type='qcow2'/>
  <source file='/qualified/mount/exact-backing-name'>
    <encryption format='luks' engine='qemu'>
      <secret type='passphrase' uuid='EXISTING-SEALED-VOLUME-SECRET-UUID'/>
    </encryption>
  </source>
  <backingStore/>
</backingStore>
```

The last empty backingStore terminates discovery: qemu_domain.c:7833-7839.
This is a schematic identifier, never a new UUID or secret value. Each encrypted
same-volume layer references the already qualified volume secret; no arbitrary
new key authority, no per-file secret provisioning or key data in the plan.
Exact finite XML must be included in the immutable guest template/result
grammar; it cannot be added through a second generic guest reassembly.

Detected backing nodes are omitted from inactive XML by
domain_conf.c:22587-22589. Missing inactive backingStore therefore is not proof
that there is no chain. Present live/inactive explicit nodes must corroborate
the sealed chain; unknown contradictory nodes cannot be silently dropped.
qemu_domain.c:7674/7707 allows200 layers, so the proposed arbitrary64 limit is
not baseline-equivalent. Use a bounded chain within the qualified200-layer
limit, with cycles/duplicate identities rejected and bounded overall evidence.

Primary URLs (local exact copies /tmp/lun-libvirt-10-<basename>):
- https://github.com/libvirt/libvirt/blob/v10.0.0/src/conf/domain_conf.c
- https://github.com/libvirt/libvirt/blob/v10.0.0/src/conf/storage_source_conf.c
- https://github.com/libvirt/libvirt/blob/v10.0.0/src/storage_file/storage_source.c
- https://github.com/libvirt/libvirt/blob/v10.0.0/src/storage_file/storage_file_probe.c
- https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_domain.c
- https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_block.c

## Forward binding disposition and remaining exact schema detail

The proposed bounded forward-sealed same-export file graph and explicit per-node
XML route are approved in principle. This does not assert historical identity,
key correctness, or exclusion of arbitrary Cinder/admin writers. Exact public
edges and file identities must be fresh before the admitted effect boundaries;
unavailable member is not permission to repair or provision a replacement.

Do not assume base filename is `volume-<public volume UUID>`:
supplied cinder/objects/volume.py158-183 uses volume_name_template % name_id;
name_id can differ from public id after migration. Nova's current cinder.py
translation has no name_id field. Supplied remotefs.py815-821 names a snapshot
as <actual-base>.<snapshot.id> and the control file as <actual-base>.info.
1118-1130 selects active from that control file. 1712-1745 reads the old active,
sets the new active and snapshot map, and updates the attachment's active name
and format for an attached volume. The source uses same volume key for both
new and backing layer at1481-1574. Native command/password success is untested.

For the actual supplied snapshot branch, base-family selection should come from
the protected Cinder active basename and matching bounded backend control
metadata, not a filename prefix guessed from public volume UUID. A canonical
snapshot suffix can be separated from the actual base without imposing the
default naming template. Read-only .info can corroborate the currently active
name and allowed same-family member names; it is not a database ownership lock
or historical attestation. Snapshot deletion can remap snapshot IDs to surviving
filenames, so a filename UUID is not automatically a currently live Snapshot API
object. Do not require an invented snapshot lookup identity for every suffix.

Author should record the exact base derivation/.info or existing-source witness
schema before implementing that part. Existing proposed dirfd/O_NOFOLLOW,
regular inode/mount binding, no protocol/JSON/path traversal, same-volume key,
stable semantic-vs-mutable observations and full boundary revalidation remain.
The backend .info writer832-845 truncates and writes JSON, not atomic rename:
bounded duplicate-key parsing/re-read must treat incomplete/drifting metadata
as conflict, never empty/no-chain or permission to skip a member. No generic
qemu-img chain probing or Cinder-side temporary key-file producer is authorized.

## Root release of exact witness proposal after356

Root FULL read the author's Exact NFS backing base/control witness proposal
after356 in work.md. RELEASED: at most two deterministic candidate bases from
protected active CI (itself and one canonical final snapshot UUID suffix
removed); exact bounded .info active/map corroboration, no default template or
publicUUID-name assumption; same-mount dirfd/O_NOFOLLOW regular inode graph,
semantic edges and individual public crypto evidence; at most200 layers,
separate mutable observations; explicit per-node encrypted source XML with
the same already-bound secret UUID and exact empty terminator. The proposed
4MiB/65536 control-map caps, duplicate-key rejection, canonical map comparison,
snapshot-map value aliases and all boundary revalidation are included.

Do not silently discard a present malformed candidate and select another:
present unsafe/malformed control file or multiple candidate witnesses is a
conflict. Missing info is acceptable for an actually standalone no-chain image;
a nonempty chain requires the exact current witness. A missing canonical base
file alone is not corruption if it is not in the reached chain: supplied
remotefs.py1829-1848 can remove the old base while the surviving active filename
and remapped .info remain. Only actual reached members must exist.

This is an NFS resource binding, not merely a native_new secret test. Existing
initialized-secret precedence stays, but native_retained must not bypass chain
identity/explicit per-node XML. No extra secret creation when the qualified
existing secret suffices. The already-required unencrypted NFS backing row
remains separate until its actual format/resource path is covered; do not infer
it from encrypted fixtures. Shared RPC/plan changes belong to the same atomic
unreleased bundle; exact old sealed shapes remain immutable.

Use concrete actual API/conductor/FD/template controls for ordinary supplied
snapshot chain, existing secret and newly initialized secret, missing/drifting
member/witness before HARD or next effect, same-family/foreign/cycle ambiguity,
deferred mount and explicit termination/secret references. Retain source/runtime
limits: no historical authenticity, password, Cinder/Nova cross-service lock,
native libvirt/QEMU backing-I/O or arbitrary external-data qualification claim.

## Root regular-file and mount-ID disposition after372

Root read the current graph producer and found two concrete gaps: O_RDONLY
before type check can block on a FIFO or open a special device, and independent
directory/member/control st_dev values do not prove membership in one mount.
Author confirmed current read_mount only exposes mountpoint/fstype/export.
Same-device bind mounts also need explicit current mount association.

Approved author refinement: pin each sibling with O_PATH|O_NOFOLLOW|O_CLOEXEC,
require regular type and exact directory dev/mnt_id BEFORE any data-open, then
read-open only its held /proc/self/fd link and verify readable descriptor
dev/ino/mode/mnt_id. Keep the pinned descriptor alive through reading/rechecks.
No following the original mutable pathname to reopen. Parent/current mountinfo
must corroborate the exact protected NFS export and mountpoint; seal directory,
control and member mount IDs and enforce their equality in the transport
validator. Check current pathname still identifies the pinned object and mount
at the admitted boundaries. No historical identity or arbitrary admin-writer
exclusion follows from this forward capture.

Existing accepted mechanics: nova/virt/libvirt/firmware_runtime.py _magic43-57
has the Linux x86_64 fstatfs ABI; _raw60-68 verifies procfs magic0x9fa0 before
bounded kernel-text reads; _object_path71-79 checks the held proc-FD link;
_metadata92-109 reads fdinfo mnt_id; file_snapshot115-158 uses O_PATH and opens
only a proven regular held inode for reading. Reuse _magic and optionally
_object_path, preserving accepted c3 helpers and adding their code dependency
to final qualification. Do not duplicate the ABI or call full _metadata/
file_snapshot: graph observation needs neither ACL/caps nor whole-volume
digests/private header reads. A graph-local bounded proc reader/parser and
regular-descriptor context manager can specialize the necessary observations.
Map fixed helper refusal to the public graph error; no native/raw leakage.

Primary Linux5.14 documentation consulted:
https://www.kernel.org/doc/html/v5.14/filesystems/proc.html
Sections3.5 and3.8 identify mountinfo mount ID/device/root/mountpoint and the
fdinfo mount ID of the opened file. IDs may be reused after unmount: a bare ID
is not durable lifetime proof; retain directory/inode/current-record binding.
O_PATH avoids a data-open of a special file, not all potentially blocking NFS
lookup or read latency, and cannot settle a prior uncertain native effect.

Cover fake ABI/proc leaves with actual surrounding descriptor/validation flow:
nonregular refusal before data-open, changed proc link or readable identity,
foreign dev, same-dev/different-mount, mismatched mount/export, fdinfo/mountinfo
ambiguity, lost result and retained/new/plain graph controls. No actual FIFO
IPC, device, mount, child process or Linux runtime test is authorized here.
Old persisted shapes remain immutable in the same atomic unreleased bundle.
No further root design decision blocks these corrections.

## Libvirt10 backing index formatter/producer answer after381

Root read the exact v10.0.0 source copies in the source manifest, plus
qemu_driver.c5713-5744 (domainGetXMLDesc delegates to qemuDomainFormatXML).
Primary additional URL:
https://github.com/libvirt/libvirt/blob/v10.0.0/src/qemu/qemu_driver.c

- domain_conf.c7570-7623 backing parser reads index ONLY when parsing a live
  definition (not VIR_DOMAIN_DEF_PARSE_INACTIVE). The top disk source parser
  has the same inactive exclusion at7964-7974. Parsed values are unsigned int.
- qemu_domain.c674-696 generates ++priv->nodenameindex, unique across storage
  objects of the domain; shutdown resets the generator. It is not chain depth,
  not per-disk numbering and not a durable resource ID.
- qemu_domain.c11167-11197 assigns each blockdev source a fresh ID, including
  each nonterminal backing source, and derives libvirt-<id> native node names.
- domain_conf.c22572-22631 emits backingStore index when that node's id!=0.
  It does not itself strip all indexes on INACTIVE formatting. It separately
  omits detected backing nodes for inactive XML and emits a type-NONE terminator
  as exactly backingStore without attributes.
- The backing node's inner source is formatted with attrIndex=false at22624;
  its ID belongs to backingStore@index, not source@index. Top disk source uses
  attrIndex=true at22932 and emits its nonzero source@index via22559-22560.
- qemu_domain.c6868-6883 selects vm->newDef for INACTIVE when present, otherwise
  vm->def. Thus a persistent definition parsed INACTIVE normally has zero IDs
  and omits them; do not infer universal omission solely from the formatter
  flag. qemuDomainSaveConfig6380+ selects newDef for an active persistent guest.

Finite normalization disposition: treat only qualified direct disk/source@index
and real nested backingStore@index as runtime allocation metadata, validated
as positive unsigned32 values when emitted, associated with the exact already
qualified source/format/crypto/ordered graph. Do not require 1..N or equality
across a newly created QEMU lifetime. Do not strip index attributes globally or
normalize unrelated device/address/controller indices. Preserve and correlate
same-run IDs where comparison is asserting the same live allocation; duplicate
conflicting runtime IDs cannot establish distinct resource identities. An empty
terminator has no index. Generated metadata never substitutes for resource
inode/mount/edge/secret proof or permits unknown XML children/attributes.

Detected-source omission in old inactive XML remains the earlier source rule.
The newly supplied explicit backing graph is not detected, so that omission
rule is not a blanket waiver for loss of explicit nodes in the new output.
Include source-grounded live/persistent generated-ID and malformed/conflicting
ID controls in the still-required full XML grammar row. Native canonicalization
has NOT been executed; no further root source question blocks that row.

## Root mounted-swap peer inventory boundary after1297

Author's old-NFS shared-retained branch must distinguish another current mount
user from continued use of the exact old top/backing file before Cinder terminal.
Re-read pinned domain_conf22572–22631: detected nodes are omitted only for
INACTIVE formatting, explicit type-NONE emits the terminal. qemu_domain7758+
even allocates a detected terminal for local formats with no backing support;
7833+ skips metadata discovery only at a known terminal. Complete live chain
can corroborate an omitted inactive suffix, but omission alone is not absence.

No arbitrary host-wide file crawler is requested. One concrete ordinary peer
case outside the export nevertheless remains: stopped Nova Qcow2 local overlay
with omitted inactive backing. Current Image.cache derives the base from
CONF.instances_path + CONF.image_cache.subdirectory_name; Qcow2.create_image
uses backing_file=base and supports a legacy size-suffixed base. Do not declare
such a disk unrelated merely by its top dirname. Reuse already-qualified local
file/cache graph evidence if available; otherwise retain this exact ambiguity
as the existing compiled local/cache inventory row and no successful Cinder
terminal for that case. Complete peer chains can exercise the finite current
positive branch now.

Current ordinary_power.project_disk reads qemu_img_info and projects optional
repair/legacy-base intent. That method alone is not complete current peer graph
proof or permission to run a generic arbitrary-path probe. lifecycle_cache is
the cache-mode/I/O probe subsystem, not such a backing ownership proof. Root
has not asserted that a complete reusable peer observer already exists. The
eventual required normal stopped-peer case must be completed explicitly, not
hidden behind the temporary ambiguous refusal or mislabeled runtime readiness.
