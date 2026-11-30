## Task 7: Verification, packaging and handoff

**Files:** operator documentation, release note, qualification matrix, validation reports and patch package in workspace.
- [ ] Run all added tests and directly affected regression suites, SQL migrations and object/service version hashes. Expected pass or explicitly recorded platform/dependency limitations, never fabricated success.
- [ ] Attempt Linux/libvirt/iSCSI integration only in isolated available local environment; if unavailable record exact blocker and keep production qualification false/default disabled. No remote deployment authorized.
- [ ] Fresh independent whole-branch review, address critical/important findings with failing regression tests then rerun relevant suite.
- [ ] Produce reproducible commits/patches/checksums, reviewable source and Russian administrator guide. Record scope actually implemented versus accepted spec, test environment provenance and outstanding real hardware qualification. Do not claim completion while required code remains.


## Handoff additions recorded after reviewed Task4

Documentation consistency: the design's current concurrency paragraph scopes
one active device operation to persisted/started LUN topology; independent
ordinary devices on unmanaged VMs may run concurrently. Reconcile the original
plan's shorthand global sentence "A VM has one durable active operation" with
that already-approved scope when finalizing documentation. Preserve the rule
that every unclosed ordinary record, including WAITING, blocks NEW first-LUN
admission. This is documentation alignment, not a change in approved behavior.

Native qualification risk from final5a2z review: custom BaseException injected
inside installed FC nested callback exceeded60s and remains inconclusive for
callback liveness. Preserve the bounded raw experiment in source qualification
evidence. Passing enclosing-helper cancellation and task-owned subprocess exit
are different tests, not proof of that nested path or remote-effect retirement.
Default-false rollout and real-host qualification boundaries remain mandatory.

Do not start final acceptance before all mandatory Task5 and Task6 code and
scoped reviews complete. The ledger is authoritative for accepted task bases,
fixes and retained evidence. Existing task-specific suites are evidence; select
one final combined run from actual changes rather than repeating every prior
per-task command. The final whole-branch reviewer receives a review-package
from fab4aa5258919dc40dc08a003fc5bbfeb884c179 to the final implementation HEAD,
plus the approved spec, current plan, source reports and minor findings below.

Delivery root is /Users/dmitry/Desktop/cinder/delivery/lun-hotplug. Preserve the
existing historical nova-foundation.patch and its documented scope; produce a
clearly named full patch/series with source base, final commit and SHA256SUMS.
Include the reviewed standalone client source/wheel and exact install/auth/
operation commands, migration and mixed-writer rollout/drain instructions,
feature-disabled behavior, supported topology and administrative recovery limits.
Do not bundle protected journals, user credentials, .venv, local caches or raw
source archives. Root openstack_lun_passthrough_summary.md and live STATUS.md
must agree with the final implementation and qualification matrix. Preserve
storage-monitoring.md and original input/source trees. Keep a copy of the
approved design in delivered documentation, with links that work outside this
local checkout. User expects a clickable delivered-file link plus absolute
folder path.

Packaging housekeeping identified at the storage handoff: the one tracked
internal SDD file is
`.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a2s-report.md`, originally
force-added with checkpoint1. Preserve its local evidence file, but remove it
from the final tracked source tree/index in a scoped packaging commit before
generating the final base-to-head patch. Do not delete the local report or
rewrite history. Other SDD reports/briefs remain ignored. Curate relevant test
provenance into the deliverable validation report; do not ship the internal
workflow transcript as Nova production source. Verify the final package has
no .superpowers/ or other transient tool artifacts.
A consolidated base-to-final-HEAD patch satisfies the full-patch deliverable.
Do not emit an unfiltered historical format-patch series that reintroduces the
internal report through earlier commits despite its absence from the final tree.

