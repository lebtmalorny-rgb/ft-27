# Task5e1d1 accepted source handoff — 2026-11-16

Bounded managed start/HARD source scope ACCEPTED at
`93c65ceaac3219aeb50f73fcd85bb6bff8150045`, original d/d1 BASE
`dd627dafe4ce5a95b1f0db7a2f5c56847021f6b8`. Three commits: source4584bd6,
packaging1d3955f, README clarification93c65ce. Whole d is NOT closed: required
d2 ordinary feature-ON implementation follows, then full ORIGINAL parent range
review. No feature enablement or native/runtime acceptance.

## Acceptance evidence

Root read the complete task-5e1d-report.md including packaging/provenance,
all87 exact frozen selectors, FIRST RED002/013, final071 raw result and warnings,
all76 recorded attempt outcomes, exact final argv/env and static output. Final
frozen selection87/87 in57.190s, no skips. 38Python paths=36Nova source/test files
plus2validation scripts. Formatting067 preceded freeze;072hash/compile and073EFW
ran while071 was running;076hash/compile followed071. No Python changes during
or after frozen cover. Retained failures/fixtures are not erased or summed into
a unique-test total. Sourcehash/compile/EFW/original diff checks passed as recorded.

Root read COMPLETE task-5e1d1-review.md (62lines, bounded reread recovered all
previously truncated material). Independent Spec and Quality Approved, no
Critical/Important findings, two Minor findings. Full original3commit package
review-dd627da..93c65ce.diff, not HEAD~1. Clean tracked tree rechecked before
acceptance. No supplied suite repeated by root or reviewer.

## Delivered interfaces

- Actual API.start/_hard_reboot -> readiness -> atomic local-power admission ->
  handoff -> start/reboot RPC -> locked receiver claim -> LocalPowerSession ->
  driver preparation/finite phases -> actual fixed terminal publisher.
- Complete prepared managed source/guest before destructive effects; original
  Guest/connection/run continuity; private schema1 view, qualified absent schema2;
  original/off/confirmed-defined firmware views derived from protected history.
- Persisted ordered stop/save/serial/CPU/VIF/share/materialize/connect/define/
  launch/observe effects; no repeated DISPATCHED/UNKNOWN, no broad cleanup on error.
  Explicit HARD suspended removes original managed-save without resetting NVRAM.
- Real c1 publication atomically writes validated schema2/boot/revision/anchor,
  finite defaults/vcpu/machine/share outputs and ACTIVE/RUNNING/task clear/success.
  NULL/no-policy, historical consumed and fresh clear/replacement remain distinct.
- Ordinary siblings CDROM/disk/nativeLUKS1/externalLUKS2/serial/shares/CPU/NIC remain
  covered on managed guests. Feature-OFF ordinary driver delegation retained.
  FEATURE-ON topologyNone deliberately holds before effects under the admitted
  owner; this is NOT successful ordinary operation and remains mandatory d2.
- Current InstanceDeviceMutation VERSION/MIN1.19, hash
  b992f5ea0da11cf664a55678f68dd8a4; Service/shared floors81; ComputeRPC6.13;
  exact integer start readiness1. Stop readiness2/RPC6.12 unchanged. Snapshot2,
  boot inputs1, guest plan2, topology1.4, Hotplug1.2, scheduler4.6, PVSAPI2.108.
  Firmware wire1 with finite local_power purpose. No new schema migration.
- Read-only os-vif empty regex normalization toNone retains nonempty rejection.
  Installed source/default/consumer evidence is in the report; no package edits.

## Every review qualification disposition

1. Native qualification: assigned task7/task-7-firmware-qualification.md, UNRUN.
   Real libvirt/QEMU/OVMF/NVRAM, FC/iSCSI/os-brick/crypto, sockets/mounts/CPU/VIF/
   OVS/netlink/iptables and installed firmware/credential/LSM behavior are not
   inferred from macOS shims or sync-tpool fakes. Keep capability default false.
