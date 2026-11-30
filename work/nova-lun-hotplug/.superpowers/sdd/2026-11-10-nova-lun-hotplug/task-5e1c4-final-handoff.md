# Accepted Task5e1c4 source handoff

ACCEPTED bounded source unit ORIGINAL178546211a6fac24e4c4fbe8e27b17b3c8c06c50
to dd627dafe4ce5a95b1f0db7a2f5c56847021f6b8: source2d4f8ee and packagingdd627da.
Root read COMPLETE implementation report, exact frozen selection/raw key checks,
packaging appendix and independent task-5e1c4-review.md. Spec and Quality Approved;
no Critical/Important. M1 inherited warnings retained. Full original2commit
364513byte review package supplied; no HEAD~1 truncation. No native acceptance.

## Current interfaces

- VolumeHotplugOperation VERSION/MIN1.2, fingerprint
  1ad3e7f40a66178f9a31d386eae67ab2.
- InstanceDeviceMutation VERSION/MIN1.18, fingerprint
  c98b4056c07c0e10606a54be452c5385.
- Service80; all existing guestplan/target/offloaded/localpower floors80.
- New attach actual readiness requires exact integer initial_source_version1
  before admission. Direct executor/adoption refuse old service79.
- STOP_READINESS_VERSION2 is independent of operation/snapshot versions;
  actual require_local_stop reply2 required before admission/action, reply1
  refuses even with Service80. No new power semantics from this correction.
- Topology1.4, guestplan2, computeRPC6.12, scheduler4.6, PVSAPI2.108 unchanged.
  No schema migration. Historical versions in older handoffs are superseded.

Actual _Execution.attach -> VolumeHotplugOperation.initial_source_inputs ->
NativeAdapter.initial_source -> lun_initial_source.capture uses protected complete
inputs and separate live/config observations plus actual compute local roots/pool.
Finite db.main.lun_initial_source seals full inputs, topology, candidate/digest,
both source hashes and actual cell. Raw XML is not persisted. Ordinary volume/
CDROM serial association stays strict; managed LUN uses real allocation/BDM+WWID.

Only admission creates original-empty marker; tenant request/hash unchanged.
Generic maps cannot mint/replace/remove reserved marker/candidate/cursor. Internal
cursor accounts exact own +1 barrier, external drift refuses; failed writer rolls
back both. Receipt is observation authority, not native completion.
Known readonly topology/controller-slot/layout/backing/firmware readiness precedes
initial schema2 publication and all controller/storage/BDM attachment effects.
Initial anchor remains NULL; pending desired policy is never consumed. Existing
schema2 boot/origin/anchor remains exact; established schema1 refuses absent real
lifecycle promotion. Generic writer cannot initialize/change schema/boot/anchor.

Prepublication failure retires only original still-empty marker-bound schema1
without native intent/phase/BDM/attachment/machine/controller/allocation/preserved/
anchor evidence. History/replay remain. Published or uncertain topology never
retires as an empty placeholder. Actual ordinary startup after refusal is tested.

NEW initial acceptance and adoption require fresh authoritative Instance/Host/
Cell mappings and actual serving manager/engine for BIOS too, non-null candidate
cell. Reuse firmware.serving outside writer; exact basis/engine bind inside.
Existing c3 BIOS startup remains no-file/no-observer, unchanged.

Finite initial_lun_attach and lun_adoption firmware purposes use their own actual
protected OVO lookup and source candidate. Provider requires active persistent
RUNNING and separate source hashes plus exact machine/boot/profile. Fresh nonce,
incarnation, purpose/owner/revision/host/node/cell/source/topology bindings; actual
c3 runtime/helper/protocol consumers, external peers faked. same_host_reuse remains
missing/inactive startup only. Publication freshly rereads source and revalidates.
Adoption_prepare seals candidate separately from public preview digest; final
adoption_commit checks current source/capability/inventory/WWID/attachment. Existing
unknown BIOS origin/anchor is preserved. Public status keeps private data hidden.

## Evidence and limitations

FIRST recorded RED2: successful initial attach retained schema1; failed attach
left placeholder blocking ordinary startup. Actual API2.108 -> serialized SQL-
disabled conductor/OVO/DB -> firstattach -> schema2 -> c2 missing-domain resume
passes BIOS and stateful UEFI without topology/boot SQL seed. Actual multiple-
ephemeral chain preserves observed slots despite reversed startup BDM order.
Ordinary disk/CDROM, pending policy, no-slot/provider/permission refusal, UEFI
adoption->normaldetach flagoff, cell/owner/cursor/anchor/oldpeer/status covered.

Final FROZEN277/277,53.841s; no source edits during run. All21 prior failed cases
included. Intermediate683=3fail+18errors AND concurrent formatting/helper edits;
never claim final/frozen683 or a combined unique total. Root read complete error/
correction chronology, exact277 selectors and raw final/static outputs.
EFW41paths(39Nova+2scripts), compile/frozenSHA39; originalrange diff and tree clean.
69raw logs retained locally ignored; tracked recorder/commands/results/selectors/
hash manifests. Packaging untracked logs without physical edits/deletion, no Nova
source/test/script changes or suite rerun. Source hashes/compile unchanged.
macOS Linux-capability/VSBD import shims, synchronous tpool, inherited SQLAlchemy/
Eventlet/oslo/policy warnings remain. No installed launcher/helper/socket/broker/
native/Linux/SAN/guest/HA or production backend scheduling proof.

## Root disposition of every review qualification

1. Native helper/syscalls/installed launcher/dependencies/libvirt/QEMU/SAN/guest/
   filesystem/NSS/LSM/DAC/broker/socket credentials remain task7 UNRUN. Existing
   task-7-firmware-qualification.md records the exact gate; no mock substitution.
2. MariaDB/Galera/HA/all-writer/old-queue exclusion and asynchronous scheduling
   remain task7 and actual5h/6 qualification. Source guard/SQLite/sync-tpool or
   etcd expiry never prove fencing or remote effect settlement.
3. Same-cell lifecycle/target/migrations/recovery and terminal boot publication
   remain mandatory d/e,5e2–4,5f/g/h,6. Service80 floors close compatibility only.
4. Established-schema1 promotion remains c1 consumer/real d/e terminal writer:
   distinct qualified post-native observations and atomic boot/schema/anchor
   publication. c4 refusal is not a fabricated promotion success.
5. Evidence is final277 and supplied39/41 static checks, not whole683 rerun.
   Root inspected full reports/raw exact evidence and clean Git state; reviewer
   deliberately did not duplicate tests/hash commands. Preserve prior failures.
M1 warning debt retained for final whole-branch review; no blanket suppression.

## Whole-c bounded closure and next owner

c1 boot snapshot/pure transition, c2 actual PreparedGuest restoration, c3 actual
finite firmware provider and c4 initial-source integration are now source-accepted.
This closes the decomposed c source unit, not start/reboot, whole feature or
runtime qualification. d next supplies actual stopped start/explicit HARD and
c1 terminal publisher; e supplies actual SOFT and genuine no-send fallback.
Prepared5e2/3/4,5f/g/h,6 and7 remain required, including original delete regressions.
Flags stay false. No cloud/SAN/host/power/security mutation, push/merge/deployment.