Minor qualification rollup through Task4 (retriage in final review): existing
pbr/distutils, SQLAlchemy Inspector, policy JSON, Eventlet/lockutils warnings;
macOS import-only capability/optional VSBD adapters and sync-tpool mode do not
prove native Linux/thread scheduling; unavailable MySQL/PostgreSQL skips and
pre-existing serial-console socket tests are not passes. Task4b wheel build
has disclosed byte-compilation-disabled warnings, with separate in-memory
syntax and extracted-wheel console/module verification. Task4b malformed-URL
finding M1 was fixed in8a95a09 and independently closed; do not reopen absent
new evidence. Native SAN, guests, migration and HA remain unqualified until
actual tests establish them. Source receipts and HTTP/libvirt doubles are not
deployed broker/driver/fencing evidence.

Only one warranted local native-environment feasibility attempt is useful if
availability may have changed; do not repeat denied Docker/network actions or
request impossible sandbox escalation. Preserve the session VPN. No remote
cloud, SAN, VM, service, fencing, deployment, push or merge action is authorized
by this local implementation task.

Managed LUN capacity-extension limitation: consume the accepted PVS report's
exact final contract. Current v1 does not qualify device=lun resize and records
needs_reconciliation/pvs_event_unsupported before native observation/dispatch.
Document this prominently, separately from supported ordinary-disk extension
on a VM with completed managed LUN topology. Include the exact inspect/no-effect
administrative disposition and the constraint on using Cinder extend for these
managed LUNs until qualified; Nova's event refusal does not undo Cinder's external
size change. Do not claim that libvirt/QEMU universally cannot resize LUNs or that
this branch qualifies their capacity-refresh semantics. No Cinder policy patch
or native deployment is authorized by this documentation handoff.

Task5b review-fix backend qualification gate (candidate db52890): four SourcePublicationBackendTest tests cover absent-source-row publication and stale transaction read views for LUN/ordinary admission, using MySQL/MariaDB REPEATABLE READ or PostgreSQL READ COMMITTED. They were not executed locally: no backend available. SQLite tests exercise the protocol/serialization and do not reproduce concurrent independent row writers. Preserve this named gap in final qualification and deployment gates, including the dedicated empty disposable DB command in task-5b-report.md. Do not count skips as success or repeat denied Docker/network actions; any later execution needs the appropriate isolated authorized backend. Use final accepted5b re-review for the source-correctness verdict.

DB routing/cluster boundary: read `task-7-cell-db-qualification.md`. The current Service-row publication anchor and one-database backend tests are not proof of Galera multi-primary exclusion. Verify actual writer routing/transaction affinity and failover; two writer endpoints require the explicit race/certification qualification described there. Do not assume Kolla defaults or claim an unexecuted failure. Include this note in final whole-branch review and deployment qualification.

Additional mandatory qualification handoff: read task-7-stop-native-qualification.md for the concrete local stop libvirt/QEMU profile, raw state/current-run evidence, all-writer/queue exclusion, CPU/share/serial and runtime limits. Derived from bounded5e1b preparation; no native test or deployment proof claimed.

Mandatory OPEN regression handoff: task-5e4-open-regressions.md records actual unmanaged delete nested-UUID-lock hang found in full legacy test_stop cleanup. Must close with source fix and original selector before5e4/final feature completion; stop-only alternatives do not count as that test passing.

Required firmware gate: task-7-firmware-qualification.md records actual c2/c3/d-e source integration and unrun same-host BIOS/stateless/stateful UEFI native/profile/access checks. A finite provider or mock-positive is not installed-host qualification; no security disabling or native deployment is authorized by this handoff.

C2 review follow-through (2026-11-15; source unit still under correction): retain
M2 from task-5e1c2-review.md in final review triage. Initial eight raw test logs
were retained, but their argv/selectors were reconstructed separately and the
original shell wrappers were not recorded contemporaneously; commands.jsonl
begins exact recording at red4. Do not silently upgrade this provenance.
Original cover remains238/239 plus focused version correction2/2, regardless of
later new correction covers. Known policy/pbr/SQLAlchemy/Eventlet warnings,
macOS import shims, sync-tpool and fake peers are not warning-free/native proof.
I1/I2 are active mandatory fixes, not deferred minors. M1 misleading negatives is
included in their correction batch; require actual closure in c2 rereview.