2. Production atomicity/scheduling/HA: assigned5h/6/7, UNRUN. SQLite/real conductor
   source checks do not prove MariaDB/Galera locks, asynchronous effects, every
   competing writer, old queue/process exclusion or fencing. etcd lease is never
   settlement. Existing named backend gates remain required.
3. Whole-d ordinary compatibility: real gap owned by SOURCE-RELEASED d2, not waived.
   Feature-OFF driver delegation fixture is not an ordinary full-chain proof.
   D2 owns actual feature-ON/OFF paths, legacy resources/repair/metadata, atomic
   first-LUN both-order races and uncertain-effect retention. Whole-d acceptance
   waits actual implementation and original dd627da..finald2 review.
4. Remaining lifecycle/recovery: e owns actual SOFT/no-send fallback;5e2 rebuild/
   rescue;5e3 shelve/offload/unshelve/source transfer;5e4 delete/restore/reclaim and
   original cleanup regressions;5f/g migrations;5h HA;6admin recovery;7qualification.
   None is claimed complete by d1. Existing prepared briefs remain authoritative.
5. Unchanged global API/config constraints: inherited accepted c1/c4 contracts
   retained for final whole-branch review. Root current narrow check confirms
   device_mutation_enabled=false, enable_lun_hotplug=false, observer=false and
   local maximum PVS2.108. Whole-device restrictions/historical reference retention
   remain exact global requirements. No vanilla Epoxy support claim.

## Minor findings retained for final branch review

M1: inherited pbr/distutils, SQLAlchemy Inspector, Eventlet and policy warning
debt. Owner final task7 review/dependency scope. Keep warnings recorded, do not
blanket-suppress or call output pristine. Not a d1 correctness blocker.

M2: test_lun_local_start roughly680-line integration helper is too coupled.
Owner final task7 test-maintainability triage; extract named resource/action/
outcome helpers if required without losing selectors or real API/DB/conductor.
D2 should use focused named fixtures for its new ordinary scenarios rather than
expanding that switch-heavy helper indiscriminately. No test-only broad rewrite
is included in this accepted frozen source. Both Minors must reach final reviewer.

## Next source release

Task5e1d2 from exact accepted93c65ce, fresh sole author; first write concrete
ordinary helper/metadata/effect sequence to task-5e1d2-work.md for root resolution.
No whole opaque legacy body grant, generic Instance.save allowance, fake topology,
or managed constraints imposed on ordinary guests. Parent ORIGINALBASEdd627da
must be used for final d review. Do not release e before whole-d closure.

## Subsequent parent-d integration finding — 2026-11-16

During d2 ordinary NFS integration, root and sole d2 author independently found
db/main/startup.mount_references queried startup KINDS plus lifecycle_stop but
omitted lifecycle_start/reboot_hard. D1 managed share mount children therefore
need the actual restart reference producer corrected. This concrete source gap
is assigned mandatory d2 correction/tests and full original-parent review;
it is not excused by native UNRUN or the earlier review. D1's bounded review
history remains recorded, but whole-d completion requires closing this finding.

Post-acceptance shared cache-source finding (16Nov2026): root read lun_guest._configuration53/constructor215/revalidation377,398 and add_disk229/materialize429. They call lazy driver.disk_cachemode, whose cold path creates/writes/unlinks supports_direct_io probe. Ordinary063 exposed this same property. Managed protected topology _shape does not record disk driver/cache, so a caller cannot assume a cached default or infer it from topology. Required d2 parent integration: narrow actual no-probe reproduction and common current contract correction, with concrete proposal if managed plan changes. Not a native-only waiver; prior d1 acceptance remains bounded and full parent review must see closure. Author notified; no fix/acceptance claimed.

Post-acceptance shared serial-source finding (16Nov2026): root read actual
serial._verify_port/acquire_port and managed lun_guest guest_serial caller.
Every socket.error becomes busy and finally closes. D2 common owned helper
correction is mandatory (exact EADDRINUSE only, unknown no retry/cleanup,
incarnation/reservation binding); unscoped legacy remains unchanged. Candidate
implementation pending at disposition; full original-parent review must close.
