# Accepted Task5d source handoff

Full Task5d BASE686b8a4281557f9bbc688ac6223a2b4dcfa9f232 ->
HEAD1fe710bb5484e12afa41972f48d04e196bdafcef. Initial1c3cd50, I1fix4a84762,
I2/I3/M2fix2ba5d9b, I4fix1fe710b. Full initial review and each complete fix reviewed;
all Critical/Important closed, M2closed, M1 known warnings retained. Root accepts
this source unit only, not full feature/runtime. Detailed evidence in
 task-5d-report.md and task-5d-review.md / i1-review / i2-i3-review / i4-review.

## Current versions and existing adoption

Service74, computeRPC6.10, schedulerRPC4.6, unchanged conductor object-class calls
RPC3.0. InstanceDeviceMutation1.11/MIN1.11 hash
6a852ae2662f084915c1536be25e7662; InstanceLunTopology1.1/MIN1.1 hash
3e6ca6d9e7ed5ea63d137932cd3f47d7. Old peers reject; existing target routes use floor.
PVS public2.108 unchanged. Administrator preview/accept/status family and client
are implemented with exclusive readonly lun_adopt admission, exact snapshot/
digest/revision/key, atomic topology+terminal publication and owner disposal.
No physical/native/Cinder change during adoption; root detach remains forbidden.
Status currently resolves a live server; no new deleted-server scatter surface.
Task6 consumes internal adoption_dispose/claim/check/commit snapshot boundary.

## Saved schema and real consumers

Schema1 strict managed aliases/old semantics retained. Missing observed boot in
schema1 is not evidence of an observed empty BIOS configuration. Schema2 includes
managed/adopted identities, nullable realuseralias for adopteddevices, stable
frontend+controller PCI/SCSI tuples, full occupancy, and machine.boot version1.
Use final I1 and I2 report descriptor sections if changing this representation.

machine.boot={version,os,devices,bindings,origin}. os includes qualified actual
firmware/order/loader/fileNVRAM/bios/bootmenu/features/smbios, protected internal
paths only. devices stores stable frontend identity/order; OS order and per-device
order cannot coexist. Actual boot is independent of BDM.boot_index and desired
PVS policy. origin exact acceptedinstance/host/node (nullable node); not file
ownership/readability/relocation proof. Current mutable NVRAM bytes are not hashed.

Boot bindings: volume two-key {uuid,volume_id}, both UUID, actual source/destination
volume/volume. Qualified local four-key {uuid,volume_id:null,source_type,
destination_type}, only image/local or blank/local. Exact device-name association,
unique BDM, saved UUID/source/destination; no malformed volume-to-local fallback.
lun_boot.current_bindings reads full actual BDMs via OVO in authoritative context,
checks against saved associations, while volume-only connection lists stay intact.
Concrete builder/startup/sourcevalidation/receivingtarget consumers use it before
config/connection use. DB publication validates descriptor and source snapshot.
Normal DB detach release independently derives exact release from sealed before,
persists allowed machine boot removal atomically, preserves all other fields.

## Real conductor and serving cell

lun_target.canonical_proposal handles exact current-version Flavor/ImageMeta
object or primitive envelope, field/namespace/name/version checks and sorted
changes. DB target_request canonicalizes ingress/replay; source/TargetSession
canonicalize reconstructed nested objects. No general object/values bypass.

All DB target receipt methods share trusted serving-cell wrapper: actual selected
writer manager/engine + source record; authoritative Instance/Host/Cell mappings
outside held writer TX; exact current resolved mapping URL compared to actual
serving engine BEFORE UUID-cache reuse, and to expected cached engine too.
Original serving manager retained, active session.get_bind identity checked in
writer; no retargeting/caller cell marker/global cache or serialization changes.
NonSQLite exact SQLAlchemyURL equality (driver/credentials/host/database/query),
SQLite sameengine required even equalURLs. URIparse only, fixederrors/zero URL
outputs; no new table/platform. API DB availability and exact configured identity
are operational prerequisites; aliases/realbackend/routing still Task7 qualification.

## Mandatory actual producer obligations

5e1: explicit protected future PVS boot-policy transition/overlay bound to current
topology/descriptor, actual policy revision/receipt and exact device/BDM identities;
publish resulting accepted boot only under real lifecycle finish. Capturedcurrent
XML must not silently become futuredesiredpolicy. Preserve supported clear semantics.

5e/f/g/h: readonly target firmware compatibility precedes effectful preparation.
Actual foreign-origin loader/NVRAM use is currently held because destination
resource receipt does not exist. Add actual protected producer/consumer with
source descriptor hash/revision, source+destination instance/host/node, immutable
loader image identity/configuration, sourceNVRAM identity and selected destination
path/format/template, observed ownership/access/preparation result and winning
owner/generation/revision/phase. Source-path equality/bareboolean is not proof;
mutableNVRAM bytes remain mutable. SamehostUEFI restore positive remains.
Account boot resources in source cleanup/retention and final topology publication.

Consume accepted5b sourcecapture/originalresources and5c actual connector/
attachment/provenance/delegation contracts; PreparedVolumes is incomplete, not
ready migrationdata. Full actual5e/f/g/h bodies still mandatory. Task6 supplies
public authorized recovery/adoption-disposal consumer;5h existingMasakari→Ironic
and etcd coordination require generation-bound exclusion plus separate effect
settlement, no lease-only proof or newfencingplatform. No native/power actions
are authorized by this source handoff itself.

## Evidence boundaries

Latest I4focused3pass+target45pass/fullstylecompile2diff0; previous correction82pass,
268=266pass+2errors followed100coverpass; initial/I1 exact attempts retained in
report. Earlier rawconnector mappingnegative evidence withdrawn as nondiscriminating;
current validenvelopes+successfuldelegate baseline+sameUUIDmappingchange claim
refusal preservefullreceipt/revision. Real serializer/DB with fake transport/native
peers; no broker/SAN/guest/backend qualification. Four backend isolation cases,
Galera routing/failover, nestedFC liveness, PVS principal/NFS/CephX/LUNextension
limits remain recorded. Defaultflags false; no deployment/push/merge.