D1 accepted source93c65ce: final reviewer MUST read task-5e1d1-review.md and task-5e1d1-final-handoff.md. M1 inherited pbr/distutils/SQLAlchemy/Eventlet/policy warning debt remains; never blanket-suppress or label pristine. M2 new approximately680-line test_lun_local_start integration helper is coupled: triage named resource/action/outcome extraction without losing selectors or real API/DB/conductor coverage. Neither Minor was silently discarded or fixed by acceptance. All five qualifications are explicitly mapped to d2/e/5e2-4/5f-g-h/6/7; native and backend/HA UNRUN. D1 frozen87/87 covers36NovaPython+2scripts, not38Nova or fullfeature. Whole-d needs d2 and originaldd627da..finald2 review.

Current acceptance correction, 2026-11-16: the historical C2 block above was written during fixes; its I1/I2/I3 were subsequently closed in task-5e1c2-final-review.md and task-5e1c2-final-handoff.md at0344133. Keep the eight reconstructed-command provenance exception and denied socket-attempt evidence. C3 source accepted1785462 with I1-I4 closed; c4 source accepteddd627da; whole-c source closed. Consult those final handoffs, not intermediate statuses. D1 accepted93c65ce as bounded source; d2 ordinary completion is active and whole-d still open. These are source-review dispositions only, not native qualification.

D2 qualification follow-through (16Nov2026; code still active, NOT accepted):
consume its final report/parent review when available. Ordinary compatibility on
the feature-enabled host must be qualified separately from managed whole-LUN
eligibility. The current local milestones do not establish any native row below.
- Cold compute with _disk_cachemode unset: actual supported and unsupported
  O_DIRECT outcomes, explicit/backend/shareable cache policy, uncertainty before
  destructive HARD, pending probe restoration/no replay and stage retention.
  Converter fixed-writeback proof is distinct from guest disk cache behavior.
- Real libvirt inactive/live XML: selected host-model expansion, generated
  aliases/defaults and i440fx/q35 controller/address graph; preserved explicit
  addresses, sources and CPU policies; graphics autoport policy versus live
  allocation; selected host security-policy labels versus actual same-run labels.
  Existing firmware local_file_dac_v1 does not qualify active SELinux/AppArmor.
- Ordinary missing/retained FC/iSCSI/NFS/RBD/NVMe, replicated existing MD,
  encryption, root/backing/kernel repair including configured filesystem resize;
  loss of native reply must not retry, publish stale CI or launch on uncertainty.
- The shared managed start/HARD and startup/resume cache-plan correction and
  post-restart mount-reference correction need actual changed-contract peer and
  restore coverage. Source omissions are mandatory code/review work, not runtime
  waivers. Native mount/helper/security/network/daemon testing remains UNRUN here.
Do not extend these notes into permission to modify hosts, SAN, security policy,
start helpers/listeners or deploy. Source-only completion must name every
unexecuted installed-profile/backend/HA condition in delivery qualification.

D2 ordinary DM native qualification remains UNRUN: requested ABI4.45.0 now
source-backed by upstream Linux5.14; exact deployed kernel/architecture ioctl
layout, flags, table target grammar, key-redaction boundary and full sysfs/
transport/offset identity must be exercised in the allowed lab. Source fixtures
084–089 do not qualify an installed kernel or prove process-wide zeroization.
Only typed nonsecret proof crosses privsep/RPC; no native raw table capture in
published artifacts. Actual ordinary secret lookup/error/define/value and
external LUKS owned effects also require native qualification after source closure.

D2 evidence boundary additions through194:128 attempted real IPRoute socket
construction in three tests and was denied EPERM;131 unit guard blocked privsep
startup. Do not claim no socket attempts; no successful socket/helper effect was
demonstrated. Fixture replacements preserve exact outer OVS source bodies.
179–184 cache diagnoses used an inherited fake DB writer and do not prove DB
cache refresh;185 is the actual RED,190/191/193/194 cover the fixed real path.
New shared serial and typed-runtime-mount corrections require full-parent review.
PMEM retention in same-VM start/HARD is an explicit behavior difference from the
legacy unconditional zero and must appear in operator/release documentation.


D2 source-bound limits after216: supplied Cinder ZIP rejects encrypted multiattach
(create_volume490–497, retype volume/api1939–1942); do not present d2 as adding
that unsupported mode. Still qualify dangling incomplete secret/reassignment
exclusion. Legacy PMEM Resource metadata has no namespace UUID; first admitted
binding seals current exact allocation+observed namespace identity forward,
without claiming detection of historical same-name replacement.

Minimal CPU-only domainXMLToNative route is source-qualified for the audited
libvirt10 path in task-5e1d2-cpu-producer-source.md, not arbitrary guest XML or
other versions. Actual native minimal-input shape, returned CPU default/properties
and capability drift remain UNRUN. No command string is executable authority or
a journal/log artifact. Serial211/214/216 are overlapping small fake-socket
selections, not additive final test counts or actual port/listener proof.

External crypto source profile added after269: cryptsetup2.7.0 readonly LUKS2
inspection suppresses normal metadata auto-repair with disable-locks; one-shot
activation restricts token/reencryption/integrity/OPAL shape and disables external
tokens/keyring publication. Plain defaults include the compiled password hash
because key-file='-' is stdin, not a named-file no-hash path. Exact source
disposition and exception/output confinement are in external-crypto-source.md.
Native cryptsetup/libcryptsetup/libdevmapper/udev, actual header stability and
file-loop lifecycle remain UNRUN. Qualify redundant-header damage without any
metadata writes, actual wrong-key/cipher/capacity failures, exact generated DM
UUID and table, protected custom-link publication and subsequent detach/restart.
Native create includes intrinsic udev and internal failure cleanup; an exit
status is not no-effect evidence. Lost results must retain UNKNOWN without
Nova retry/close/link/CI publication. No raw header/digests/salts/key contents or
raw process output may appear in qualification artifacts. Required source tests
do not stand in for this deployed profile, all-writer or physical-SAN evidence.

After292 source refinement: fixed local privsep IPC may carry the ephemeral
open passphrase; Nova control-plane RPC/OVO/journals must not. Installed source
audit covered oslo.privsep3.6.0 serialization/request/daemon reply logging;
actual socket/privilege/capability transport remains unrun. Qualify public-only
reply/fixed errors and no secret in logs under the deployed transport. No new
rootwrap filter or privilege grant is part of this source release.
Normal cryptsetup2.7.0 LUKS2 sector_size4096 emits sector_size:4096 without
iv_large_sectors. Native DM UUID is snprintf-bounded to128 ASCII bytes while
the full mapper name is unchanged. Test long actual FC by-path identities,
equal-prefix UUID collisions and full-name/raw/header/table confirmation.
Archive SHA and exact primary function pointers are in the final section of
task-5e1d2-external-crypto-source.md. This source finding is not native proof.

After305 required native-new NFS correction: supplied Cinder creates encrypted
QCOW2 with embedded LUKS1, not raw LUKS. Prior256/257 raw-file positives do not
qualify that producer. See task-5e1d2-qcow-native-source.md and final d2 report
for correction evidence when complete. Native qualification must include real
Cinder-created QCOW2, available/deferred mount and HARD under ordinary I/O,
crypto extent identity and physical growth, native secret/init/password, and
actual snapshot/backing resources. Observer has no writable open or repair;
top-header structural proof is not a full allocation/backing/password proof.
Do not convert/fix/reformat the volume as a substitute for format-aware reading.
## D2 fresh PMEM writer and exact database profile

The after342 PMEM release relies on firmware.serving's NEW RequestContext and
absent installed per-context enginefacade state before writer entry; Service
UPDATE and own Instance current lock precede the first consistent SELECT.
This is not equivalent to refreshing an old RR transaction. Include exact
firmware/context/enginefacade source in bundle qualification and inspect caller
context isolation plus non-PMEM no-cell-scan controls. Foreign PMEM current and
migration claims still require the separate ComputeNode→sorted Extra check.

Record actual MariaDB version, isolation and innodb_snapshot_isolation when
qualifying the current-read path: upstream docs distinguish its newer defaults
and whole-transaction conflict rollback from traditional behavior. No variable
was changed here; do not silently prescribe a global setting to make tests pass.
https://mariadb.com/docs/server/reference/sql-statements/administrative-sql-statements/set-commands/set-transaction
SQLite/SQL statement-order tests do not prove RR/Galera scheduling or every
assignment writer's participation. Native-operation replay rules remain binding
regardless of a transaction conflict or transport retry policy.

D2 NFS graph qualification after367: read nfs-backing-source.md and the final
qcow-native-source.md supplied-producer section. Qualify actual encrypted and
plaintext snapshot chains, present/absent current secret, source/live XML,
per-layer explicit backingStore secret references and terminal empty node.
Libvirt10 does not propagate the top secret into detected backing sources;
inactive XML may omit detected backing. Current .info is corroboration, not a
cross-service lock/history proof. Include actual Cinder snapshot deletion and
base-name remapping/name_id cases, member/witness replacement and incomplete
.info writes. Source tests with temporary files do not prove native NFS cache,
QEMU backing I/O, password correctness or Cinder/Nova exclusion.
Supplied Cinder's NFS export inspector rejects external-data and extended-L2
flags; preserve those source exclusions without claiming arbitrary old imports
or another producer. Zstd is structurally allowed there but requires exact
QEMU CONFIG_ZSTD/build qualification, not version-number inference.

D2 PMEM final inventory must include extracted nova/privsep/ordinary_binary.py
and both ordinary_pmem modules plus the exact fixed ndctl71/Linux5.14 static
DAX profile. Tests348-361 use temporary sysfs and fake native leaves, not an
actual ndctl child, DAX device/content inspection or libvirt canonicalization.
Preserving source paths/no-zero control proves program behavior only; actual
same-VM content retention across requested start/HARD remains native UNRUN.

Read-only QCOW/backing source-copy provenance is recorded separately in
task-5e1d2-qcow-backing-source-manifest.json (root16Nov2026): exact hashes for
12 QEMU8.2/libvirt10 source copies plus the supplied Cinder ZIP and seven
relevant members. Preserve URLs/hashes in the final qualification artifact;
do not bundle the input archive or confuse source hashes with target binaries.

D2 shared mount confirmation correction changes managed share mount/umount,
ordinary NFS mount and generic NFS detach accounting together. Include pending
grant envelope, exact owner-thread post-confirm settlement and same-process
lost-confirm quarantine in final bundle/dependency inventory and qualification.
Root source check: stop readiness2/RPC6.12 remains; new local-power admission
Service publication barrier requires>=82 before own Instance and journal.
Old Service81 target returning readiness2 alone cannot pass that DB admission.
Version numbers do not prove mixed-process deployment or native runtime behavior.

D2 TPM/Ceph qualification additions after424: include ordinary_tpm compute/
libvirt modules and the shared ordinary_secret key-identity correction in final
source/compiled inventory. TPM retained public identity is same-owner forward
binding, not historical generation proof; source tests use fake secret objects
and no real swtpm state/daemon. Qualify actual existing TPM state preservation,
private/ephemeral secret XML and lost native/confirmation outcomes separately.
Null returned key ID is restricted to actual built-in fixed ConfKeyManager with
its zero UUID validation; no arbitrary key-backend exemption.

Ceph source findings are in task-5e1d2-ceph-source.md; include source tags/hashes
and exact selected runtime/build qualification for the final helper. Fresh OS
thread/THREAD-keyring ownership, key clone lifetime, local timeout-vs-mount entry,
bounded retained workers and actual local privsep IPC remain native UNRUN when
only fake syscall/thread seams are used. No raw secret= route or mount.ceph
opaque fallback is qualified. Include already-loaded Ceph and relevant tested
kernel crypto algorithms; source absence of a modprobe child does not itself
exclude kernel crypto autoload. Hostname resolution and mountinfo normalization
must follow selected source and retain original protected export. Private
ceph-conf early --show-config-value fsid is distinct from --lookup/global_init.
No raw config/key/credential fingerprint in public evidence. SDK/Keystone fake
HTTP canary controls are source behavior, not deployed Manila/auth/cache proof.
All shared ordinary/managed Start, startup and scoped mount consumers belong to
the same bundle. Neither an interim refusal nor a passing private-reader test
is complete Ceph mount support. No native effects authorized by this inventory.

Ceph kernel coherence after437: source-profile selection for shared needed mount
must agree with C3 Linux6.8 target;5.14 notes are references. Inspect TOP Ceph
source note for6.8 option/default/keyring/crypto deltas and hashes. Candidate
bounded release/config/module/crypto observations are NOT installed-source
equivalence. Existing deployment gate must correlate actual kernel/module/utility
build artifacts/config with selected sources; no second readiness service or
new independent /etc manifest is being introduced. Real native remains UNRUN.

Ceph v2 observation/directory additions after474: final inventory includes
complete mountinfo public projection, same-FD Linux6.8 statx unique mount ID,
boot and mount namespace identity, and separate durable missing-directory child.
Source offsets/flags/syscall and exact tag hashes are TOP Ceph source note.
Fake libc buffer tests and fake proc/FD drift controls do not qualify installed
ABI, actual namespace equality across compute/privsep, private target-FD handoff,
kernel mount targeting or descriptor lifetime across timeout/thread exit/fork.
Required final source/native boundary includes these, no native test authorized
here. Preserve original target path in durable evidence; only worker-private
owned descriptor may select fixed proc-FD mount target. New retained v2 umount
is key-free and witness-bound; original v1 receipts and UNKNOWN exclusion stay
immutable. Include shared Stop, startup pending reconstruction and scoped manager
credential consumers in the same source/all-writer bundle as ordinary/managed
Start. One directory confirmation loss must not be hidden by later path presence.

Ceph reservation/removal additions after506: include derived immutable prepared
NOT_SENT directory/target reservations, exact positive child consumption and
same-process uncertain confirmation quarantine in final all-writer inventory.
The fixed host-only source-cell reader must verify actual manager/engine against
HostMapping; it is exclusion data, not native authority. Feature OFF cannot
erase previously durable pending work. Short publication and every overlapping
legacy NFS/v1/unscoped writer participate in the host gate. Gate must precede
get_state/use_count admission; restore holds the gate while waiting use_count,
so the opposite order deadlocks. No callback IO under point/condition locks.
SQLITE/fake scheduling does not prove MySQL RR/Galera or cross-process exclusion.

New v2 physical removal uses fixed Linux6.8 x86_64 umount2 syscall166 with
NOFOLLOW8 only, parent descriptor outside target plus exact basename. A target
root O_PATH descriptor cannot stay held across normal removal because it adds
a busy mount reference. Root/descendant checks and normal propagation semantics
must remain explicit. Source/hash chain is TOP task-5e1d2-ceph-source.md.
Fake ABI tests do not prove actual privsep namespace equality, parent-FD late
lifetime, permission/capability behavior, propagation or installed kernel ABI.
New direct numeric Ceph mount has mountinfo root '/' by exact source; retained
observations keep their literal root. Neither these facts nor a version string
establish deployed kernel equivalence. Native tests remain UNRUN here.

Ceph security-output qualification after513 is OPEN separately. Exact6.8 source
chain TOP Ceph source note shows security_sb_show_options before Ceph output,
SELinux explicit context options and policy-dependent bare seclabel. Existing
common C3 firmware_runtime.security currently permits only actual capability
plus optional yama inventory; it does not qualify SELinux/AppArmor/other stacks.
No host policy/security setting may be changed as an implementation shortcut.
Keep full retained literal security fields; do not silently strip or broadly
normalize them, and do not call this limited common profile general host-policy
compatibility. Native profile and actual compute/privsep security context remain
part of final qualification, no native action authorized by this note.

Host bootstrap correction after522 belongs to the same bundle: initial libvirt
up notification may occur before Service creation/version update or HostMapping
discovery. Fixed local retry state may retry only readonly restoration under the
same gate after genuine authority becomes available; no effect replay or default
cell. Real disconnect invalidates the marker so a later consumer cannot revive
an old connection. Include ordinary feature-OFF/new host/late mapping and local
UNKNOWN quarantine in final regression inventory. Fake tests are not live
compute startup, libvirt event scheduling or cell-discovery qualification.


Ceph needed mount qualification after549: exact Linux6.8 namespace/pnode/
proc_namespace/proc-fd source distinguishes newly allocated original mount from
propagated peer/slave clones. Parent ordinary+unique ID/context and full-prefix
ready evidence are bound; shared destination yields a new shared group only,
nonshared destination private original source. Target-FD pin does not prevent
kernel do_lock_mount following concurrent stacking. All-writer qualification,
pre/post checks and UNKNOWN quarantine remain necessary; no root-level atomic
compare-mount claim. Task5e1d2-ceph-source.md top carries hashes/ranges. Source and
fake ABI checks do not prove actual mount propagation, Ceph daemon interactions,
Linux scheduling or remote filesystem settlement. No host propagation/security
changes are authorized or performed to make the profile pass.


Ceph fixed native source paths now include mount_owned and umount_owned; first
focused controls through596 use fake syscall/worker/observer leaves. True
oslo_privsep3.6 dispatch+future callback logging was exercised with a fake
channel (576), not a socket/helper process. Ordinary Start/HARD and retained Stop
actual API/conductor/DB/manager paths were exercised with fake mount/umount leaves
(579/581/595). Source-ordered kernel option output regression573 prevents a
fixture/implementation ordering tautology; raw witnesses remain literal. Known
native scheduling/propagation/EBUSY/SAN/Ceph qualification remains UNRUN.

Changed-boot classification is local kernel-incarnation evidence only; full
specification in D2 brief END and random.c exact hash in Ceph source note. It
must never waive remote effect settlement or Masakari/Ironic/etcd ownership
rules. Old v1/non-Ceph restoration must not inherit a new global6.8 probe.

Stop owner authority checks are intentionally between returned native subcalls:
Invocation owner helper workers1, active native subcall workers2.595 uses narrow
opt-in Stop fixture for original owner/no outstanding subworkers;596 proves an
actual native destroy fake attempting OVO is still refused/UNKNOWN. Ordinary
fixture default remains workers0. No source authority-check relaxation occurred.

### Evidence inventory after608: prior-boot logical references

602/604 source/fake tests exercise own prior_boot_absent release with fresh
canonical child (actual API/conductor/DB Stop in604). No native umount is sent.
607 needed remount preserves all old logical users; only exact own confirmed
ack updates own per-reference binding.608 negative controls preserve pending
and v1-only restoration does not acquire new Linux6.8 epoch prerequisite.
Tests fake actual kernel boot/namespace/mount leaves; real reboot, all-writer
concurrency, kernel mount and remote filesystem settlement remain UNRUN.
Do not present changed boot as fencing or UNKNOWN retirement. Managed Start,
startup/resume v2 preparation/children/private helper wiring still OPEN at608.

### Shared startup/resume evidence after627 (D2 still incomplete)

618/620 actual managed Start/HARD retained/needed Ceph paths use common current
checks and derived directory/private mount helpers.621 directory UNKNOWN stops
before mount.623 fixed OVO+actual DB startup share_plan/share_cell publication
reserves NOT_SENT paths;625 actual conductor rejects early resume and enforces
derived ordered confirmed directory/mount children before terminal completion.
627 actual managed startup retained Ceph/resume needed Ceph use sealed plans;
terminal retains plan/cell and preceding receipts. Kernel, IPC, libvirt and
external services remain faked; this is not native/runtime or backend concurrency
acceptance. Source-cell/current mapping/old-peer/lost-publication controls and
reached ordinary/absent-domain callers remain open at this checkpoint.

Ordinary startup power boundary: D2 shared-plan integration preserves the
pre-existing topology=None winning-resume legacy _hard_reboot branch, explicitly
permitted by lun_startup.driver_boundary. This is separate from the new explicit
ordinary start/HARD decomposition. Running-guest startup + owned-share positives
do not prove stopped/absent ordinary startup repair or real hardware. Include
exact branch/error evidence from final D2 report in whole-parent/branch review
and native compatibility qualification. Never let this ordinary boundary serve
as managed-topology or first-LUN bypass.

Replicated ordinary NVMe MD retention (D2 candidate, after663): new bounded
compute/privsep ordinary_md v1 evidence and observer qualified from pinned
mdadm4.2/Linux6.8 sources, exact paths/hashes in task-5e1d2-nvme-source-notes.md.
MD node is never opened by the observer (create_on_open can allocate one).
Selected NVMe namespace FDs only; current sysfs metadata_version selects MD1
location; actual logical block size controls reserved superblock extent, and
empty reserved badblock-log/bitmap ranges exclude alternate probes. Clustered
feature0x100 refused; normal internal bitmap remains supported. Stable identity
is distinct from health/counters, and metadata validity is not bitmap cleanliness
or permission to assemble an absent array.

661 actual ordinary Start/HARD1/1 with real conductor/DB and compute direct SQL
disabled; external namespace/sysfs/libvirt leaves fake.663 schema/extent tamper
plus that positive3/3. No native MD/device/sysfs/udev/kernel/module/helper calls
or runtime topology/scheduling/all-writer proof. Retention drift/one-replica and
assembly still in progress at this checkpoint; final report must replace these
interim boundaries with exact final source/test evidence. Neither this ordinary
compatibility row nor the retained-array tests expand managed LUN API beyond
whole FC/iSCSI. Linux/backend/HA qualification remains separate and UNRUN.

After688 MD restore remains implementation in progress. Candidate host-profile
observer is released only for actual bounded kernel/root/ns/loaded-module and
private kmod31 dependency observations. Linux kernel helper uses init-root FS;
container modprobe/config evidence cannot be labelled host-helper equivalence.
Preserve modprobe argv0 when pinning its resolved multicall kmod executable.
Deployment must qualify exact vendor/build/config/root and external actors.
mdadm4.2 udev rules invoke detail/blkid/mdmonitor, and have no blanket final-MD
exclusion from incremental assembly (nested RAID payload can match). Monitor
may run alerts/move spares. Do not claim alias-only host behavior, global writer
exclusion from Nova Service floor, or runtime acceptance from fake leaves.
No host settings/processes/devices/services changed or native MD tests run.
Final D2 report must describe these concrete limits and candidate observer
scope accurately; these notes are not a substitute for final implementation,
failure matrix, full-parent review or final whole-branch review.
