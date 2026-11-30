# Task5e1d2 — topology-free ordinary start/HARD compatibility

SOURCE RELEASED 2026-11-16 from accepted d1 HEAD
93c65ceaac3219aeb50f73fcd85bb6bff8150045. Read task-5e1d1-final-handoff.md for
current accepted interfaces and every review qualification. Parent ORIGINALBASE
for whole-d review is dd627dafe4ce5a95b1f0db7a2f5c56847021f6b8.
Fresh sole author, no parallel source.
This completes existing required ordinary compatibility, not a new power API.

Read parent task-5e1d-brief.md including D, task-5e1d1-brief.md, released final d1
handoff/report, task-5-source-files-handoff.md and current local-power contracts.
Historical predecessor versions are not current. No broad predecessor reaudit.

## Actual result and atomic choice

Complete actual topology-free ordinary start/HARD with feature enabled through
API/RPC/manager/driver while preserving legacy ordinary hardware semantics.
Actual admitted snapshot.topology=None is authoritative; same journal owner,
atomic admission/task/source exclusion through completion. No read-only protected
lookup followed by legacy task save: first attach could complete between them.
No fake managed topology, startup-shaped request or managed hardware constraints.
Newattach disabled/feature-off and completed managed d1 behavior must remain.

One winning operation retains uncertainty and resources; no replay or admission
of first LUN while old effects remain unresolved. Duplicate/stale/late callbacks
cannot acquire new authority or target replacement. Current absence/task flags/
etcd expiry are not native settlement. Actual native profile/installed runtime
qualification remains separate task7, never fabricated by a caller boolean.

## Proposed concrete decomposition to refine before edits

Write the smallest complete sequence of reached legacy helpers, metadata and
native boundaries to task-5e1d2-work.md before substantive source edits; root
resolves exact representation questions. Do not wrap a whole opaque legacy body
or grant generic Instance.save writes. Reuse finite existing machinery only when
its actual owner/purpose matches. No caller stage/ready marker.

- Capture complete ordinary guest/BDM/accelerator/mdev/share/source inputs under
  the own record, external network/Cinder/Placement/image reads outside SQL.
  Ordinary legacy PVS boot rows need not manufacture managed consumed-policy
  history; preserve their real ordinary semantics without invoking c1 managed
  promotion or applying an invented anchor. Name any existing capture mismatch.
- Account original-domain stop and reached save/undefine/resource cleanup with
  exact phases and original identity; never rediscover a replacement as original.
  Consume protected source-files evidence where deletion really occurs; distinguish
  actual private deletion from retained/shared resources. No arbitrary path proof.
- Account instance-directory and image/backing repair, serial, volume/crypto,
  VIF/event/share, mdev and CPU helpers individually as needed. Preserve supported
  ordinary branches and validate known prerequisites before first effect. Separate
  assembly from resource effects. Never retry an entered uncertain create/destroy;
  a legacy ambiguous retry is not settlement evidence.
- Define/launch/observe under the same owner. Fixed ordinary terminal writer
  persists confirmed vcpu/default-device/machine/device_metadata/share status and
  vm/power/task outputs; no topology/schema/consumed-policy invention. Generic
  manager error/finally/decorator writes may not discard ownership on uncertainty.

Named actual old helper chain from d author: manager._power_on reads network/BDI/
accelerator/shares, mounts shares, calls power_on and activate_all. _reboot_instance
also deletes dangling BDMs, writes pending/started/power/task and invokes bad-volume
and error/final writers. Driver._hard_reboot reaches cleanup/undefine/serial/VIF/
CPU/force-volume cleanup, ensure_tree, Placement/mdev allocation, guest assembly
with Image/serial/crypto effects, Glance backing repair when auth_token exists,
create_guest_with_network event waiting and mdev retry, running polling and DB
backed device_metadata. Inspect current named bodies only as required; supplied
source references are starting points, not assertions that every side effect
must be duplicated without considering safe equivalent ordinary semantics.

## Tests, evidence and closure

Actual ordinary API/RPC/manager/driver positives feature-on/off, with no topology
seed or fake managed allocation; existing repair/no-repair and relevant ordinary
backend/crypto/mdev branches. Both admission orders versus first LUN, including
attach completes before ordinary write; UNKNOWN retains first-LUN exclusion;
stale/duplicate/late callback, early known incompatibility, real conductor with
compute SQL disabled, no peer in SQL TX or conductor in unsettled native closure.
Run meaningful managed-d1 integration controls where interfaces change; no whole
Nova or unrelated predecessor suites. Focused RED/GREEN then one frozen affected
selection, exact first-run recorder/raw history, static/source checks and version/
readiness gates. No installs/native/socket/cloud/host/power/security/push/deploy.
Local commit only after root release. Raw logs ignored with tracked manifests.

Write full task-5e1d2-report.md with actual bodies/phase/error matrix, exact versions,
evidence, preserved semantics and remaining e/5e2–4/f/g/h/6/7 limits. Root reads
complete report and evidence, then independent full parent ORIGINALdd627da..final
package review (including new d2 and all changed d1 interfaces). No third extra
whole-d review after that gate; no self-acceptance or premature e release.

## Binding global constraints

- Hotplug and recovery must not automatically shut down, reboot, reset or pause the VM, or hot-unplug a controller. Explicitly requested lifecycle operations retain their native power semantics.
- A DISPATCHED/UNKNOWN physical effect is never replayed. Preserve transport, BDM and attachment while QEMU may use the disk. Persist intent before effects.
- A VM has one durable active operation. Admission, ownership and revision updates are atomic. Timeout/heartbeat expiry never proves fencing.
- Preserve existing disk/controller addresses. Feature disabled by default; KVM x86_64, single attach whole FC/iSCSI devices only. No encryption, multiattach, PR, partition/LVM/dm-crypt or arbitrary host path API.
- Old API disk/cdrom semantics remain. Disabling the flag does not disable safe detach, recovery or restoration of existing topology.
- Same-cell lifecycle support and migration target qualification are part of completion. Cross-cell transfer must reject managed topology before effects.
- Source archives and neighboring repositories are read-only inputs. Work only in this independent clone. Local tests do not prove SAN/QEMU/guest or HA acceptance.
- New API version is PVS 2.108, following local 2.107. Upstream history checked 2026-11-10 did not publish 2.107/2.108; document this as fork semantics, not upstream Epoxy support.

## Execution handoff

Use cached .venv and validation/run-unit.py; NOVA_UNIT_SYNC_TPOOL=1 for external
fake peers where required. No dependency installation/escalation retries or real
socket binding. Preserve raw failed attempts, source hashes and exact argv/env.
Keep .superpowers work/report files untracked, validation raw logs ignored;
only recorder/manifests/selectors/results/README are delivery evidence. Write
named ordinary fixtures rather than indiscriminately expanding d1's switch-heavy
helper. No repeated completed predecessor audits or suites. Current OVO1.19 /
Service81 / RPC6.13 / start readiness1 are pinned in the accepted handoff;
represent actual new wire/phase contracts explicitly with exact old-peer tests.
Root resolves your concrete decomposition before substantive source edits.

## Root disposition of complete A–D proposal — 2026-11-16

Root read all126 lines of task-5e1d2-work.md and the additional CI-writer and
firmware-seam note. Named actual manager/driver cleanup, hard-reboot, event,
image/backing and admission/capture bodies were inspected. Decisions below
resolve representation; source implementation and local commits are released.

A. This feature is qualified on KVM x86_64 compute hosts, as the binding global
scope states. Do not turn d2 into support for LXC/parallels or every architecture.
The new owned ordinary profile is the SAME feature-enabled host profile, not
managed-device eligibility applied to each ordinary VM. On that host, preserve
supported ordinary disk backends, crypto, vGPU/mdev, vPMEM, vTPM, PCI/accelerator,
network/share/console and ordinary boot semantics; no blanket rejection because
a guest could not itself accept a managed LUN. Feature-OFF non-profile ordinary
legacy behavior remains unchanged. Misconfigured feature-ON unsupported hosts
must fail capability readiness BEFORE admission/task/effect, with an exact
host-profile result rather than a caller boolean; test this boundary and state
it in the report. Do not claim feature-ON compatibility on unsupported hosts.
This is the existing feature deployment scope, not a new all-hypervisor promise.

B. APPROVED safe local equivalent: retain the same owner's directory, persistent
definition and NVRAM; explicitly dispose original managed-save after settled
original OFF, then redefine and fresh-launch. Do not invoke broad undefine or
RBD-directory deletion merely to mimic incidental cleanup. Record finite
same-owner retention, not source-private or transfer proof. Existing device
resources remain the exact original instance's; retention cannot confer ownership
over arbitrary paths. Actual missing image/backing/kernel repair is still
required where supported. Any truly necessary deletion must consume the named
protected source-files producer; do not invent path/st_dev locality. vPMEM/vTPM
data retention and resource reinitialization must be explicit in the matrix;
do not silently wipe persistent state as an implementation shortcut.

C. APPROVED dedicated compute/ordinary_power_contract.py and
virt/libvirt/ordinary_power.py with narrowly factored resource seams. Use a
dedicated OrdinaryPreparedGuest, no fake managed topology or managed firmware
readiness. Single pure assembly with typed deferred resource fields is permitted;
seal complete template and exact replacement grammar/slots before first effect.
After each materialization replace ONLY that confirmed resource's allowed fields,
then validate full realized config before definition. No unbounded second
assembly or late discovery of known hardware incompatibility. Fresh ordinary
firmware/access and original/source checks are purpose-specific, without
requiring a managed topology or consumed-policy receipt. New actual CI writes
must use exact captured BDM/attachment/old CI CAS, refresh own expected snapshot
through finite outputs, and stay outside unsettled native workers. No generic
BDM.save or Instance.save bypass. Extend protected inputs for every reached
share/PCI/vPMEM/accelerator field; external service reads remain outside SQL.
Ordinary pre-journal PVS rows are captured/compared as ordinary desired rows;
managed c1 capture/promotion/consumption stays strict and unchanged.

D. APPROVED explicit event selection/registration and launch-paused/resume under
the requested lifecycle. Each native step has separate intent/grant/typed result.
No opaque _create_guest_with_network or old error cleanup. Confirmed paused
launch plus settled nonfatal event-wait outcome may advance to an accounted
resume according to existing policy. An uncertain launch/resume or unjoined
worker remains UNKNOWN; event timeout is not its settlement. Fatal event failure
retains the owned paused guest/resources, records the actual failure and does
not fake completion. No second create on ambiguous mdev error. Do not globally
change unrelated legacy helpers or give hotplug/recovery any power rights.

Implementation should preserve ordinary hardware semantics with these explicit
safe lifecycle equivalents. If a concrete reached backend needs a different
irreversible resource effect, present that narrow seam to root before weakening
its proof or hiding it in a composite phase. Root does not require a new general
storage detector or a broad source-private deletion subsystem for retained files.

## Root ordinary storage disposition / internal sequence — 2026-11-16

Root read actual _get_volume_driver/_connect_volume/_disconnect_volume and
multiattach lookup, VOLUME_DRIVERS, qualified storage adapters and RBD/NVMe
drivers. Do NOT force every healthy ordinary resource through disconnect plus
reconnect merely because legacy hard reboot did so. APPROVED: typed retention
of the original same-owner transport when actual backend-specific evidence
establishes the current binding; reconnect/repair only where actually needed.
Retention is not a path-exists boolean, not source-private proof, and not an
excuse to report success for missing storage. RBD network XML/auth is distinct
from host block connectors; mounted filesystem references/mount-source identity
are distinct again. Do not make FC/iSCSI WWID grammar apply to every backend.

All actually reached effectful reconnect/crypto/repair helpers need appropriate
owned native boundaries that prevent inner catch/retry/cleanup from converting
uncertainty into success. Reuse existing volume/fs mutation seams or selected
FC/iSCSI adapters where their real owner/operation matches. No force=True bypass,
generic trusted-ready flag, dynamic whole VOLUME_DRIVERS blanket adapter or opaque
_connect_volume wrapper. Capture multiattach/Cinder/InstanceList/encryption reads
outside SQL and unsettled workers; preserve other guests' references. Exact CI
writer is required after actual owned connection changes. Native runtime proof
remains UNRUN, and an unavailable legacy driver/package remains its existing
unsupported environment boundary rather than fabricated backend support.

Use sequential INTERNAL milestones under the same d2 author/scope:
1. Durable ordinary input/plan/phase/terminal protocol, dedicated deferred guest,
   actual local-root start/HARD and admission race/UNKNOWN controls.
2. Actual ordinary local-image/backing repair and typed volume-retention/needed
   reconnect/crypto paths, including representative RBD network, mounted-file
   and NVMe/block differences plus existing FC/iSCSI and ordinary encryption.
3. Events/network/share/serial/CPU and mdev/PCI/accelerator/vPMEM/vTPM complete
   reached bodies, all finite metadata/CI outputs, compatibility/version tests.
4. One frozen affected cover, complete matrix/report/commit and original-parent
   review. Root may resolve narrow concrete seams during these milestones.

These milestones are execution order, NOT separate accepted incomplete d2 units
or permission to leave unsupported ordinary repairs silently held. No e release
or whole-d completion until all required ordinary branches are implemented and
source reviewed. Record early passing local-root cases only as bounded progress.
Proceed with milestone1 now; do not wait for all backend adapters before proving
the real ordinary control path. Escalate a concrete unimplementable installed
backend with exact helper/effect evidence, not all-backend speculation.

## Root image-repair disposition — 2026-11-16

Root inspected Qcow2.create_image, images.fetch_to_raw, current kernel/ramdisk
fetch and _try_fetch_image_cache. APPROVED finite safe-equivalent staging:
operation-specific new staging target; bounded download; existing deep-format
inspection; separately accounted conversion/legacy-size copy+extend when needed;
then exact no-clobber publication to the derived Nova cache or instance target.
Retain stages on unknown; no remove_path_on_error or destructive finally.

Required representation details:
- Seal target/cache root, current actual qcow2 backing metadata, canonical legacy
  basename/size, protected image/kernel/ramdisk IDs, intended format/size and
  owner/generation before effects. No arbitrary backing path or symlink-derived
  write authority. Keep no-auth-token no-repair and existing present-image
  behavior; a missing/deleted Glance image cannot invalidate a valid retained
  existing resource merely because a needless fresh fetch was introduced.
- Each output is a new operation-owned staging inode, with exclusive creation
  and exact input/output binding. Inspect reached downloader/helpers: do not
  assume images.fetch or its lower client is cleanup/retry-free. Private staging
  prevents clobber but does not settle an unjoined worker.
- Preserve configured deep inspection, trusted certificates/signature checks,
  rejection of foreign backing/data-file references and format agreement. Known
  required image metadata/capabilities are checked before first destructive
  effect; post-download byte validation must precede publication/native use.
- Honor actual existing cache coordination/usage bookkeeping. Shared cache
  publication needs atomic no-clobber semantics; a concurrent existing target
  must be freshly validated as the intended resource, never overwritten or
  accepted solely because EEXIST/path exists. No new broad cache subsystem.
- Confirm real copy/convert/extend/publication outputs and staged-source identity.
  Lost reply/late worker retains ownership and prevents define/launch/replay;
  stale owner cannot publish over another operation. No automatic partial-file
  deletion under uncertainty. Later cleanup belongs protected recovery scope.

Root accepts this design for reached ordinary repair, not a claim of complete
RBD/LVM/backend support or runtime qualification. Include missing-backing and
kernel/ramdisk positives plus uncertain download/conversion/publication controls
using real code and fake external peers; preserve all failed first attempts.

## Root legacy backing-size / filesystem disposition — 2026-11-16

Root inspected nova/virt/disk/api.py:108-170,190-230 and
nova/conf/compute.py:270. Qcow2.create_image declares the copied legacy base as
FORMAT_QCOW2; disk.extend skips its filesystem path when
resize_fs_using_block_device=False (the existing default), after format-bound
container growth. A raw actual base mislabeled qcow2 must not be repeated.

APPROVED for this legacy-backing repair with the configured flag FALSE:
use the actually inspected format and a separately owned single container
resize of the operation's private staged copy, then validate format/size and
publish no-clobber. No filesystem resize is required by the old declared-QCOW2
branch under this setting. Bind the policy setting in preparation; do not touch
the existing guest overlay or an already published shared base. This narrow
decision is not a generic change to Nova raw-image filesystem resize behavior.

When resize_fs_using_block_device=True, do NOT silently omit the configured
filesystem attempt. Determine actual reached applicability and represent any
needed filesystem effects separately on owned staging, with real supported
format/filesystem proof. Known unsupported filesystem is a typed no-resize
outcome only if actual evidence establishes it. Existing is_image_extendable
can itself setup VFS devices, and disk.extend includes fsck/resize plus caught
exceptions/finally cleanup; those are not read-only probes or an opaque safe
helper. Unknown filesystem/device effect retains stages/devices/owner, never
runs finally cleanup or publishes. A safe equivalent using private conversion
stages instead of a transient mounted device is allowed if it preserves the
applicable filesystem outcome and exact format. Escalate concrete reached
constraints; do not change host configuration or claim TRUE branch supported
from only the FALSE-branch positive. Continue ordinary default branch now.

## Root ordinary BDM mount / startup restore disposition — 2026-11-16

APPROVED within d2: a distinct exact ordinary BDM mount intent bound to the
protected BDM/attachment/old CI, derived export/name/target/options, instance,
host and admitted operation. Reuse existing mount manager lock/pending/owned
resource sets with narrowly typed dispatch. No fake ShareMapping or weakening
share_mount.validate. New ordinary result/reference keys remain distinct from
share mapping UUIDs while sharing the real host+mountpoint exclusion key.

Root inspected mount manager restore_pending/restore_owned/restore_lifecycle,
_mount_owned, Session.native/mount_gate/restore_mounts and DB mount_references.
Confirmed concrete SOURCE GAP: mount_references currently queries only
startup KINDS | lifecycle_stop, omitting d1 lifecycle_start/reboot_hard mount:*
children. Correct these actual kinds in d2 for BOTH managed shares and ordinary
BDM mounts. This is a required parent-d integration correction, not a runtime
qualification waiver or unrelated predecessor audit. Full original-parent
review must explicitly see it. No separate whole-d third review is needed.

All ordinary mount effects and current/pending publication must take the same
host mount gate used by Session.native and restore_mounts; new phase spelling
must not evade the existing mount:* gate. Persist exact intent before effect.
Restore all DISPATCHED/UNKNOWN children regardless of healthy/absent current
mount or parent terminal guesses. Restore only actual current confirmed users,
not every historical reference. Snapshot/restore validation must distinguish
both exact schemas and apply the current per-resource ordering/host binding.
No new authority is minted by restoration, no native mount/umount during restore,
and no unknown cleared by kernel snapshot, refcount, timeout or process restart.

Required focused RED/GREEN: actual managed d1 mount child excluded by current
query; ordinary mounted-BDM current ref; UNKNOWN ordinary mount -> actual DB
snapshot -> fresh manager restore -> another instance same resource refused,
even if mountinfo now looks healthy; wrong host/old CI/mismatched intent schema;
ordinary and ShareMapping users coexist without identity collision. Preserve
original share tests with targeted changed-interface selectors, no whole suite.
Use actual source/OVO/conductor path where applicable; no fake successful restore
that bypasses the query. Record this new post-d1-review finding in final d2 report.

## Root replicated NVMe / MD restore disposition — 2026-11-16

Root read installed NVMeOFConnProps replica format and MD helpers1279-1484.
APPROVED same-owner existing array retention and single owned reassembly of an
existing array from exact observed member metadata. Preserve separate Cinder
volume ID, per-target namespace ID and actual MD UUID/member/role/layout bindings.
Freshly validate actual kernel array membership and references; an alias path,
mdstat substring, failed mdadm --examine, or lack of an existing /dev/md name
does not prove the volume is new or safe to initialize.

No speculative fresh MD creation is required or authorized by this local
restore path. The old create_raid uses --assume-clean and can initialize member
metadata; connection_info listing replicas alone does not authorize recreating
unknown/lost array metadata over existing volume contents. A genuinely new
initial provisioning operation would need its own authoritative create intent
and data/ownership prerequisites. Do not manufacture that from ordinary start/
HARD or downgrade this case to a successful retained/assembled outcome. State
the explicit missing-provenance refusal; this is distinct from rejecting the
NVMe replicated backend or healthy/degraded existing resources wholesale.

For restore, preserve confirmed current arrays rather than stopping them to
force an alias. If the same proven array is found at a new path, use finite CI
rebind. If existing member metadata can safely authorize reassembly, seal the
exact UUID/roles/format/count/current member identities and current exclusion;
send one actual assemble, without --force/create/member-replacement guesses.
Known conflicting/incomplete evidence refuses before effects. Late/lost result
retains ownership/transport/member references and cannot trigger retry, stop,
remove, new create or success from path appearance. Do not use installed
stop_and_assemble loop or suppressed run_mdadm errors as proof.

The optional nvmeof_agent absence in the cached install is only environment
evidence. Do not silently start or omit a present host background agent during
preflight, or claim general installed-helper compatibility from its absence.
Keep runtime/agent installation qualification explicit and raise a concrete
needed agent effect if reached. Current single-namespace reconnect continues
in parallel with this representation decision, under the same source author.

## Root ordinary XML comparison direction — 2026-11-16

No previously accepted complete ordinary comparator exists. Do not reuse managed
lun_topology snapshot as an ordinary device filter. APPROVED direction: a finite
ordinary XML normalization/realization contract (a focused ordinary_xml.py is
allowed), with the exact field rules written to task-5e1d2-work.md before replacing
the current strict comparison. Continue storage meanwhile; root will resolve any
specific grammar ambiguity from that concrete list, not an open-ended parser.

Seal actual requested hardware/backend fields, original preserved addresses,
generated-default derivation and current host/emulator/canonical-machine/CPU
capabilities before effects. Use existing driver _get_guest_cpu_config/model
builder and actual fresh Host._get_domain_capabilities/getDomainCapabilities
seam for the selected tuple; a generic cached host CPU description is not the
hypervisor CPU expansion contract. Do not globally alter legacy CPU selection.

Allowed comparison differences must be explicit: root runtime ID; non-user
generated aliases with proper device correlation; exact enumerated generated
attributes; and controller/address additions derived from the sealed machine
and requested devices. Preserve every explicit alias (including ua-*), address,
backend source/auth/encryption, firmware/NVRAM, boot order, disks, interfaces,
hostdev/PMEM/TPM semantics and explicit CPU feature policy. Do not drop all alias,
address, CPU, seclabel or unknown elements. No generic requested-subset-of-actual
check or arbitrary extra devices. For existing sources, preserve original
disk/controller addresses; apply explicit original fields consistently. Unknown
semantic differences must fail closed, with realistic positive native-shaped
fixtures to avoid passing only exact fake XML.

Host-model expansion must derive from selected domain capabilities and preserve
explicit feature overrides/topology/NUMA/maxphysaddr; arbitrary CPU superset or
"host supports it" is insufficient. Keep full confirmed native inactive XML and
independent live/config observations for final proof, without retroactively
accepting unplanned fields merely because define succeeded. Defaults that cannot
be determined safely before effects need a concrete qualification decision.

Primary documentation consulted by root (16Nov2026; current documentation does
not prove the pinned installed runtime):
- https://libvirt.org/formatdomain.html#cpu-model-and-topology : host-model uses
  the domain-capability CPU definition at startup, with explicit feature
  overrides; user device aliases use ua-* and must remain unique.
- https://libvirt.org/formatdomaincaps.html#cpu-configuration : domain CPU
  capabilities account for emulator/machine specifics; fallback=forbid describes
  an exact host-model definition, while fallback=allow can differ. Model-implied
  features can be requested in expanded form. Omitted capability blocks are not
  positive support evidence.

## Root ordinary SCSI identity boundary — 2026-11-16

APPROVED distinct ordinary SCSI observation. Reuse concrete target/LUN/sysfs/
parent/slave binding machinery only where it applies; retain a nonempty actual
SCSI identifier without imposing the managed new-LUN NAA/EUI grammar. Preserve
ordinary backend shapes actually supplied by the captured connector, including
qualified partition/device-map layering; prove their parent/offset/size/slaves
and current transport relationship rather than accepting an arbitrary path or
generic dm device. Crypto identity is a separate exact mapping/raw-slave proof.

Managed whole-LUN inspect_device eligibility stays STRICT and unchanged for new
LUNs and managed restoration. Existing ordinary source identity, when available,
must stay bound across path changes. Missing transport still requires protected
Cinder attachment/connector/CI provenance and exact typed discovered target.
Do not invent an old WWID for absent legacy ordinary resources, or treat the new
identifier string alone as Cinder volume identity. Document the actual available
before-image and authority in the phase matrix.

Use selected owned FC/iSCSI adapters for needed connection only when their scope
matches; no generic _connect_volume/force-disconnect wrapper. Separate encryptor
effects and finite CI updates. Cover ordinary non-NAA identifier/legitimate shape
positive, changed parent/target/slave negative and managed unchanged whole-device
refusal at the actual shared seam. Do not generalize the inspector silently.

## Root ordinary conversion helper disposition — 2026-11-16

Root read nova/privsep/qemu.py unprivileged_convert_image and
nova/privsep/utils.py supports_direct_io: the existing converter performs a
temporary O_DIRECT file creation/write and unconditional close/unlink probe
before qemu-img; encrypted variants also create/delete secret tempfiles. The
current ordinary image conversion caller passes no encryption. Its test035
stub of supports_direct_io proves no ownership over the hidden probe.

APPROVED smallest safe equivalent for this unencrypted private-stage conversion:
one finite explicit qemu-img convert invocation with sealed input/output formats,
source/output identity and fixed destination cache=writeback. Do not preserve the
incidental dynamic cache-mode probe, and do not mutate the global legacy helper.
The new leaf must have single-attempt execution and retain the existing native
uncertainty contract, input deep inspection and output validation. Account any
needed output flush/fsync explicitly before no-clobber publication. No dynamic
format/options, force-share, unsafe cache, salvage, hidden retry, or cleanup.
This approval does not extend to encrypted conversions or filesystem resize.

Add an actual-path negative assertion that no supports_direct_io probe/legacy
converter is reached, plus the concrete command and UNKNOWN/no-publication
control in the affected selection. Pinned executable/runtime qualification is
still task7 UNRUN. Official qemu-img syntax reference (current documentation,
not installed-runtime proof): https://www.qemu.org/docs/master/tools/qemu-img.html
The -t flag selects the destination cache policy; explicit -f/-O retain format
binding. Existing Nova source documents writeback as its supported non-O_DIRECT
fallback. This decision avoids requiring a new general probe resource protocol.

Source clarification for the existing TRUE filesystem requirement: root read
VFSGuestFS.setup(mount=False) and get_image_fs() (guestfs.py360), which probes
vfs_type("/dev/sda") exactly, not partition or OS discovery. disk.resize2fs
separates e2fsck and resize2fs, skipping the latter after a settled fsck failure.
No partition resizing requirement follows from this legacy repair branch. The
earlier approved private raw-conversion alternative still needs typed actual FS
applicability, separately owned fsck/resize and exact output-format restoration;
this note is source scope, not evidence that the TRUE branch is implemented.

## Root guest cache-mode preflight disposition — 2026-11-16

063 exposed a separate actual preflight write: project_disk lazily accesses
driver.disk_cachemode, which probes supports_direct_io before sealing a plan.
Root read driver.py675-745 and conf/libvirt.py644+. The fixed writeback converter
decision above does NOT authorize a new default for running guest disks. Source
explicitly ties default none to migration correctness; do not silently change
ordinary guest cache mode merely because a restarted compute has no cached value.

Preserve explicit per-type policy, backend-provided defaults, shareable=none,
and the existing already-cached driver default. A captured original disk cache
default may be retained only for the exact same protected resource and when
current explicit policy does not supersede it. Keep the existing cache/driver_io
relationship: native I/O is not valid with the writeback fallback; existing
_set_cache_mode selects threads. Do not globally change the property or flag-OFF
paths, and do not call the property secretly during pure preparation.

For a genuinely unresolved local-image default, APPROVED a finite deferred
cache/IO slot in the single sealed ordinary template. The allowed none/writeback
choice and any corresponding native/threads adjustment are sealed before effect;
all unrelated hardware stays immutable. Resolve this slot through an owned probe
after complete known hardware preparation and before any destructive original
stop. Do not assemble the whole guest again. No new administrative configuration
or general storage detector is required.

Probe the actual instances filesystem using an exclusive operation-owned inode
under a validated derived root. Bind path, owner, filesystem/root observation and
allowed operation before entry; never overwrite a prior file or follow a symlink.
The actual single open/O_DIRECT aligned write and reached close/unlink need finite
owned effects, without the old helper's broad catches/finally. A settled supported
or exact unsupported result can select its corresponding default. Unknown/unjoined
native work retains owner/stage/descriptor as applicable, with no fallback from
timeout, no retry/cleanup/stop/define. Cleanup of a positively settled probe must
be explicit and cannot clear a prior UNKNOWN. A missing/replaced root or unrelated
permission/I/O failure is not evidence of unsupported O_DIRECT.

Test exact explicit/backend/shareable/cached and original-binding preservation,
actual unresolved-slot resolution with fake native leaves, no preplan probe,
and uncertain probe excluding destructive stop/definition/replay. Record this
separately from image-conversion probe035/063; installed/native and migration
qualification remain later gates. If the finite slot requires changing existing
plan shape, represent that actual contract and its old-peer rejection exactly.

## Root shared cold-cache proposal disposition — 2026-11-16

Root read the entire concrete proposal appended to task-5e1d2-work.md and actual
lun_guest configuration/add_disk/materialization call sites, topology._shape,
guest_plan phase/result/complete validators and current target/local-power gates.
APPROVED narrow shared lifecycle_cache helper and guest_plan v3 correction as
proposed. This closes the actual common source gap exposed by ordinary063; it is
part of d2 parent integration, not an optional runtime qualification or a repeat
of the broad predecessor review. Apply it to actual managed local start/HARD and
startup/resume as well as ordinary preparation. No cached-only readiness ban.

The original plan remains immutable: bind derived cache/IO slot realization to
confirmed probe results and sealed original template, without replacing the
journal plan/digest after effects. Each future intent is derived from those exact
inputs. Distinguish raw captured host cache state from the operation's resolved
default; do not globally mutate _disk_cachemode just to pass config revalidation.
Explicit and backend fields never become deferred slots. Result validators must
reject changing any non-slot field or unconfirmed probe-derived choice.

Proposed exclusive create, single aligned direct write, settled descriptor/mmap
close and inode-bound unlink phases are approved with the previous strict errno,
root/owner binding and UNKNOWN rules. A supported/unsupported classification
requires a positively settled actual call; only exact EINVAL/EOPNOTSUPP/ENOTSUP
from the qualified direct-open/write stage can choose the fallback. Preserve
short-write/error ambiguity, outstanding worker exclusion, and no finally replay.
File descriptors are invocation-local objects, never transferable durable rights.

Managed start/HARD resolves cache before original stop; startup/resume resolves
before disks/native resume. All DB/OVO/conductor/native ordering checks consume
the real v3 contract. D2 is not yet committed/released: current provisional
OVO1.20/service82/RPC6.14 may represent the final atomic new contract, but every
actual target/startup and start admission route must explicitly exclude old
peers before dispatch/admission. Record exact final versions/readiness replies
and controls. Old persisted v2 pending/UNKNOWN plans must stay retained and
cannot be silently upgraded, replayed or discarded by the new parser.

Required focused controls include actual cold managed preparation reaching this
shared seam (not only a helper unit), ordinary unresolved-slot full chain and
UNKNOWN before destructive HARD, existing-source per-disk cache retention,
explicit/backend/shareable preservation, non-slot tamper, phase order and old
peer/persisted-plan refusal. Existing finalparent review original dd627da..final
remains the gate; no separate third review. Do not broaden into a host startup
configuration subsystem or change unrelated legacy paths.

## Root ordinary XML grammar disposition — 2026-11-16

Root read all ten numbered rules and three open questions in work.md before any
comparator replacement. APPROVED ordinary_xml as a finite sealed derivation and
full-document comparator, subject to the following corrections/decisions. No
blanket subset matching, dropping unknown fields, or managed topology parser.

A. Bounded allocation for genuinely unassigned guest addresses is approved.
Seal the exact canonical machine/emulator profile, requested controller graph,
device identities and existing address reservations. Allow only graph-derived
implicit controllers and compatible, unique free addresses for those exact
unassigned devices. Include bus capacity, reserved slots/functions, controller
indices, parent-child/multifunction and device-model compatibility checks. A
legal PCI address alone is insufficient authority for a new device/controller.
Machine-family name alone must not confer unknown-version topology support;
derive the finite supported graph from qualified selected machine/profile rules.
Existing protected disk/controller addresses remain exact, including available
protected before-images when the native domain is absent. No address stripping.

The confirmed define result freezes the complete derived inactive topology.
Subsequent live/config comparison must preserve it. Dynamic launch-only fields
below are a separate finite output, not a new opportunity to allocate addresses.
Positive native-shaped fixtures must cover the actual i440fx/q35 variants this
profile supports and explicit address/graph collision/extra-device negatives.

B. Dynamic graphics/security values require purpose-specific actual observations,
not caller-supplied policy booleans or arbitrary port/MCS wildcards. Keep complete
explicit security/graphics input unchanged. Capture fresh active security models,
selected daemon/config and finite policy/default sources before effects, bound
to the same host/connection/runtime profile and revalidated at native use. The
existing firmware local_file_dac_v1 producer explicitly excludes active SELinux
and AppArmor; do not relabel that producer as proof for those models or weaken
its unchanged access guarantee. A separate narrow ordinary observation may
qualify comparison fields; it does not authorize changing host security policy.

Graphics: preserve listen type/address/socket, TLS/channel policy, auth and any
fixed port. Auto VNC/SPICE ports are allocated at launch; persistent XML may
retain -1/autoport while live XML contains the allocation. Seal finite eligible
port fields/ranges and backend policy before effects, then retain the actual
confirmed live allocation under this run and require stability on reobservation.
Do not require literal port equality with inactive policy XML. Websocket has its
own auto-allocation setting, not an implication of autoport=yes. A generated
listen child/legacy attribute must agree; no widened listen address or TLS
downgrade. No socket bind/probe or new serial allocation permission is implied.

Security: preserve explicit/static labels and path-specific relabel rules. For
dynamic SELinux, bind the actual daemon context range and applicable process/file
base contexts, rather than hardcoding s0/c0..1023 or accepting any svirt_t string.
Validate generated sensitivity/category relationship and process/imagelabel
relationship; actual source-bound native securityLabel/List observation can
confirm the running process label, with run/PID-incarnation checks around the
read. It is not a fencing/settlement proof. AppArmor/DAC likewise need their
actual selected profile/principal relation, not generic regex acceptance.
Dynamic labels/imagelabel are runtime outputs and may be absent in persistent
XML; freeze their confirmed per-run values separately while preserving the
inactive input policy. A lost/unknown launch cannot be certified by a later
matching label or port. Existing authorization/exclusion rules still apply.

C. Explicit requested aliases (especially ua-*) stay exact. Original generated
non-ua aliases are output observations; do not blindly copy them into input as
user aliases. Correlate their finite generator rules with device identities and
keep any explicit/custom QEMU references exact. Device ordering can normalize
only where semantics are order-independent; boot ordering, implicit primary
video, positional memory/devices and alias-index derivation need preservation or
an explicit semantic key. Do not use sorting to erase those relationships.

Enumerated defaults in the proposal are allowed only with actual source/doc
derivation for the qualified profile and realistic positive fixtures. In
particular, readonly alone does not generally authorize snapshot=no, empty
backingStore must genuinely be empty, and source index may normalize only when
generated/non-semantic for this finite source graph. Explicit values are exact.
CPU selected-domaincaps expansion direction is approved; installed Python symbol
presence is interface evidence, not a runtime hypervisor result. Seal requested
overrides and the actual selected expansion; no arbitrary feature superset.

Root consulted primary references (source evidence, not installed-runtime proof):
- https://libvirt.org/formatdomain.html#graphical-framebuffers
- https://libvirt.org/formatdomain.html#security-label
- https://libvirt.org/formatcaps.html
- https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_driver.c
  qemuDomainGetSecurityLabel/List5216-5300 reads process labels and documents the
  PID-reuse race, so the existing invocation/run binding remains necessary.
- https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/security/security_selinux.c
  MCSGetProcessRange395-488, GenLabel775-895, GetProcessLabel1151+ provide the
  concrete range/base-context/actual-process seams. No native calls were made.

Implement the finite comparator and actual narrow producers, with positive and
tamper controls. Missing producer/code is a source gap, not a runtime waiver;
actual deployed-profile testing remains task7 UNRUN. Do not attempt configuration
changes or broad SELinux policy management. If a specific observation cannot be
obtained by this installed source path, report that concrete seam and existing
profile restriction rather than inventing a ready flag or blanket ordinary ban.

## Root TRUE-filesystem concrete pipeline disposition — 2026-11-16

APPROVED the concrete private RAW equivalent proposed after cache076:
owned container resize -> exclusive RAW conversion if needed -> whole-file ext
probe -> separate fsck -> separate resize -> exact original-format conversion
if needed -> validated no-clobber publication. An already RAW private stage
needs no redundant conversion. Preserve all staged identity/format/virtual-size
bindings; no mounts, partition growth or GuestFS lifecycle is required here.

The exact two-argument command `e2label <owned-raw-stage>` (no new-label argument)
is an acceptable read-only positive applicability probe matching Nova's existing
RAW branch. A returned label string alone is not identity: bind the same private
inode and require a settled successful command. Do not label every nonzero
e2label exit as a proved unsupported filesystem: permission, short read, I/O or
path replacement can produce failure too. Use actual bounded file/superblock
evidence or qualified error classification for a definite non-ext skip; otherwise
retain the failed stage/operation. No timeout/transport exception is a settled
negative. Do not infer runtime binary behavior from this approval.

Preserve legacy fsck/resize sequencing with explicit typed outcomes and pinned
argument grammar (the existing unprivileged_e2fsck accepts exits0,1,2). A definite
nonaccepted fsck exit skips resize per the existing best-effort branch and must
be reported as such, never as completed filesystem growth. A lost/unjoined fsck
or resize result holds ownership and all private stages without conversion back,
publication, retry or cleanup. No command may target the original guest image,
published shared backing, block device or any path outside these owned stages.

Required focused coverage: RAW and QCOW2 whole-file ext positive, actual non-ext
skip, non-filesystem probe I/O failure, settled fsck skip, UNKNOWN fsck/resize/
format restoration, and original-format/size binding at publication. The FALSE
branch remains distinct. Primary source/manual consulted by root:
https://raw.githubusercontent.com/tytso/e2fsprogs/v1.47.0/misc/e2label.c
and https://man7.org/linux/man-pages/man8/e2label.8.html
No native utility was executed; actual installed executable/profile remains a
qualification requirement, including implementations routed through tune2fs.

Root confirmed proposed bounded primary-superblock witness in upstream
e2fsprogs v1.47.0. APPROVED same-private-inode complete pread of1024bytes at
offset1024 and little-endian ext magic at+56, with normal pre/post identity and
short-read/I/O refusal. An absent primary magic after settled e2label failure
means no applicable primary ext superblock for this legacy probe, not proof that
no damaged ext filesystem or backup superblock exists. Present magic plus probe
failure remains a failure, not a non-ext skip. No backup search/repair is added.

Actual source chain: misc/Makefile.in527-528 links e2label to tune2fs;
misc/tune2fs.c1786-1808 selects read-only/SUPER_ONLY for two arguments, and
3055-3056 calls ext2fs_open2 with superblock0/blocksize0. lib/ext2fs/openfs.c190-245
selects the primary block and rejects wrong magic; this path does not retry an
alternate superblock. Tune2fs's earlier mounted-filesystem label ioctl is not
applicable authority for these exclusive unmounted private regular stages.
The e2label path parser interprets '?' as IO options: require literal absolute
derived stage paths without '?' and without LABEL/UUID/device indirection.
Additional primary references, read by root without executing utilities:
https://raw.githubusercontent.com/tytso/e2fsprogs/v1.47.0/misc/tune2fs.c
https://raw.githubusercontent.com/tytso/e2fsprogs/v1.47.0/lib/ext2fs/openfs.c
https://raw.githubusercontent.com/tytso/e2fsprogs/v1.47.0/misc/Makefile.in

## Root ordinary DM segment observation disposition — 2026-11-16

Root inspected existing privsep.lun_hotplug._dm_target_type and primary Linux6.8
dm-crypt/uapi source. TABLE emits a crypt key/keyring token before IV/device/data
offset; SECURE_DATA wipes buffers, it does not suppress that token. IMA output
does not provide the needed backing-device offset. A name/UUID/sysfs slave alone
cannot establish a crypt or linear segment's actual mapping.

APPROVED a distinct ordinary bounded privileged active-table reader with strict
redaction BEFORE any payload bytes/string copy. Managed helper/whole-LUN
eligibility stays unchanged. Use only protected connected-device identity, a
fixed bounded mutable buffer, active TABLE/NOFLUSH and qualified SECURE_DATA;
no inactive table, flush, suspend, reload, message, create or repair operation.
Validate actual returned mapping UUID/dev/version/flags/segment framing, bounds
and permitted target types. Exceeding the fixed bounds is refusal, not resize
or a second table request. Current identity/table change must invalidate proof.

Two-pass processing is required: first parse nonsensitive header/target framing
and locate sensitive token spans by bounded mutable-byte indexing, without
decoding, bytes(buffer), split, slices creating payload copies, formatting or
logging. Scrub EVERY crypt key/keyring token in place before a second pass can
copy/parse permitted nonsecret parameters. Unknown/malformed target framing
cannot fall through to generic payload formatting; wipe the entire buffer and
raise a fixed safe error. Always wipe the full mutable buffer on success and
every exception path before it leaves the helper. Do not claim complete process
memory zeroization beyond this actual controlled buffer/copy discipline.

Only typed target/range/device/offset/cipher-policy data may cross privsep/RPC or
enter the durable journal. No key, keyring description, raw table, hex dump or
raw exception payload may escape. Keep exact syscall ABI/runtime qualification
and do not treat SECURE_DATA as sufficient to protect Python immutable copies.
Use synthetic canaries only in tests; cover success, malformed/truncated output,
multiple segments, exception and target-change paths, buffer wipe and absence
of the canary in returned errors/results/logs. Preserve segment range/raw-slave
proof and actual sysfs/transport binding in consumer tests.

Root also inspected cryptsetup2.7 source as a possible keyless alternative:
status prints offset/device but initializes from mapping/header; its full lower
path was not qualified here. Public crypt_get_active_device returns only a
minimum offset across segments, not a complete segment graph, and its source
requires a non-NULL context despite the header note. Do not assume either is a
drop-in qualified observer or add a broad ctypes dependency for this task.
The finite dedicated reader above is released; no native query was executed.

Primary source references (not installed-runtime evidence):
https://raw.githubusercontent.com/torvalds/linux/v6.8/include/uapi/linux/dm-ioctl.h
https://raw.githubusercontent.com/torvalds/linux/v6.8/drivers/md/dm-crypt.c
https://raw.githubusercontent.com/mbroz/cryptsetup/v2.7.0/src/cryptsetup.c
https://raw.githubusercontent.com/mbroz/cryptsetup/v2.7.0/lib/libcryptsetup.h
https://raw.githubusercontent.com/mbroz/cryptsetup/v2.7.0/lib/setup.c

## Root DM ABI disposition — 2026-11-16, after089

Use requested ABI 4.45.0, not 4.48.0, for this finite ordinary reader.
Root checked Linux v5.14 uapi: major4/minor45 and required TABLE/NOFLUSH/
SECURE_DATA flags are present. The v5.14 implementation has the same
first-spec-relative returned next offsets and unpadded final data_size;
validate_params clears SECURE_DATA before response. check_version rejects a
major mismatch or a requested minor above the kernel minor and returns the
kernel version. Accept compatible returned major4/minor>=45 with the existing
strict framing/flag/target checks; do not require returned minor equality or
SECURE_DATA echo. No version downgrade/retry after table-query failure.

This is a source-backed request floor, not a claim of qualification for every
kernel/vendor backport. No earlier-kernel support is claimed here and no broader
kernel archaeology is required. Actual deployed kernel/architecture/privsep ABI
and dm target semantics remain task7 UNRUN. Add synthetic floor/newer response
and incompatible/too-old refusal controls to covering selection. Keep all prior
redaction, one-query, buffer bounds and identity requirements unchanged.

Primary sources read by root; no actual ioctl/native query:
https://raw.githubusercontent.com/torvalds/linux/v5.14/include/uapi/linux/dm-ioctl.h
https://raw.githubusercontent.com/torvalds/linux/v5.14/drivers/md/dm-ioctl.c
https://raw.githubusercontent.com/torvalds/linux/v5.14/drivers/md/dm-crypt.c
Crypt TABLE there likewise exposes a key token and backing offset; the same
mandatory two-pass scrub applies. Source compatibility is not hardware proof.

### Root concrete crypto integration observations — 2026-11-16

Actual installed os_brick.encryptors.get_encryption_metadata calls Cinder for
CI data.encrypted=True. Capture/revalidate these inputs outside SQL and unsettled
native workers; binding them in a local crypto phase does not make that network
call native. Exercise the actual getter with a fake Cinder leaf in focused tests.
Actual host.find_secret returns implicit None after non-NO_SECRET libvirtError;
this is not sufficient absence authority for creation. Use an ordinary narrow
strict lookup preserving unexpected errors, without changing unrelated legacy
semantics. host.create_secret combines secretDefineXML and setValue; journal and
settle these separately with exact presealed UUID/usage/XML. Neither uncertain
definition nor value setting permits automatic redefine, delete or replay.
The installed LUKS attach helper also combines open, failure-triggered format,
second open and forced symlink publication; it cannot be used as an opaque
restore phase. Any format needs the previously required actual protected input
and header/provisioning authority, never a failed CLI probe alone. These are
concrete applications of existing finite-effect/external-peer rules, not native
qualification. Root read the local actual bodies; no helper was executed.

## Root local-image scope refinement from actual start/HARD chain — 2026-11-16

Root traced driver._hard_reboot4501 -> _get_guest_xml ->
_get_instance_disk_info_from_config12586 -> _create_images_and_backing12414,
and _get_guest_disk_config6383 plus imagebackend.Rbd900+. The disk-info producer
skips network source disks; local RBD is represented as a network source by
Rbd.libvirt_info. Therefore this start/HARD chain does not generically invoke
Rbd.create_image/import_image/resize or all spawn-only Image.cache branches.
The work-matrix phrase 'local RBD image create/repair' must not create new
provisioning semantics unsupported by the actual requested lifecycle.

Preserve actual RBD projection, existing-image identity/availability, monitors,
authentication, cache/discard/boot policy and local config-drive fallback, plus
reached kernel/ramdisk behavior. An absent unrecoverable RBD object may remain a
real existing start failure; no success is claimed and no generic image-create
side effect is required solely to eliminate that error. Prove the actual named
chain in the report and tests. This is a scope correction, not permission to
leave an actually supported ordinary repair as an interim blanket hold.

Apply the same reached-body analysis to LVM/encrypted ephemeral/local file
resources. Entire Image.create_image implementations are not automatically in
scope merely because those classes exist. Keep actual start/HARD behavior and
safe equivalents in the existing A-D disposition, with explicit retained versus
needed resource evidence. Local LVM still requires ordinary block projection and
exact existing-resource identity (not the managed-only fallback); meaningful
actual supported repair paths remain mandatory. Do not add spawn/rebuild work
here before the planned later lifecycle tasks.

## Root disposition after interim189 handoff — 2026-11-16

Root read the COMPLETE interim NEEDS_CONTEXT report, native-new proposal,
cache179–185 proposal and actual Neutron wrapper/save, local_power._locked,
serial allocator, PMEM cleanup and libvirt secret driver sources. D2 is still
incomplete; none of 001–189 is frozen acceptance. Resume the same sole writer.

### Native new LUKS secret — APPROVED

Proceed with operation-bound sealed UUID/volume usage/exact Secret XML and the
finite encryption field in the single prepared frontend. Capture/revalidate
actual Cinder encryption/key identity and obtain key material in owner context
outside SQL/unsettled native workers, before destructive stop when prerequisites
are already available. Never persist/log passphrase, secret value or value hash.
Keep key lifetime tied to this attempt's joined worker; UNKNOWN never authorizes
key reconstruction, another define/setValue, cleanup or secret adoption.

Separate typed header observation, one secretDefineXML and one setValue. Seal
absence evidence via strict UUID AND usage lookups; unexpected errors are not
absence. Use a fresh operation-derived UUID, not a generic volume-only UUID that
could target another writer's secret. Before setValue confirm the exact returned
UUID/usage/XML from the successful define and current lookup. A colliding existing
usage/UUID is refusal, not permission to redefine or set its value. A lost define
response never permits setValue. Define alone is not a usable secret result.
Only the named encryption resource field may change in the sealed frontend; the
original explicit secret field and the permitted replacement must remain
accounted. No entire guest reassembly or secretGetValue for journal proof.

A block-device header producer must distinguish actual LUKS1 magic/version and
its required public format/range fields on the exact current raw resource.
Existing probe_luks_header_regions only recognizes LUKS/SKUL prefix and cannot
alone claim a valid LUKS1 header. Do not export raw header/keyslot digest or key
material. Network backend's actual no-device_path branch remains an explicit
legacy skip; it is not block header evidence. Missing/invalid existing block
header is refusal here, not restore-time format. External missing-map restore is
separate header-bound one-open and exact owned symlink publication; no opaque
open/isLuks/format/retry/force-ln chain. Cover UNKNOWN define/value/open separately,
strict lookup failures, collisions and no secret leakage using synthetic keys.

Root read libvirt v10 secret_driver.c secretDefineXML/secretSetValue (distinct
native effects) and the virSecretObjListAdd source via primary-source extraction:
https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/secret/secret_driver.c
https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/conf/virsecretobj.c
Existing-UUID definition can update a secret; do not model define as an atomic
create-only API. Installed daemon/race qualification stays task7 UNRUN.

### Finite ordinary network-cache writer — APPROVED

Proceed with the proposed invocation-local copied Neutron API and purpose-specific
ordinary cache scope at the existing save seam. Use a distinct finite action,
not a general network mutation grant: exact owner/revision/serving-cell and all
existing before-image checks, topologyNone ordinary start/HARD only, before plan
seal or any native phase. Atomically update only InstanceInfoCache.network_info
(and normal cache row metadata required by that fixed operation), its explicit
receipt and exactly the affected protected cache field(s). Return the confirmed
representation for the one guest assembly; do not recapture unrelated rows or
relax _locked equality. If the cache row was absent, creation must be explicit
from that captured absence and still atomically bound to the same instance.

External Neutron model reads remain outside SQL/native. Duplicate same action
must not produce a new revision/write; changed duplicate, owner/cell/revision
change, stale/late save, or later foreign cache mutation cannot acquire authority.
Preserve ordinary legacy callers when no scope is installed. Actual wrapper/OVO/
conductor/SQL positive and original185 failure reproduction plus those negative
controls are required; do not leave a fake cache writer in the evidence path.
This is a finite new wire action: include actual service/RPC/OVO readiness and
all validators in the final contract inventory, with old-peer rejection coverage.

### Serial allocation — APPROVED common owned correction

Use one finite helper for owned managed and ordinary lifecycle callers, preserving
legacy unscoped serial behavior. Bind the existing serial lock, sealed host/range,
process incarnation and actual ALLOCATED_PORTS; preserve known released original
endpoints only after settled OFF. Only exact EADDRINUSE from the actual bind is a
settled busy candidate that permits proceeding through the finite range. Any
other error/unknown or unjoined socket operation retains ownership and must not
be turned into busy, retry, success, release or fallback.

Account socket creation/bind/close and in-memory reservation with the native
uncertainty model. Avoid unconditional finally cleanup across unknown bind/close.
A successful availability probe must settle close before recording allocation;
this remains a Nova in-process reservation, not an exclusive OS listener until
QEMU starts. State that practical boundary without inventing socket ownership.
Use synthetic sockets only. Cover actual shared managed consumer as well as
ordinary positive, EADDRINUSE progression, unexpected error, unknown bind/close,
incarnation/reservation drift and no cleanup/retry. This closes a shared source
seam and belongs in full-parent review; do not silently alter old pending grants.

### PMEM safe equivalent — RETAIN CONTENT

For BOTH ordinary start and HARD, retain the same VM's existing PMEM contents.
Root chooses this explicit safe equivalent to legacy power_on->_hard_reboot->
_cleanup->_cleanup_vpmems unconditional zero. Do not reproduce daxio -z here.
This follows earlier B's persistent-state retention rule, not an assertion that
legacy Nova already retains contents. Document this behavior difference clearly.

Require captured protected allocation plus fresh exact namespace UUID/DAX device
identity, capacity/offset/mapping and same-instance resource relationship before
use, and revalidate at defined lifecycle boundaries. Missing/reassigned/changed
namespace cannot be adopted by path or node name. No namespace creation/reset,
zeroing or ownership transfer is granted by retention. Any actual required
same-owner reinitialization must be separated from destructive data clearing.
Tests assert no daxio zero/cleanup and preserve contents/identity across explicit
start/HARD; tampered namespace/foreign allocation must refuse before effects.
Delete/deallocate/transfer semantics remain later lifecycle tasks, not waived.

Pending separate root follow-ups: typed runtime mount ref/removal compatibility,
exact multipath selector source grammar, and CPU match/default-model derivation.
Do not block these approved four rows on those independent questions.

## Root recovered primary sources: multipath selectors and CPU match — 2026-11-16

Fetched exact Linux v5.14 primary source using the configured Tavily extraction
connector after web cache misses. The filenames are dm-ps-round-robin.c,
dm-ps-queue-length.c and dm-ps-service-time.c; non-ps URLs are actual404s.
Read selector status bodies, table_args declarations and add_path validators.

TABLE grammar: each of these selectors emits a zero group-argument count when
called with path=NULL. Round-robin and queue-length each declare table_args=1
and emit one per-path repeat_count. Service-time declares table_args=2 and emits
repeat_count followed by relative_throughput. Its maximum throughput is100;
zero is allowed. All three v5.14 add_path bodies clamp repeat_count>1 to1;
no rejection of zero was established by those bodies. Do not mistake INFO queue
length/in-flight state for TABLE fields. Preserve strict numeric bounds and
actual original table values, no speculative normalization of returned fields.

These source facts release the previously blocked finite parser for these exact
selectors alongside your already-read dm-mpath framing. Other selector names or
unknown feature/handler grammars still require actual source evidence. Fixed
buffer/key scrub bounds and complete sysfs/slave/transport/offset proof remain.
No flush, reload, retry or multipath policy repair is authorized. Add source-
shaped positive/negative selector count/range fixtures and actual ordinary graph
consumer coverage; actual kernel/daemon/SAN remains task7 UNRUN.

Primary references:
https://raw.githubusercontent.com/torvalds/linux/v5.14/drivers/md/dm-ps-round-robin.c
https://raw.githubusercontent.com/torvalds/linux/v5.14/drivers/md/dm-ps-queue-length.c
https://raw.githubusercontent.com/torvalds/linux/v5.14/drivers/md/dm-ps-service-time.c

CPU match source recovered from libvirt v10.0.0 cpu_conf.c via same connector.
virCPUDefParseXML parses match for guest CPUs; absent mode defaults to custom.
virCPUDefFormat emits the match attribute only for custom mode, and guest CPU
mode/check attributes are omitted for custom without a model (topology/cache-
only definition). Thus Nova-generated match=exact may be absent in host-model/
pass-through output under this qualified finite rule. This permits that precise
nonsemantic omission, not arbitrary explicit match substitution, dropping of
features, custom-model matching changes, or a guessed default CPU model.
Source:
https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/conf/cpu_conf.c

Complete selected CPU model/feature proof and all explicit topology/NUMA/cache/
maxphysaddr inputs remain required. Root is separately checking the QEMU-specific
no-model default producer; do not infer its model from this generic formatter.

## Root typed runtime mount references/removal disposition — 2026-11-16

Root read actual _MountPoint, host XML inventory, restore_owned/lifecycle,
_mount_owned/_umount_owned, ordinary_storage NFS retention/mount, fs.connect/
disconnect and DB startup.mount_references/current-BDM filter. APPROVED separate
typed durable runtime references, keyed by kind + protected mapping/BDM UUID +
instance UUID, with exact name/export/mountpoint/host identity as payload.
The raw filename/share_id pair is never the durable consumer key. Keep legacy
observations distinct; do not merge share and BDM references merely because
instance and raw name match. Runtime restoration must preserve the DB schema's
same distinction and current-reference versus historical-receipt rules.

Every in-use/unmount decision counts all remaining typed and legacy consumers.
Owned removal consumes only the exact typed reference admitted by that scope;
verify source/ref binding and actual mount identity under the same resource gate.
UNKNOWN retains that reference AND pending exclusion. Share removal cannot erase
a same-name BDM reference, including another mapping on the same VM. All startup
DISPATCHED/UNKNOWN children remain retained even if mountinfo looks healthy.

Host XML inventory can produce a legacy observation for an already typed BDM.
Do not blindly double-count forever or remove it by raw-name guess: associate
that observation with the typed consumer only after exact current protected BDM/
CI and observed guest disk/source correlation. A raw observation that cannot be
uniquely correlated stays an additional unknown user; never erase another use.
Record this association separately from typed ownership so removing a typed
consumer can remove only its own correlated observation. Any simple dedup must
show the actual correlation, not path existence or raw-name equality alone.

For compatibility, keep the existing unscoped API behavior on mounts containing
only legacy references. When typed durable refs are present, an unscoped raw-name
removal must not consume them, clear pending exclusion, or unmount beneath them.
Refuse an ambiguous attempted owned removal before mutating reference sets; do
not silently report that its durable reference was released. When a real owned
storage/lifecycle scope exists, pass the exact current protected BDM/mapping
identity through the mounted-filesystem seam and use the finite typed operation.
No caller-supplied identity/force flag or generic legacy disconnect confers that
removal authority. Include the actual scoped disconnect consumer, not only a
unit helper that nobody calls. If the already released owned ordinary storage
consumer cannot carry that narrow contract, report the concrete seam promptly.

A temporary refusal protects pending work but is not final compatibility for
normal supported detach/delete after an ordinary start. Track actual later
lifecycle consumer updates explicitly; no overall-completion waiver. Do not
expand d2 into a general filesystem ownership database. Keep schema/version and
source inventory finite, with existing shared managed stop/start controls.
Required positives: same-export/same-instance share_id=BDM filename coexistence,
remove either exact consumer while other remains, final exact consumer removal,
restart restore and current-BDM filtering. Negatives: forged kind/id/CI, legacy
ambiguity, foreign/unknown user, and UNKNOWN mount/unmount with no second send.
No native mount/unmount is executed in local tests.

## Root no-model CPU source and concrete derivation paths — 2026-11-16

Root read libvirt10 qemu_domain.c qemuDomainDefSetDefaultCPU4319–4381:
no selected model is filled from virQEMUCapsGetMachineDefaultCPU for exact machine
and virtType. On x86, host selects host-passthrough; named default becomes custom
with check=none, match=exact, fallback=forbid. qemu_capabilities.c2200+ resolves
machine.defaultCPU QOM type through that accelerator's CPU definitions to a model
name. A supported-model list alone does not identify this machine default; do not
hardcode qemu64 or infer from a machine prefix. Later QEMU observation can disable
unavailable default features; never accept arbitrary extra/missing feature sets.

For an existing VM, APPROVED preserving the protected original inactive canonical
CPU as explicit same-owner ABI retention when exact emulator/machine/arch/virt
selection and current capabilities/feature proof match. This changes only the
previously unspecified CPU choice in the one sealed template. Preserve all
explicit requested topology/NUMA/cache/maxphysaddr and refuse contradictions.
Do not reuse that CPU for a changed selected tuple or a foreign/replacement run.

For absent source or still unresolved CPU, an actual default producer is required.
A bounded CPU-only domainXMLToNative query is a plausible public-API route, but
qualify the exact reached path before using it as a pure producer: libvirt10
qemu_driver.c5747–5801 parses an unregistered transient object, calls the PRETEND
prepare path and returns a command string; it does not itself execute that string.
qemu_process.c PRETEND skips ID allocation/start hooks/security-label generation,
but its prepare path still calls storage/hostdev/external-device preparation.
Therefore do not submit the real resource-rich VM XML as an opaque read-only
probe. A minimal synthetic definition with only exact selected CPU/OS/emulator
inputs, no disks/NICs/hostdev/graphics/secrets/firmware/external devices, needs its
remaining selected call graph checked, and only typed CPU derivation may escape.
Never execute, log or journal returned command text or take unknown output as a
ready flag. Present that finite producer or another concrete source-bound method
if needed; native qualification remains UNRUN, not a missing-code waiver.

Primary references read by root:
https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_domain.c
https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_capabilities.c
https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_driver.c
https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_process.c

Native-new integration follow-up: separate secretDefineXML publishes the volume
usage before setValue settles. Ordinary multiattach permits a second same-host
VM to observe it. Existing-secret retention must not adopt an unfinished producer
(DISPATCHED/UNKNOWN definition or unconfirmed value) as a ready legacy secret.
Operation-derived UUID/no-overwrite is necessary but insufficient for this gap.
Bind a finite host+volume/secret pending-producer check/gate to actual durable
intents, outside native workers, and preserve it across startup. Do not infer
readiness from existence, local timeout or etcd expiry. Keep initialized legacy
secret retention's no-key/no-metadata behavior. Cover two VM owners and lost
define/value responses. Present the concrete mechanism if it needs a new shared
wire seam; this is shared-resource correctness, not a general secret service.


## Root PMEM initial binding and secret serialization disposition (after206)

PMEM initial binding is RELEASED as forward-sealed retention of the currently
protected same-instance Resource assignment, not proof of historical namespace
identity. Resource/LibvirtVPMEMDevice has no historical namespace UUID; do not
invent one or claim Placement carries a namespace UUID (it allocates RC counts;
ResourceTracker chooses the concrete Resource). Require exact protected provider,
resource class, identifier and metadata, matching current host/node/provider
inventory and current same-instance assignment, no contradictory current
assignment/migration ownership. Bind fresh ndctl namespace UUID + DAX char-device
identity/mappings/capacity/alignment/offset to this admitted operation, then
revalidate before consumption. Exact original guest PMEM source correlation is
required where a source definition exists. Same name/path alone is insufficient.
Historical replacement before this first binding cannot be detected from the
legacy fields: disclose that boundary in source report/qualification, do not
pretend retention proves historical data integrity. No namespace create, reset,
zero, transfer, foreign-resource adoption, or destructive cleanup is authorized.
This preserves the released retain-contents behavior for both start and HARD.

Secret producer/consumer publication may use the existing short host Service-row
barrier, in Service -> instance -> topology/journal order. Root verified
device_mutation._row is a plain query, not FOR UPDATE; _start_writer initial
comparison itself does not lock the journal. Barrier must nevertheless precede
_locked, not be added after prepare_start locks. No external/native action
under SQL locks. Exact pending producer query and hooks must cover ordinary
plans, owned startup/resume and local managed starts, and actual generic storage
connect/attach/swap producers where applicable. Runtime host+volume exclusion
spans dispatch/native/confirmation; durable DISPATCHED/UNKNOWN continues exclusion
after process restart. Secret existence is never proof of completed value setting.


Root actual generic storage secret source inventory: db/main/device_mutation.py
dispatch651 is the writer; compute/storage_mutation.py supplies native adapters.
volume_attach flow2 / compute_volume_attach intent arguments are volume_id,
bdm_uuid, attachment_id, bdm_before, baseline (device_mutation_contract263).
volume_attach_legacy / compute_volume_attach_legacy uses same fixed IDs plus
baseline/bdm_before (storage_contract186). These actual attach phases reach
storage_adapters.driver_for_attach -> OwnedHost -> driver._attach_encryptor ->
Host.create_secret (define then setValue); encryption metadata is not a sealed
field of these phase intents. Gate their host+volume conservatively, using the
actual fixed phase/request identity, not an absent encryption flag or generic
kind prefix. Startup/local managed connect also checks pending producers even
with empty encryption because _attach_encryptor finds an existing secret BEFORE
checking encryption metadata. Swap rejects native LUKSv1 metadata in
storage_update._qualify_swap_encryption, but its adapter is identical and the
existing-secret shortcut means exclusion must be proved against actual call path.

Concrete shared removal gap to resolve or source-bound: driver._disconnect_volume
calls _detach_encryptor before _should_disconnect_target; _detach_encryptor
deletes a found volume secret unless destroy_secrets=False. A per-phase producer
gate by itself does not prevent deleting a secret retained by another current
BDM/ordinary plan. Account actual supported same-volume concurrent consumers and
owned detach/swap removal with current protected bindings and unresolved plans,
Service-before-instance ordering and resource gate; no generic legacy behavior
change. If encrypted multiattach is already rejected, cite actual reachable
source boundary and do not invent support. No destructive testing authorized.


## Root supplied Cinder boundary: encrypted multiattach is rejected

Read directly from /Users/dmitry/Desktop/cinder/cinder-pvs.zip without extraction:
create_volume.py490–497 derives multiattach from volume type and rejects it when
encryption_key_id is set (InvalidVolume, encrypted multiattach unsupported).
volume/api.py1939–1942 rejects retype to multiattach+encrypted type. Archive
source is not evidence of deployed runtime enforcement. This concrete source
boundary narrows the previous shared-removal question: do NOT invent support or
a new reference-management architecture for encrypted multiattach. Retain
ordinary unencrypted multiattach behavior; refuse inconsistent crypto/native
secret plus multiattach rather than silently accepting it. Still cover dangling
secret/pending producer from interrupted earlier attach/start or reassignment of
the same volume: existing usage is not initialized-value proof. Exact pending
producer exclusion and owned consumer gate remain required. Report any remaining
removal/source gap precisely with its actual supported reachability.

Source bytes in the supplied ZIP:
- cinder-pvs/cinder/volume/flows/api/create_volume.py: SHA256 8f55478bad806aa0619fa55942c1e006a6766c1b7cb821faf832974c3b84493f
- cinder-pvs/cinder/volume/api.py: SHA256 d5f6bcf2c3c3e18f5ce7c865b6fe8ff6d9a9541194f671acd14711cb1eeefa82


## Root absent-CPU minimal producer release

The bounded CPU-only domainXMLToNative route is RELEASED with exact input,
output and version constraints in task-5e1d2-cpu-producer-source.md. Root read
primary libvirt10 driver/process/domain/extdevice/firmware source; no native
probe performed. Full guest XML is not a permitted query input. Only typed CPU
default evidence may escape; never execute or journal the command string.
Existing protected canonical CPU retention remains preferred when applicable.


## Root secret SQL current-read requirement (after220)

The host Service UPDATE serializes competing publishers but does not refresh a
MySQL/MariaDB REPEATABLE READ snapshot established by earlier plain _row reads
in _start_writer/firmware.writer. The other-VM pending producer query must use
an actual current/locking read after the Service barrier, with consistent lock
order, rather than populate_existing alone. Own-instance CAS cannot detect
another VM's new secret plan. Service -> own Instance/_locked -> bounded host
journal current-read is the intended order provided all competing producer
publication sites are Service-first; inspect finish/confirm lock dependencies
so no reverse Service acquisition is introduced. Query exact kinds/phase shapes
and resource identity, not arbitrary phase prefixes. No peer/native action in
this transaction. SQLite source fixtures do not prove MySQL RR or Galera races;
retain named backend qualification in task7.


## Root concrete secret proposal release (after220)

Read COMPLETE work.md section `Concrete native secret representation / publication
query proposal`. That exact representation, selector inventory, Service/current-
read order and compute gate are RELEASED with preceding constraints and terminal
nuance. Distinct block/file LUKS1 evidence is required; generic magic is not a
version1 proof. No incoming arbitrary UUID or generic create_secret wrapper.

Focused validation must include define-before-value exclusion of another
consumer; lost define prevents setValue; lost value blocks after fresh session;
usage and UUID collisions before define; unrelated volume proceeds; own exact
confirmed define can advance to value; actual generic attach/startup/local pending
rows exclude; stale owner/cell refuse; proved closed/no-effect cancelled plan can
release only without unresolved effects. Real conductor/DB with precise external
libvirt/key leaves; no native commands, secrets in output, or RR/Galera proof from
SQLite. All remains uncommitted candidate d2, not whole-parent acceptance.

Root recovered LUKS1 primary public layout/checks and recorded bounded selective
read guidance in task-5e1d2-luks1-source.md. This supplies header producer source
evidence; no new native cryptsetup call, format or repair is authorized.


Historical exact flow1 compute_volume_attach already DISPATCHED/UNKNOWN remains
a conservative shared-secret exclusion. Today's receiver refusing flow!=2 is
not proof a historical effect never ran. No new flow1 invocation or upgrade;
NOT_SENT/non-native legacy phases do not become producers. Author acknowledged
this distinction after224 and will add exact controls.

Native_new readiness requires BOTH matching confirmed define identity (UUID,
usage/type/XML) and matching confirmed value result. The shared pending selector
reads saved rows without full ordinary plan validation; it cannot treat a value
result with absent/inconsistent define as initialized. Keep this check bounded
to the fixed producer phases rather than broad arbitrary historic intent proof.

QEMU8.2 concrete native LUKS1 public structural rules are now SOURCE-RELEASED
in task-5e1d2-luks1-source.md final section (exact constants, slot bounds,
iterations, cipher/IV/hash parsing, capacity and no-secret-read boundary).
No arbitrary cryptsetup defaults/format/repair or installed support claim.


## Root shared-secret readiness release after233

Root independently read generic preflight/typed wire and found old storage1/2/3,
RPC6.7/Service71 replies do not advertise the newly required secret gate. Updating
Service fixtures in235 is not protocol closure. Root read COMPLETE work.md
`Shared-secret readiness proposal after233` and RELEASES it as written:
volume_secret:1 family on existing qualify RPC, new require_volume_secret_contract
OVO/repository/transport capability, actual target driver/adapter/conductor and
published Service>=82 checks; candidate OVO/MIN1.20+service82 bundle unchanged.

Only hosted attach/legacy/detach and actual swap/combined require this before
begin/BDM/Cinder. Preserve host=None/offloaded, attribute-only, snapshot-only,
network/PVS behavior. If internal preflight boolean defaults true, explicitly
exclude snapshot version3 call sites. Missing old/custom capability method, old
target unknown family, wrong reply or unpublished old Service rejects early.
Current target qualification and host=None controls required; no generic RPC
bump, caller-ready flag, native runtime proof or old-flow upgrade.


### Root native-new key identity and available-header preflight refinement

Root read actual ordinary_secret fetch and local key-manager sources after246.
A non-null returned ManagedObject.id different from the protected requested key
UUID must refuse BEFORE get_encoded or native effects. Cached Barbican derives
ID from returned secret_ref; Vault supplies requested ID. Nova ConfKeyManager.get
checks its fixed UUID but returns a SymmetricKey with id=None; preserve that
actual supported legacy behavior, not a blanket invented non-null requirement.
Never serialize key/value/hash. Fixed safe fetch/setValue exception boundaries
must keep actual UNKNOWN and no-repeat behavior while preventing key-bearing
exception text from reaching manager logs.

For native_new, a typed raw/file resource already available during preparation
must have its public LUKS1 header checked BEFORE destructive HARD stop. Root
approves author's concrete sealed `header_before` representation for those
available resources, public readonly observation plus same-resource validation,
and later owned-header comparison/revalidation. Where connect or mount is truly
needed first, defer with explicit None and validate after the owned resource
producer. Do not pretend an available invalid-header refusal after stop meets
preparation requirements. Add actual HARD invalid-header no-stop control.
Keep separate header/define/value phases and all prior key/UNKNOWN restrictions.


### Root external NoOp/retained-plain and CPU representation release after257

Root read FULL external-crypto proposal. APPROVED metadata-bound built-in NoOp
and exact existing plain DM retention. Preserve actual Nova ordering: existing
volume secret shortcut, native _allow_native_luksv1(provider), then external
get_volume_encryptor. Non-front-end metadata alone does not make provider=luks
an actual Nova NoOp. External selection keeps its exact known aliases and
case-insensitive control_location, seals original metadata and revalidates it
outside SQL/native. No arbitrary third-party provider import. Existing plain
mapping proof supplies observed cipher/key size; compare Cinder fields only
when non-null instead of inventing defaults or refusing every omitted field.
Retain exact protected CI/key reference and typed mapping/raw graph ownership.
Needed external open/header/default/publication representation remains under
root source audit, not released by this paragraph.

Root read FULL concrete no-model CPU representation proposal. APPROVED finite
cpu_default field, exact requested fragment, selected tuple, operation-derived
minimal query identity, source original/query and typed model/properties. Use
the already-released minimal-query grammar/source profile; do not copy complete
guest XML into XMLToNative or persist/execute/log returned argv. Conductor must
recompute the exact one-node projection and reject all non-slot changes; bind
original to protected original source and matching tuple, query to exact tuple
and operation. Preserve requested topology/NUMA/cache/maxphysaddr/feature policy
and applicable explicit attributes; keep earlier source-qualified normalization
of Nova-generated match=exact outside custom mode. A host result is not grounds
for retaining an invalid custom-only match attribute. No CPU policy weakening.
Only one exact -cpu argument and qualified model/property grammar; reject unknown
or duplicate properties. Reobserve selected caps/baseline and query-derived
default before define/launch; source/model/capability drift refuses. No claim
that a particular native build emits this argv shape until task7 qualification.
Cover actual producer→consumer, original retention, injection/unknown/duplicates,
requested overrides and drift. No entire guest reassembly.
## Root external publication and plain next-consumer disposition after269

Root read the complete actual next-consumer trace in work.md and inspected
installed os-brick utils._symlink_name_from_device_path/_device_path_from_symlink,
the owned _EncryptionExecutor, volume_encryptor and _encryption_mapping.

RELEASED: finite CI realization to the existing os-brick encoded custom link,
not directly to the mapper. Derive the exact custom link from the protected raw
connection source; require lossless encode/decode round-trip (literal '+' cannot
silently become '/'), exact directory/name limits and no nested custom encoding.
Use the custom basename once for fixed mapper naming. Preserve existing proved
legacy-name retention separately. On missing-map restart decode only the sealed
custom encoding, rebind raw path to the current backend graph, and use that same
basename. Existing arbitrary mapper/udev aliases are not ownership evidence.

For a direct raw node/udev source never replace that node or udev link. The
derived custom link is an owned resource with exact absent-or-owned observation,
recorded expected target/lstat and explicit publication grant. After a confirmed
open publish only the authorized link to the exact mapper, then realize CI;
do not force-replace an unrelated link. Prefer no redundant pre-open raw-link
creation when the raw path can be passed directly to the owned open leaf. If
the implementation needs that link beforehand it is a separate owned phase,
not hidden inside observation/open. UNKNOWN has no publication/cleanup/replay.
Shared host/volume ownership and exact link identity must cover changes between
observations/publication; classify collision/race as conflict, never adoption.

RELEASED required ordinary plain next-consumer work: finite supported plain
encryptor/removal dispatch and fresh keyless ordinary DM observation so a later
owned detach closes the exact mapping, recovers the original raw source and
disconnects it. Bind to protected ordinary BDM/provider/key reference and current
raw/mapping graph; do not broaden managed-LUN NAA/crypt grammar. Do not route
plain through the old LUKS-only shallow UUID guard. The installed plain remove
argv is allowed only as exact removal under its existing owner/removal grant,
one dispatch and explicit absent confirmation; no status/exit-code guesses.
Existing LUKS and unencrypted branches retain their own qualifications.

Required focused chain: direct raw -> custom link/CI -> confirmed mapper ->
later owned detach with decoded raw path; missing-map next start keeps the same
name; collision/changed raw/wrong mapping/ambiguous encoding refuse; UNKNOWN
open prevents link and CI publication. Test actual consumers with fake native
leaves, not only decoder helpers. Native execution remains UNRUN. Plain native
defaults producer is separately released in external-crypto-source.md.
LUKS2 readonly observer/activation final source disposition is still pending;
do independent released work while root completes that audit.
## Root LUKS2 readonly and needed-open release after269

The concrete source-qualified disposition is now RELEASED in
task-5e1d2-external-crypto-source.md, section 'Root readonly LUKS2 and needed-open
disposition'. Read that complete section before implementation. It covers
readonly metadata observation with auto-repair suppressed, confined typed JSON
projection, restricted software-crypt shape, exact one-shot open flags, plain
default/hash semantics, separate custom-link/CI publication and file-loop limits.
It supersedes earlier 'LUKS2 pending' statements only for those defined profiles.
Required tests include malformed/duplicate/sensitive-output safe-error controls,
unsupported activation shapes, native-default drift, before-HARD available-header
refusal, actual open->link/CI->next-consumer chain and lost-open UNKNOWN with no
publication/retry. No real native execution, installs or deployment.
## Root external next-consumer and mapping identity refinement

The released metadata-bound NoOp start path also needs compatible later owned
detach: truthy known NoOp/non-front-end encryption currently reaches the shared
volume_encryptor LUKS-only guard. Preserve actual initialized native-secret
precedence; otherwise implement the known built-in no-op with no invented crypto
phase/effect or arbitrary provider import. Cover the actual consumer chain.

Fresh crypt mapping confirmation must bind complete generated DM UUID, exact
name, raw source and table, including public LUKS2 UUID from the qualified getter;
plain UUID is derived from type/name. Enforce full no-truncation length. Native
libdevmapper may perform intrinsic cleanup on a failed create; a process error
is never evidence of no effect and authorizes no retry/cleanup. Exact source and
qualification boundary added to external-crypto-source.md.
## Root PMEM current ownership query disposition after272

Root read the proposed non-joined current-read query and current local_power
_ordinary_inputs/_locked/_start_writer/_finish_ordinary source. RELEASED for the
actual PMEM branch: Service barrier before own Instance/journal, exact current
ComputeNode identity, then ascending InstanceExtra id locking projection only
(id, instance_uuid, resources, migration_context), deleted=0 and at least one
resource/migration field non-null, limit65537; over65536 refuses explicitly.
No JOIN/peer Instance FOR UPDATE, no host-only filter that loses destination
migration ownership. Compare provider_uuid+identifier in current ResourceList
and migration old/new_resources; conflicting foreign instance refuses even if
its live/deleted Instance state is uncertain. Do not serialize peer resource
blobs into the receipt/RPC or expose their tenant details in errors.

Use current scalar-column values for parsing and own Resource comparison, not
a previously loaded ORM object's stale resources. A locking query does not
automatically refresh SQLAlchemy identity-map attributes or an earlier RR read.
Own sealed resources must agree with the current own-row projection. Invalid or
unknown protected resource serialization cannot silently count as no conflict.
One defined ComputeNode-before-Extra order must be shared by these PMEM paths;
do not lock one own Extra first and then attempt the sorted whole projection.
All entry wrappers that reach the PMEM current ownership check must acquire the
Service barrier before _locked, including checks/confirmation/terminal paths,
not just current prepare_start/dispatch. No SQL transaction spans native I/O.

This is an intentionally conservative cell-wide Extra-row lock scan only when
PMEM is actually selected; do not add it to ordinary non-PMEM traffic. Record
its bound/contention cost, and keep exact MySQL/MariaDB/Galera current-read,
phantom/conflicting assignment and writer lock-order qualification UNRUN here.
Service participation by every relevant writer remains a real rollout gate;
this query cannot establish that by itself. Add source/unit controls for foreign
current and old/new migration claims, own exact assignment, stale projection,
limit/malformed data and no scan on non-PMEM. Author still qualifies ndctl/sysfs
namespace/mapping/offset schema before adding the native readonly producer.
## Root PMEM readonly producer disposition after274

Root read task-5e1d2-pmem-source.md including recovered pmem/core.c follow-up and
independently inspected primary ndctl v71 util/json.c plus Linux5.14
drivers/dax/{pmem/core.c,bus.c} and nvdimm/pfn_devs.c. RELEASED finite readonly
producer for this qualified retained device-dax profile, subject to the already
released protected Resource/ComputeNode/current-owner binding and exact immutable
plan. Seal both raw namespace UUID and DAX personality UUID; ndctl's devdax uuid
is the latter. ndctl -X supplies no mapping array, so obtain exact ranges from
fresh sysfs mapping children and bind to /sys/dev/char, character node identity,
actual personality parent and namespace association. The kernel registers the
initial mapping after device_add for both qualified bus and legacy class paths;
do not guess parentage from names or silently accept a missing mapping.

Use the documented read-only fields and byte/page units, bounded child inventory,
non-contiguous mapping IDs, ordered logical page coverage and physical range
checks. A difference between personality resource base and namespace base is
the combined start padding + PFN data offset; label it as offset from namespace,
not as a recovered standalone pfn_sb.dataoff value. Correlate exact Resource size/
align/devpath and original XML where present; retain content without DAX reads,
mmap, zero, reset, reconfigure, bind/unbind or namespace mutation. Static PMEM
personality linkage is required; unsupported dynamic/reconfigured device-dax
profiles need separate qualification rather than an inferred equivalent.

Observe fresh snapshots and all identities before/after, before HARD stop and
before define/launch; missing/changed/ambiguous UUID, parent, range, capacity or
owner refuses. Two-snapshot stability is not exclusion of an unrelated native
administrator; deployed writer/profile qualification remains explicit. First
binding is forward-only for legacy Resource metadata; no historical UUID claim.
Native ndctl/sysfs/DAX and MariaDB/Galera proof remain UNRUN in this workspace.
## Root bounded crypto child runner disposition after276

RELEASED the proposed confined fixed-argv Popen runner with bounded stream
handling and a retained local reaper/drainer. Do not use processutils output/
exception logging as a secret/header transport. This is a local implementation
of the released qualified invocation, not a new retry/cancel protocol.

Reserve a bounded local process slot/registry entry before spawn; qualify fixed
binary/profile/argv/C locale and command-specific output/input limits before
effects (available prerequisites before HARD). No shell, caller-supplied command,
debug output or raw child exception propagation. Use monotonic deadline and
bounded nonblocking reads of BOTH stdout/stderr; neither a full pipe nor stdin
write may block the deadline. Readonly commands have no key input. Open preserves
exact existing hex passphrase bytes on stdin only, with a profile-bound finite
input size, no key in argv/env/log/Nova control-plane RPC. Confine and dispose of attempt-local input
buffers; do not claim Python/process-wide zeroization.

On deadline, overflow or indeterminate error after spawn, replace error with a
fixed safe exception and retain the process handle in a bounded local registry.
Close the local stdin writer and stop supplying input; this is transport cleanup,
not authorization to kill the child or remove its mapping. Continue bounded
draining/discarding both output streams in the reaper until actual child exit;
never retain unlimited output, retry, signal, close mapper, publish link/CI or
launch guest. The background worker must not call conductor/journal or turn a
late exit into success. It may release its ephemeral process slot after observed
exit, while the durable owned operation stays UNKNOWN for explicit recovery.
Keep handles bound to creator process incarnation; inherited/forked registry
state is not authority to wait/kill an arbitrary PID. No bare PID adoption.

Any potentially started native open must reach the actual owned UNKNOWN path
on unsettled results, including stdout overflow and malformed completion; a
nonzero exit is not no-effect evidence. Readonly preparation timeout is a failed
prerequisite and cannot trigger downstream effects. Service restart/process loss
does not make the durable phase replayable even when the local handle is gone.
No SQL transaction spans child launch/wait/drain or key retrieval.

Cover bounded output and stderr, blocked/partial stdin, deadline, spawn/error
classification, late child exit, capacity exhaustion, safe error canaries and
actual owned UNKNOWN preventing link/CI/launch. Use fake child/stream boundaries;
no real cryptsetup, native process/socket/host tests or installations in this
workspace. Native runner/libdevmapper/udev qualification remains UNRUN.
## Root local privileged key transport clarification after285

RELEASED the existing local privsep IPC for the one narrowly typed privileged
open entrypoint's ephemeral key input. Do not introduce a new sudo/rootwrap
launcher/filter or grant broader privilege. The earlier root shorthand 'no RPC'
was too broad: original plan Task3c constrains Nova compute/conductor RPC and
durable records; it does not ban the local execution channel already used by
os-brick. This clarification does not authorize secret values in Nova RPC,
oslo.messaging, OVO primitives, journal/receipt/intent/hash, tenant API, argv,
environment, files or logs. The local key reaches only the qualified helper and
cryptsetup stdin, with existing attempt lifetime and returned key-ID checks.

Root inspected installed oslo_privsep priv_context._wrap, daemon
RootwrapClientChannel/_ClientChannel.remote_call/_process_cmd/
_create_done_callback/loop and comm Serializer.send/ClientChannel.send_recv/
Future.result. The configured rootwrap mode uses AF_UNIX under a0700 temporary
directory; fork mode uses a local socketpair. Requests contain arguments but
these reached bodies do not log request payloads or resend on timeout. Replies
and exceptions ARE logged/forwarded: open entrypoint must return only finite
public proof and fixed safe exceptions with suppressed raw context. Do not
route secret open through generic rootwrap.execute/processutils. Use bounded
runner inside the fixed entrypoint; no arbitrary command/function endpoint.

Source-qualify these installed transport/logging/serialization bodies with the
new helper dependency inventory, including equivalent compiled producer checks.
Add canary coverage through actual dispatch/error/callback helpers with a fake
channel and no real socket/helper start: request key may exist transiently only
in local input; no key appears in log text, exception payload, reply or durable
record. Catch/sanitize before daemon error serialization. No claim of wiping all
Python/msgpack/kernel buffers. Privsep timeout, channel loss or late completion
stays owned UNKNOWN and cannot create a second request or publication; ordinary
phase ownership excludes another effect after restart. Actual local-socket
permissions/identity/capabilities and deployed privsep behavior remain UNRUN.
## Root plain detach sealed intent disposition after transport clarification

Root read actual storage_mutation._receive_detach/_DetachInvocation and
storage_contract.validate_intent/result plus shared qualification. RELEASED
owner-context readonly Cinder metadata/current mapping observation BEFORE seal,
dispatch and guest detach, and optional versioned ordinary_plain_crypto field
only for the selected built-in external plain consumer. Preserve actual existing
native-volume-secret shortcut and non-front-end/known NoOp selection precedence;
provider='plain' alone is not sufficient. Fetch outside SQL/unsettled workers;
seal only finite metadata/provider/key reference and exact mapping/raw/link proof,
never key value. Fresh post-dispatch consumer metadata and graph must match the
sealed proof before close/disconnect; drift preserves UNKNOWN and resources.

Use protected **ordinary BDM**, not topology=None, as the consumer boundary:
ordinary disks can coexist with managed LUNs on one VM. Existing baseline/
topology validation still applies and serializes mixed-device mutations; new
plain evidence must never qualify a managed-LUN binding or weaken its NAA rules.
Include mixed-VM consumer control where the actual existing path permits it.

Define an exact v1 public field schema and validate it in conductor against the
request binding, baseline selected source, volume/BDM identity, provider/key
reference and typed keyless mapping proof. _DetachInvocation exposes only this
sealed intent to the fixed plain adapter; no caller boolean or unsealed late
metadata can authorize removal. Fresh explicit mapping absence, if represented,
must be typed and pending-effect-excluded; it authorizes no close command and
must still preserve verified raw source for existing disconnect. CLI exit4 or
a missing device path is never such proof.

The old exact three-field intent remains readable for prior supported branches;
new plain execution requires the new field. Never add it to an already sealed,
DISPATCHED or UNKNOWN old record, change its hash or upgrade its authority.
Historical pending rows stay guarded for recovery. Current receiver must detect
an old plain shape before guest detach; do not rely on a later adapter refusal
after the disk has already been detached. New unsealed admission can capture the
new field through the normal owner/seal transaction, with all current checks.

This remains part of the indivisible UNRELEASED Service82/OVO1.20/shared
volume_secret:1 bundle; extend that capability's source/dependency qualification
to cover the new plain detach contract/consumer. No global RPC bump is needed
for a finite intent inside the existing protected record. Every relevant hosted
entry path must require current conductor/target bundle before admission/effects;
old peer/capability/source profile refuses. Do not claim an already deployed
volume_secret:1 implementation is compatible merely by returning integer1.
At final freeze, qualify the complete bundle and compiled source inventory.

Tests: actual receiver->seal->conductor->driver->plain remove->decoded-raw
disconnect; old pending/old peer before guest effect; metadata/raw/mapping drift;
UNKNOWN close blocks disconnect; initialized native-secret and NoOp precedence;
ordinary plain with managed topology if reachable. Preserve original LUKS and
offloaded branches. Required full-parent review remains after d2 closure.

## Root large-sector and bounded DM UUID disposition after292

Read the final section of task-5e1d2-external-crypto-source.md for exact v2.7.0
sources and local extracted source location. Both pending questions are resolved.
Restricted normal LUKS2 open has sector_size:N for N>512 and no iv_large_sectors;
the latter is not inferred from sector size. Preserve header iv_tweak directly.

This explicitly supersedes root's earlier blanket no-UUID-truncation rule:
expected DM UUID uses native snprintf semantics, the first128 ASCII bytes of
the constructed UUID. Keep full legal mapper name unchanged. Before open prove
both name and bounded UUID absent in a bounded stable readable inventory; an
existing other name with the same UUID is a collision, never an adoption. Check
before HARD stop where source/header already available, and again at open.
Confirmation binds complete name, exact bounded UUID, selected dev_t, raw graph,
header/table and publication; UUID prefix matching alone is forbidden. Unknown
result remains UNKNOWN without retries or cleanup. No managed NAA broadening.
Tests cover native bounds/collision/full-name binding, actual long-FC chain,
large-sector options and mismatch. Earlier deterministic link/name requirements
and all other source/runtime restrictions remain unchanged.

## Root plain-needed representation confirmation after300

Concrete author representation is consistent with the released plain behavior.
Keep external_new kind=plain and the existing phase/field names if that avoids
unnecessary wire churn: header_before then means the kind-discriminated public
resource/policy observation, not a LUKS header. Exact plain shape contains
source/path/FD identity/dev_t/capacity and policy(cipher,key_size,hash,offset0,
iv_offset0,sector_size512,sectors=capacity/512). Require positive integral sector
capacity and equality to the qualified compiled defaults plus nonnull metadata
overrides. It must contain no synthetic header/UUID/keyslot/digest. LUKS2 shape
remains separate and unchanged. Do not run luksDump/luksUUID for plain.

ordinary_crypto_header for plain is the bound resource/policy revalidation;
ordinary_crypto_open is one native plain create invocation with legacy order
create NAME RAW, explicit qualified cipher/key-size/hash, key-file=- and batch
mode. Expected CRYPT-PLAIN UUID follows the released native bound. Same complete
name/raw/table/CI/link identity and reservation/UNKNOWN rules apply. Preserve
already sealed intents; no upgrading old pending records. Add this variant to
the unreleased bundle inventory and report rather than renaming existing
durable phases. Later plain detach consumes the already released optional v1
intent. No native/file-loop scope is implicitly expanded by this confirmation.

## Root encrypted NFS QCOW2 correction after305

Read task-5e1d2-qcow-native-source.md: supplied Cinder normally creates encrypted
NFS as QCOW2 with embedded LUKS1, while current native_new file reader assumes
raw LUKS at offset0. This actual required ordinary branch is not covered by256/
257 raw-file positives. Reproduce with a focused actual-chain RED, then add the
distinct format-selected public extent variant under the detailed source-note
constraints. Preserve initialized-secret precedence and existing raw/block
behavior. Do not call cryptsetup/loop/format for this native QEMU QCOW2 branch.
No dropped requirement or new backend scope; no final d2 acceptance until fixed
and covered. Current plain sequence may finish before this correction.

## Root legacy plain next-consumer disposition after317

Read the complete concrete proposal in work.md and actual constructor/decoder/
owned-disconnect bodies. RELEASED for the existing ordinary plain detach family.
Select current mapping by original protected source dev_t and full typed graph,
then bounded twice-read inventory: unique complete name/UUID/dev_t, exact native
bounded CRYPT-PLAIN-name UUID and single bound raw slave. This is current forward
binding, not proof of historical names. Preserve all baseline guest-removal,
owner/operation/BDM/volume/metadata/key-reference and raw transport checks.

A private /dev/block/<major>:<minor> realization is permitted only if already
present and freshly resolves to that exact raw slave with equal full graph and
target/LUN provenance before guest removal and again before disconnect. No
mknod, invented path on absence, symlink repair or public CI/BDM rewrite. Seal
original source lstat/direct-block or symlink identity and current target; a
missing/unreadable/changed source is not legacy absence authority. No raw
override accepted from the API/caller or merely from a prefix/name.

After one fixed remove and exact absence, only this same native invocation's
scope-local confirmed removal proof may enable the private connector copy with
the sealed raw path and encrypted=False. Revalidate against exact sealed intent
and fresh graph. The shared _Disconnect consumer must validate its original
props/device_info before projection and preserve require_removal/transport
binding. UNKNOWN/nonzero/late result enables no projection/disconnect/cleanup;
do not create a durable resumption shortcut from a local boolean. Original
unencoded udev/direct-device links are neither restored nor unlinked here.

Treat link encoding and current mapper name as separate facts. A valid encoded
custom link can itself point to a legacy basename/WWN mapper (the installed
constructor has the WWN fallback). Do not force crypt-<custom basename> for all
detach captures. New-create naming remains unchanged. For a valid owned custom
link preserve exact decode/raw binding and post-disconnect unlink semantics;
for noncustom legacy input use the protected private raw realization and no
link unlink. Current-name lookup never authorizes adoption of an unrelated map.

Cover both original link shapes, direct block where reached, legacy bare/WWN
current names, full-name/UUID collision/raw-parent/CI drift, unavailable raw
alias before guest, ACTIVE DeviceRemovedEvent ordering and UNKNOWN close. All
old sealed-shape/mixed-topology/readiness controls remain required. This is the
same unreleased v1 plain-consumer bundle, not a managed NAA grammar expansion.
## Root PMEM initial-capture RR disposition after342

This addresses the author's concrete stale-null-to-PMEM selection question;
the prior PMEM-only sorted cell scan remains binding. Do not widen that scan to
every ordinary non-PMEM capture. Root read actual _start_writer, _locked,
_ordinary_inputs, publication_barrier and journal.instance_barrier bodies.

Release a finite fresh writer boundary with Service current UPDATE FIRST, then
current-lock own Instance by previously verified operation identity BEFORE any
plain journal/ordinary SELECT establishes an RR snapshot. Revalidate the exact
initial journal/owner/host/cell under these anchors; increment the existing
admission counter only through its existing one barrier operation, not a second
pre-lock increment. A lock-only own Instance prelock can precede _locked.
Get own Extra input columns as scalar values after anchors, avoiding stale ORM
deferred attributes. Initial PMEM selection can then use this fresh protected
own snapshot; selected PMEM goes ComputeNode→sorted scalar Extra current-read
and exact own-value comparison as already released. Non-PMEM takes no cell scan.

This relies on a NEW transaction with no prior consistent view and on all
resource-assignment writers honoring the Instance/Service exclusion. Explicitly
qualify the enginefacade entry boundary: an existing nested transaction/old
Session cannot be blessed by populate_existing, Service UPDATE or a boolean.
Either establish a dedicated fresh finite writer context without bypassing
the serving-cell engine check, or refuse a proven incompatible entry before
any effect. Do not silently commit/rollback the caller's transaction or change
global/session isolation. If the current wrappers cannot establish this,
report their exact nesting dependency before choosing an alternative.

Source basis: MySQL8 InnoDB consistent nonlocking reads use the snapshot from
the transaction's first consistent read; MariaDB documents the same RR rule.
https://dev.mysql.com/doc/refman/8.0/en/innodb-consistent-read.html
https://mariadb.com/docs/server/reference/sql-statements/administrative-sql-statements/set-commands/set-transaction
These are ordering constraints, not runtime proof. Preserve prior foreign
current/migration current-read scan, Service-first confirmation/terminal paths,
no native I/O in SQL, all-writer source inventory, and explicit RR/Galera
qualification UNRUN. Cover pre-anchor null→PMEM/stale ORM, nested old-view
refusal or fresh isolation, lock ordering and non-PMEM no-scan with meaningful
source/unit controls; do not claim SQLite proves RR scheduling.

Concrete wrapper refinement APPROVED after source read: firmware.serving43-52
already constructs RequestContext.from_dict, targets the cell, checks actual
engine URL/identity, and returns the clone with serving manager retained.
RequestContext.from_dict and set_target_cell do not copy a transaction Session;
installed enginefacade1267-1276 stores transaction state on each context's
_enginefacade_context. At the ordinary checked boundary require verified is
not the input context and no existing _enginefacade_context before writer entry.
Inside the new writer verify exact engine, Service UPDATE, lock-only own
Instance current read from initial uuid/project/host, then journal comparison
and existing _locked. No second counter increment; all ordinary wrapper methods
follow this entry ordering. Use scoped actual wrapper/enginefacade tests and
include this exact dependency implementation in final compiled/source profile.
No independent nested transaction, global isolation change or broad cell scan.

## Root encrypted NFS backing source answer after342

Read task-5e1d2-nfs-backing-source.md in full before this row. Libvirt10 blockdev
does not inherit top-disk secret into detected backing nodes. Explicit encrypted
backingStore/source nodes and an exact empty terminator are supported. Proposed
forward-sealed file-graph concept approved with actual base-name/control-file
binding still to be specified there; no default public-UUID filename assumption.
Qualified libvirt depth limit200 replaces arbitrary proposed64. This remains
ordinary compatibility work, not a new key/provider authority or runtime claim.

## Root PMEM finite transport representation after354

If actual conductor serialization confirms the nested ResourceList primitive is
reconstructed as OVO, preserve ownership.resources as the exact already
protected InstanceExtra.resources JSON string; flatten only typed public
Resource and LibvirtVPMEMDevice fields in the native plan binding. This is within
the released authority. Keep strict schema/provider/identifier/UUID/value checks,
exact current DB before-image comparison, and immutable old rows. Do not add a
generic object-to-dict coercion or treat an arbitrary transported OVO as proof.
Record the actually observed shape before changing it and verify through the
real serializer/conductor/DB path with fake native boundaries after correction.

## Root exact NFS backing witness release after356

The full after356 proposal in work.md is approved with the precise clarifications
in task-5e1d2-nfs-backing-source.md, final section. Read it before implementation:
two deterministic actual-base candidates, bounded exact .info corroboration,
200-node current inode/edge/crypto graph, immutable explicit backing XML and
per-node existing secret references. Present malformed/ambiguous witnesses
refuse; removed old canonical base is irrelevant unless actually reached.
Apply resource ownership for native_retained as well as native_new, preserving
secret precedence. Unencrypted backing remains its own required matrix row.
No further root decision blocks this implementation; complete remaining d2.

## Root typed NFS later-detach consumer release after381

Root FULL read the concrete typed-runtime-mount proposal at END work.md and
the current _attachment_source, compute_volume_detach validator/receiver/scope,
volume_driver, fs.disconnect_volume and startup.mount_references bodies.
The optional immutable ordinary_nfs_mount v1 extension is RELEASED for this
existing ordinary NFS detach consumer, within the same unreleased bundle.
Preserve all earlier separate typed-ref/observation/legacy requirements.

Capture exact file descriptor/baseline and protected BDM/CI, operation, host,
export, mountpoint/options before guest effect. Seal the optional umount intent
in compute_volume_detach, validate equality with the request/current binding,
and expose it only from that invocation after require_removal. The NFS helper
must be invocation-owned and constrained to that exact removal intent: changing
the shared FC/iSCSI factory must not accidentally authorize generic NFS attach,
connect, forced detach, or an arbitrary caller-provided mount binding.

Remove only the exact typed owner and its uniquely correlated observed disk;
raw-name legacy and ambiguous observations remain independent users. Retain
shared mounts while another typed/legacy/observed user exists. Last-user removal
may issue exactly one owned umount_once under the existing host gate/point lock,
without retries, force/lazy flags or rmdir. An uncertain result retains the
typed pending intent/gate and cannot authorize native replay or subsequent
Cinder cleanup. Reached encryption/secret handling must retain its existing
owned-effect rules; this extension grants no new secret cleanup authority.

Startup must restore every exact DISPATCHED/UNKNOWN generic NFS detach intent
from the appropriate record kind and compute_volume_detach phase, including
after BDM deletion or lost response. Do not filter these pending removals by
current BDM existence, guess phase prefixes, rewrite old sealed rows, or treat
a later absent mount as proof that the original invocation settled. Successful
current references may be filtered by exact current BDM as already specified.
Old NFS intents lacking the new evidence refuse before guest/native effects.

Cover actual active and stopped later detach through conductor/driver/fs helper,
same-name share versus BDM, multiple volumes/VMs on one export, unique versus
ambiguous source observations, old rows, scope/CI substitution, one last-user
unmount, lost reply/fresh-session no replay and restore after BDM deletion.
No native mount/umount or process operation here. Root full original-parent
review and final frozen selection remain required; this is not acceptance.

## Root shared mount confirmation gap correction after387

Root read actual Session._native, _AttachInvocation.confirm, generic NFS detach
receiver, _mount_owned/_release_owned and restore_mounts. Author's discovered
gap is real: local pending/ref state was cleared before durable phase confirm.
Correct ALL reached owned share/ordinary mount/removal paths, not just the new
NFS detach test. No native action or new public operation is authorized.

RELEASED finite pending envelope for local and startup-return data:
{version:1, reference:<validated existing mount/removal intent>,
 grant:<exact journal dispatch grant>}. Grant has the existing exact fields
id/token_id/phase/seal_hash/revision/owner_generation. Produce/validate it from
the actual journal record/phase/intent before restoration, or from the current
winning invocation before effect. The share intent lacks an operation UUID;
an equal reference is never enough to match ownership. Retain ALL distinct
grants on a resource, even if their reference dictionaries are equal. This
derives existing durable fields; do not amend old sealed rows or infer a grant
from the current caller's matching path/name. Same atomic unreleased bundle.

Install the pending grant/reference before the owned native or local-reference
change. Keep the typed reference and pending resource after helper completion.
Use a fixed owner-thread local settlement step only after Session.action(confirm)
or generic scope.confirm returns the exact confirmed journal phase, same grant,
intent seal and typed output/hash matching the returned native result. Existing
joined-worker/settled invocation checks remain necessary. This step performs
only local accounting under the manager/point lock and same host exclusion;
no SQL/RPC/native operation while holding that lock. Validate all inputs before
mutating. Remove only that exact pending grant, preserving every other grant
and independent user. A stale/equal-intent confirmation cannot settle another
invocation. Do not add an arbitrary callback/serialized executable continuation.

Apply this rule also to already-mounted/no-native mount and retained-user
removal branches: removing a ref early can change a later last-user decision.
Generic NFS detach may use its existing same-invocation settled physical-removal
proof for subsequent admitted Cinder work; it still retains local quarantine
until the entire compute_volume_detach phase is durably confirmed.

Conservative lost-confirm disposition APPROVED: if confirm fails, even after
the DB actually committed, retain same-process pending quarantine/refs across
host_down/up and restore. Do not clear them because DB pending query is empty,
mount is absent, time passed, or a matching later operation succeeded. No new
confirmed-removal history DTO or automatic local uncertainty clearing required.
A fresh process has no inherited local pending entries and reconstructs exact
authoritative current and DISPATCHED/UNKNOWN DB phases under the existing gate.
This is not permission to restart a service or replay an unknown native call.

Cover actual confirmation success, failure-before-write and committed-but-lost
reply for share mount/umount and ordinary NFS removal; no-native retained case;
two equal share references with distinct grants; callback/ack substitution;
all pending restoration after BDM deletion; same-process restore retention and
fresh-process DB reconstruction. Preserve original selectors and raw failures,
no native mount/process/socket test. Include shared source/readiness/compiled
dependencies in final inventory and full original-parent review.

## Root ordinary-share reuse release after398

Root FULL read Next concrete ordinary-share completion in work.md and actual
ordinary preparation/contracts, managed mount phases, share_mount validator,
driver filesystem generator and pvs_mutation.write_lifecycle_mount_status.
NFS reuse is RELEASED: existing plan.shares exact children, mount:<uuid>,
Session.native gate and same final transaction status publication. Validate
the complete generated filesystem count/attributes/source/tag against protected
mappings; preserve memoryBacking and existing full XML constraints. No second
guest assembly or invented share history requirement. Pre-HARD known mismatch
or pending mount refuses before stop. Unknown mount cannot define/launch or
publish active status. Include status rollback, source/mapping drift and BDM
coexistence. Ceph access qualification below is a separate reached source seam.

Ceph source findings: access_type/access_to/access_key are EPHEMERAL_FIELDS in
objects/share_mapping.py, not ShareMapping DB columns. enhance_with_ceph_credentials
uses Manila get_access; that helper picks the first matching rule without
checking uniqueness/active state. Manager._mount_share(scoped) enriches the
object, whereas managed local_power.Start.execute and lun_startup.rebuild share
loop call driver.mount_share directly with DB-loaded mappings. Thus credential
enrichment cannot be assumed from the existing driver call. Track this shared
source gap in the final parent review; no false DB-credential equality claim.

Root direction for the concrete Ceph proposal: bind a finite PUBLIC access-rule
identity (id/share_id/cephx principal/access level/active state) from a unique
actual read, and acquire the matching current key only in compute-local memory
before a needed native mount. No credential bytes or credential hash in plan,
journal/results/logs; no invented credential version from Nova updated_at.
Existing SDK4.4.1 ShareAccessRule exposes access_key and get_access_rule fetches
by exact rule ID; existing nova.share.mutation has unique rule selection and
public rule_value. Use source-qualified read-only/no-response-logging access,
fixed safe errors and no allow/deny/unrestrict or other Manila mutation.

Pre-HARD reject known missing/ambiguous/inactive/wrong-principal access; recheck
exact public identity before native use. Credential rotation for the SAME exact
active rule is authentication renewal, not a change to the mounted resource:
it need not persist a secret fingerprint or compare against a nonexistent Nova
credential version. Read current public rule and key together; any failure
after dispatch remains uncertain and grants no retry. Already-mounted retention
and umount must not invent a requirement to obtain an unused key. Remote admin
changes remain possible; a read is not a cross-service lock or settlement proof.
Supply the concrete public-only plan representation and exact local transport
before changing shared child schema/native helper. Existing Ceph mount passes
secret= as a mount option; do not claim a confined stdin/key transport merely
because Nova's journal omits it. No native operations/installations authorized.

## Root finite storage runtime-index representation release after404

Root FULL read Concrete storage runtime-index realization within approved XML
grammar at END work.md. RELEASED within the prior libvirt10 source disposition:
exact disk target/depth slots, only top source@index and nonterminal backingStore
@index, positive uint32, uniqueness within each domain XML document. Live and
config may name the SAME corresponding source ID; do not incorrectly apply
uniqueness across the union of both representations. Existing full graph,
format/crypto/source semantics, unknown fields and explicit device placement
remain exact. No index on inner backing source or empty terminator.

Finite launch storage_ids live/config capture, same-run stability and observed
XML binding are approved; inactive omission is supported only on these qualified
slots. Same-owner shutdown may remove an earlier allocation or retain that same
ID, never introduce a different one. New QEMU lifetime gets its own allocation;
do not compare those IDs across launches. semantic_digest stays exact where
existing callers rely on it, and the normalized comparator must not silently
broaden those callers. Old rows are immutable. Test actual nonsequential IDs,
new-lifetime change, malformed/duplicate/misplaced IDs and post-launch drift.
This substep does not close full controller/address/graphics/security grammar.
## Root vTPM concrete release after410

Root read the COMPLETE proposal after409, actual crypto.ensure_vtpm_secret,
Host.create_secret and driver._create_guest. APPROVED its finite protected-key
plan and separate define/value/positive-launch-only undefine phases. No remote
key creation, UUID replacement, TPM-state reset, swtpm cleanup, or finally cleanup.
Use current protected key UUID; a non-null foreign returned key identity refuses;
the already-qualified ConfKeyManager fixed-UUID exception remains narrowly bound.
No value/fingerprint in durable/public data; no volume hexlify transformation.

APPROVED retained-public-identity mode for an already present exact same-owner
private=yes ephemeral=yes usage=vtpm/instance-UUID secret. This is an existing
ordinary lifecycle input, not a claim of this operation's historical creation.
Both strict UUID and usage lookups must agree with the same full public XML;
ambiguous/read-error/foreign flags/type/UUID/usage refuse. Do not call getValue
or use the volume-secret initialized shortcut: existing vTPM behavior explicitly
sets the current protected passphrase. The retained branch has no redefine;
its own separately dispatched setValue is required and remains UNKNOWN after
any lost result. New branch requires its own confirmed define before setValue.
Cleanup needs this operation's confirmed value and positive same-run launch;
no cleanup for pending/UNKNOWN define/value/launch or merely a fatal VIF event.
Parent cannot complete with required cleanup unsettled. Preserve own-instance
journal exclusion and actual readiness floor across all participating writers.

Libvirt10 source virsecretobj.c323-398 holds the secret-list write lock and
rejects same UUID/different usage ID or same usage/different UUID; it does not
provide historical generation proof. Existing exact identity is sufficient for
this same-owner ordinary start/HARD contract. Administrative replacement with
identical identity is not distinguished by this API; do not invent a generation
or promise cross-service exclusion. Revalidate public identity at each boundary.
Sources: https://github.com/libvirt/libvirt/blob/v10.0.0/src/conf/virsecretobj.c
and https://github.com/libvirt/libvirt/blob/v10.0.0/src/secret/secret_driver.c .
Required controls include actual start/HARD absent and retained paths, current
key mismatch/unavailable before HARD stop, UUID/usage/flags substitution,
define/value/launch/cleanup lost replies, and canaries through local dispatch.
No native libvirt/swtpm/key-manager call authorized by this source release.

## Root Ceph private credential boundary after409

Root read the COMPLETE fresh-thread refinement. APPROVED the fixed bounded
private-authentication sequence within ONE existing durable mount child:
add_key(ceph, unique grant-derived description, binary key, THREAD_KEYRING),
then one mount with key=description, in the SAME fresh original OS thread.
Separate durable key and mount leaves are not required for this private
thread-owned authentication object. It is never a durable/reusable guest
resource, never shared/adopted, and is discarded with the thread. The mount
child remains the exact durable authority for the only persistent host mount.
This does not authorize an opaque helper, arbitrary chained effects, or a new
keyring in any reused/eventlet/process/session/user context.

The fixed local worker state must linearize mount entry against timeout under
its native state lock: successful add_key plus still-live local deadline can
enter MOUNT_ENTERED once; a timeout that wins before that transition forbids
the mount. Once entry wins, caller timeout does not cancel the already entered
invocation; preserve UNKNOWN/exclusion and bounded registry capacity until the
worker exits. Never hold the state lock across the blocking syscall. No SQL,
RPC, external callbacks, key lookup/adoption/retry, cleanup mount, or late
durable confirmation from that thread. Late completion retires only its own
private keyring/memory/registry. No claim that network reply loss is instantly
observable by the worker; same-grant UNKNOWN remains authoritative regardless.
Reserve capacity before creating a fresh thread; fake timing/expiry controls
must cover both orders and failure/ambiguity of add_key before mount.

Public v2 retained/needed representation remains approved as described after401;
source/options, ABI and mountinfo details are being qualified in the source note.
No direct secret= (kernel debug leak), mount.ceph, modules, config lookup,
kernel DNS upcall, retry/fallback, mtab, or native execution is released.
Proceed TPM source/TDD independently while root supplies finite Ceph source
and options mapping. Do not treat the present v1 refusal as complete support.


## Ceph kernel candidate disposition after437

Use the bounded actual observation candidate, not a new independent /etc manifest
or readiness service. Exact disposition and Linux6.8 source deltas/hashes are TOP
task-5e1d2-ceph-source.md. Existing C3 target is6.8, so5.14-only Ceph qualification
is incoherent. Native/build/all-writer deployment proof stays task7/default false.
No user permission or additional per-option gate is pending.

## Root Ceph directory and v2 removal disposition after466

Root read actual share_mount contract, mount manager and volume/fs.py path
derivation. RELEASED: a missing Ceph target is a DISTINCT durable directory
child, before mount, not an extra persistent effect hidden in add_key/mount.
Seal the configured base, exact derived target, qualified parent identity and
single component; pin the parent, mkdir once, return exact public directory
identity. Only the positively confirmed child can feed the mount intent, with
identity/path/mount revalidation at use. Existing target uses readonly exact
directory validation and makes no claim of historical creation. No recursive
opaque ensure_tree, permission repair, cleanup or adoption after lost reply.
If directory dispatch/result/confirmation is uncertain, preserve that child
and resource exclusion, do not mount or launch, and never clear uncertainty
merely because the directory is now present. Known existing conflicting path
must refuse before HARD stop; actual creation occurs only in its owned phase.
Absent configured base/ancestors remain an explicit compatibility row if
reached; do not hide the row behind a claim that all targets already exist.

Also RELEASED: newly prepared v2 retained umount seals the exact full current
public Ceph mount witness, without credentials or unused mount-helper profile.
Preserve v1 rows, parsing, pending exclusion and no upgrade/replay. Keep existing
result.mount tuple and add v2-only ceph_mount evidence. Carry that evidence in
runtime point state, confirmed receipts and startup restoration, checking it
before last-user physical umount and at local confirmation settlement. Stable
runtime_reference identity does not erase different physical witnesses or
pending grants. Mount-target directory before mounting and mounted Ceph root
are different objects: do not require their inode/device identities to equal.
Bind the appropriate pinned object at each boundary; preserve complete mount
identity/flags/root/source/propagation and the source-realization relationship.
An ordinary recycled mountinfo numeric ID alone is not generation evidence.

Required focused controls: existing and missing target; parent/symlink/target
substitution; mkdir result loss and committed-confirmation reply loss; no mount
after either; correct directory-to-mounted-root transition; v2 retained and
last-user umount; witness drift; restored v2 references alongside v1 pending;
equal resource references with distinct grants; no key requirement on retention
or removal. Preserve current host gates and no SQL/RPC/native under point lock.
No new readiness service, native test, production operation or user question.

Directory implementation refinement after474 is RELEASED: installed
oslo_utils/fileutils.py34-44 defaults ensure_tree to0777 and calls os.makedirs
in compute before privsep mount. Preserve that principal and mode semantics via
one compute-local os.mkdir(component,0o777,dir_fd=qualified_pinned_parent) in
the separate durable directory child. No privsep-root ownership substitution,
chmod/chown or umask mutation. If capturing permissions context, use readonly
actual calling-thread credentials/umask, including filesystem UID/GID; do not
use an os.umask read-and-restore dance in a multithreaded process. Kernel default
ACL and parent setgid semantics remain; observed result gid need not equal the
process primary gid. Subsequent fixed privsep mount pins the exact positively
confirmed object and transfers its private FD to the original worker lifetime.
Immutable v2 template plus finite own-confirmed directory_ready realization is
approved; no newly recomputed needed-to-retained mode or arbitrary output slot.

## Root pre-stop shared directory reservation disposition after474

Root FULL read the concrete after474 wiring and actual prepare_start,
_start_writer, volume_secret.check and startup.restore_mounts. RELEASED the
needed correction: publish exact needed Ceph target and every creating ancestor
component as immutable prepared-plan reservations BEFORE destructive HARD stop.
Use the existing journal and Service-first current-read publication anchor,
with equivalent finite startup/resume preparation. Do not hold host mount gate
over unrelated start/network/native work. No new table/readiness service is
required for these derived immutable journal resources. All relevant producers,
release paths and consumers must be in the same qualified bundle.

Reserve by exact host/target/component/qualified-parent binding; overlapping
needed recipes conflict before stop, not after a loser's mkdir dispatch. Bound
and sort the relevant current peer scan. Follow existing lock order, no peer
Instance locks, no SQL-external/native work in transaction; Service UPDATE does
not refresh a prior REPEATABLE READ snapshot. Use a real current-read source,
not ORM refresh as a substitute. RR/Galera physical proof remains native UNRUN.

Restore NOT_SENT prepared reservations as well as DISPATCHED/UNKNOWN children.
A committed prepare publication with lost reply before local registration must
still exclude later native consumers; explicitly cover that boundary and fresh
process restoration. Local memory installation after a successful reply alone
is insufficient. Terminal release requires positively settled complete work or
proved no-effect; never timeout, path absence/presence, or merely empty pending
phase list. Same-process uncertain local memberships keep existing quarantine
rules unless their exact authorized confirmation settles them.

Two different target recipes may overlap at a missing base ancestor. Existing
NFS/v1/unscoped ensure_tree writers also touch those ancestors and must respect
the reservation; checking only other v2 peers or an equal leaf key is incomplete.
No adoption/rewrite of a sealed missing component after another operation makes
it appear. Add controls for both winners, overlap vs disjoint recipes, lost
publication and old consumer exclusion before any mkdir/mount/stop. Directory
readonly/owned-leaf implementation may proceed while wiring this publication.

Reservation granularity clarification: this covers remaining needed creation
effects, not an indefinite whole-start mutex. Consume a component only with its
exact positive CONFIRMED result and required local settlement; after exact mount
confirmation the resource is an existing typed reference/full witness, even if
a later guest-launch phase is still pending. Keep same-process lost-confirm
quarantine despite an actually committed DB reply loss; a fresh process uses
authoritative confirmed receipts under the already released restoration rules.
Terminal/no-effect release above concerns abandonment/cancellation without
completed children; it does not forbid reuse of a positively settled mount.
Never infer consumption from path existence or rewrite immutable recipes.

## Root reservation reader and private key transport disposition after504

The existing external host mount_gate is the common serialization boundary for
short prepare_start/share-plan publication and every actual directory/mount
consumer, including NFS/v1/unscoped writers. Hold it across the current durable
reservation refresh and the relevant native effect/local settlement; never over
the whole unrelated start/network sequence. Reader is one fixed bound method
using actual verified compute/cell context established by restore_mounts, not a
serialized callback, invented default cell, caller-ready boolean or arbitrary
tenant-plan response. Return only the bounded typed host exclusion projection.
Preserve no RPC/SQL/native work under point bookkeeping locks. Avoid nested
non-reentrant external-gate acquisition from restore or its reader callback.
This closes committed-publication/lost-reply before local membership as well as
the query-to-effect race when all writers participate in the qualified bundle.

Feature OFF prevents new feature admission; it MUST NOT bypass restoration or
exclusion of already persisted NOT_SENT/DISPATCHED/UNKNOWN work created while
ON. No-op is permissible after an authoritative empty relevant resource read,
not merely because the current configuration flag is false. Existing unscoped
writers must continue honoring these durable reservations and local quarantine.

Private needed key transport is released only through the local owner helper
closure into the purpose-specific share driver/fixed local privsep input.
Do not put the key in Invocation, ShareMapping, OVO, journal, RPC or decorated
manager arguments: wrap_exception can serialize call arguments for notification.
Read the exact current public access rule and private key before Session.native;
startup/resume use the same fixed local helper after protected base validation.
Retained and removal paths need no unused key acquisition.

## Root fixed Ceph v2 umount2 disposition after504

RELEASED one key-free fixed privsep native removal leaf, replacing only new v2
Ceph physical removal's inherited external umount utility. Exact Linux6.8
x86_64 syscall166 is umount2(path, flags); use only UMOUNT_NOFOLLOW=8.
Pin the exact PARENT outside the target mount and derive
/proc/self/fd/<private-parent-fd>/<exact-basename>. Keep that private parent
descriptor through return or late original-worker completion. A descriptor on
the mounted root must NOT remain open across normal umount: its additional
mount reference makes the kernel's normal busy check fail. Validate exact full
target witness/context immediately before closing all target-observation FDs
and making the one syscall. No descriptor number crosses Nova RPC or journal.

Reject current namespace root (kernel otherwise takes the readonly-remount
special case), known descendant mounts (normal removal may shrink children),
wrong parent/target and symlink. Keep the host all-writer gate. This qualified
parent-bound last-component lookup is not an atomic compare-and-unmount by
unique mount ID against arbitrary external root activity. Normal kernel mount
propagation semantics remain; do not claim an isolated single-dentry effect.
No force, lazy/expiry flag, retry, utility/helper, fallback or cleanup. Preserve
pending/UNKNOWN and original late-worker ownership. Fake ABI/leaf controls only;
no actual mount/umount/process/socket test or deployment is authorized here.
Legacy/NFS behavior stays on its existing leaf except common exclusion wiring.
Exact source chain and hashes are at TOP task-5e1d2-ceph-source.md.

## Mounted-root mutable metadata compatibility after506

Author confirmed current same() is used both for exact in-operation evidence
and cross-lifecycle runtime point reuse. Ordinary permitted chmod/chown of the
mounted Ceph root can change uid/gid/permission bits without replacing the
resource. RELEASED finite same_resource for ONLY old point versus fresh capture
and merging current restored references: preserve both full raw witnesses and
compare all fields except mounted-root uid/gid and permission/special mode bits.
Type remains directory; dev/ino/uniqueID/boot/namespace/source/root/mount flags/
propagation and effective congestion remain equal under existing qualification.
Bind the full fresh witness on the new operation. Strict same() remains for
sealed current operation revalidation, result and acknowledgement. No change
to pre-mount/created-directory identities or pending/UNKNOWN grant semantics.
Targeted fake positive metadata-change reuse and identity/flag/UNKNOWN negatives
are sufficient; no real chmod/chown/storage test or broader normalization.

## Host bootstrap and deferred readonly restoration after522

Root read actual first-service order: service.py166 calls manager.init_host
before Service creation173 or existing Service version update169. Manager1670
calls driver.init_host; available ComputeNodes are created later in
pre_start_hook1834. Normal HostMapping discovery follows those records
(objects/host_mapping.py192-242). Libvirt host.py232-242 logs/swallow connection
handler exceptions and does not replay an up event merely because mapping or
Service version becomes valid later. Thus unconditional initial reader failure
between singleton.host_down and host_up must not strand a newly initialized
compute's mount manager until a manual libvirt reconnect/restart.

Required compatibility: deterministic initial missing Service/HostMapping (or
pre-update Service version), normal later registration, then first consumer
must perform finite readonly restoration under the existing host gate once the
actual cell/host binding becomes verifiable. No native effect while authority
is unavailable; no fabricated default cell, flag-OFF exemption, generic retry
of dispatched effects or new readiness service. Preserve same-process local
pending quarantine and full authoritative owned/pending/prepared reconstruction.
Restoration retry must not reacquire a non-reentrant gate or violate gate-before-
get_state/use_count ordering. This is a source-proven startup ordering issue,
not a request to initialize/restart any real host in this session.


### Root disposition after549: complete ready prefix and fresh mount relation

The still-unreleased needed-v2 directory_ready carries the complete finite
existing + exact own-CONFIRMED-created node prefix. Derive it only with existing
children()/ready realization from immutable recipe and validated own receipts;
bound count, normalized paths, order, identities and full context. No arbitrary
nodes or claimed confirmation flags. No new journal RPC from privsep. Keep old
v1 and retained-v2 shapes unchanged. The fixed helper walks and verifies every
node under actual same namespace/object evidence and transfers only the private
final target FD to the original worker lifetime.

Use the fresh-direct-mount parent/propagation disposition at the TOP of
 task-5e1d2-ceph-source.md. Exact containing parent ordinary+unique ID relation;
shared destination produces an original source mount with new shared group only,
nonshared destination a private original source. Preserve actual full witnesses,
normal kernel propagation and current all-writer/profile obligations. No guessed
group IDs, blanket omission of tags, copying parent master, or mount-policy
changes. A target FD does not provide atomic compare-and-mount: concurrent
stacking changes the kernel path in do_lock_mount; pre/post mismatch must retain
UNKNOWN and cannot authorize retry or cleanup. Source/fake checks remain distinct
from native runtime qualification. Existing full D2 compatibility matrix remains
open; these are focused additions to the already approved needed-mount contract.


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


After569 root source finding: needed-result policy must compare actual kernel
super-option printing to semantic options.show correctly; source note END has
exact printer order/regression and narrow permitted semantic comparison. Keep
full raw witness for subsequent strict checks, never discard fields. Exclude
fresh shared group equality with finite parent shared/master/propagate_from IDs.
Fixed entrypoint must retain its private underlying-directory FD for post-call
parent observation, independently from the verified duplicate consumed/closed
by worker.run; never reuse worker's numeric FD after return or close its late
worker copy from the caller. These refine existing source/result/lifetime rules.


### Changed-boot confirmed reference disposition after590

Root read the complete END work.md proposal and released the local per-reference
classification with these binding details. point.ceph_bindings is keyed by the
existing exact runtime reference key; populate from validated authoritative
current confirmed refs or exact own canonical CONFIRMED acknowledgement only.
Do not use arbitrary historical receipts/caller-supplied bindings. Preserve every
logical ref and immutable history. Physical point.ceph_mount/identity describe
only the actual current boot binding; prior physical witnesses remain in the
per-reference map. Mixed old/current bindings must restore coherently without
comparing historical physical source/IDs as if they were current. Capture actual
boot/namespace outside bookkeeping locks for Ceph-bearing paths only, and
revalidate context on current preparation/execution. Same-boot namespace drift
or absent/replaced mount is not prior-boot retirement.

Fresh needed remount may coexist with logical users only when ALL such users
are qualified prior-boot confirmed Ceph refs for the same logical resource,
with no legacy/witness-less refs, live observations, current physical binding,
or local/durable/directory uncertainty. Fresh complete needed plan/grant/native
execution/confirmation remain required; preserve other logical users. Update
own per-reference binding only at canonical confirmed acknowledgement; physical
candidate state before acknowledgement remains excluded by exact pending grant.
Subsequent owners can bind the fresh current mount under their own new retained
operations. Refcounts continue to protect other logical users.

Explicit fresh no-native Stop child shape (umount only, still-unreleased v2):
ceph={version:1, mode:'prior_boot_absent', prior_mount:<full Ceph binding>,
      current:{boot_id:<uuid>,namespace:{dev,ino}}}.
No unused key, DNS or source lookup. Bind prior_mount exactly to own validated
current per-reference entry and base mapping/resource. Its boot must differ from
current actual boot. Reobserve context/absence and exclusions before child and
at acknowledgement. Other logical refs may remain, but must still be qualified
prior-boot refs with no current physical binding. Release only own reference.
The fresh unmounted/ceph_mount=None result means observed absence, not a syscall
claim; narrowly allow that mode past the generic other_users-unmounted guard.
New grant/receipt/owner-thread ack are mandatory. Any uncertainty still blocks.
Do not clear UNKNOWN via boot, namespace, age, missing path or a refcount.
Old v1/retained shapes unchanged. No new durable table or remote fencing claim.
Source boot_id evidence/hash is at END task-5e1d2-ceph-source.md.

### Stop owner-between-subcall fixture disposition after593

Root read Stop._scope/check_authority and run/child bodies, Invocation.run and
NativeControl.native_call. Stop intentionally performs owner authority RPC
between joined native subcalls, and budgets its deadline after RPC/read. The
registered owner helper has workers=1; an actual native_call adds a subworker.
Keep source checks. A narrow Stop-specific test-fixture allowance is released:
exact original owner thread, current lifecycle_stop Invocation, workers==1,
not uncertain/settled and no outstanding subworker. Keep ordinary fixture
workers==0 as default, no global <=1 exception or nonowner allowance. Add a
negative OVO attempt inside native_call (workers>1) and/or fake wrong owner.
This is fixture correction, never permission for native-worker control RPC.

### Lost-ack prior-boot remount restoration after614

A prior-boot remount intentionally retains OLD own per-reference binding until
canonical ack. If DB confirm succeeds but reply is lost, a fresh authoritative
current-reference snapshot contains NEW binding while local exact pending still
exists. Readonly restore must not reject the whole host solely for this legal
old→new advancement or overwrite the canonical binding with prior local history.
Within the released local map, validated current authoritative binding wins;
retain validated prior local binding only if candidate lacks that binding. Keep
exact local pending and physical evidence consistency checks. No automatic ack,
settlement, retry or new map/schema. Actual combined changed-boot HARD remount +
committed/lost-confirm + host-down/restore test required; retain removed-current-
reference logical-release regression. Root released this narrow disposition.

### Startup/resume share-plan publication disposition after620

Root read startup._locked/prepare_guest/dispatch/confirm/finish, firmware.writer
+serving, share_reservations.templates/current/check, Session.action/native and
prepare_resume. RELEASE the concrete proposal END work.md: fixed remotable
startup_prepare_shares(context, token, revision, owner, templates), immutable
action_receipts.share_plan list plus share_cell UUID, within unreleased
OVO1.20/Service82 atomic bundle. No new table or global RPC bump.

Validate finite full unique protected current ShareMapping set and every exact
template, owner/instance/host/action; reject changed re-publication. Publication
requires no physical phases yet. Preserve typed v1 NFS behavior. Resolve actual
serving mapping/current engine outside SQL, preserve actual serving manager,
then fresh verified context and exact-engine writer. Service barrier must precede
own Instance/journal and current peer exclusion; no peer Instance locks, no
SQL-held RPC/native observer. Revalidate captured share_cell against actual
serving mapping on every new share-plan writer (check/preparation/connection/
dispatch/confirm/unknown/finish as applicable), not dispatch alone. If both
source_cell_uuid and share_cell exist they must identify the same serving cell.
Use the dedicated finite wrapper for these enumerated methods when share_plan
exists, and for initial publication. Keep existing firmware.writer behavior
for rows without share_plan; no caller-selected writer/callback/engine on wire.
Avoid nested barriers or a second Service update for secret connect; still
require existing secret resources checks after Service and own Instance.

Revalidate immutable templates and full protected current mapping set inside
authoritative writes before derived effects. Current peer reservation check
applies before CAS/publication and before dispatch. Share directory/mount phase
intent/order/results derive only from that immutable plan plus validated own
CONFIRMED children. All share children must be complete before materialize/
resume/terminal finish; reject unprepared legacy share dispatch without rewriting
old records. Existing pending old/new records remain exclusions with flag OFF.

Same external mount_gate encloses publication and reply for nonempty templates;
committed lost reply leaves authoritative reservations. Prepare/seal shares for
both existing-domain and prepared_guest branches before plug/mount, including
any reached topology=None startup route; do not hide preparation behind the
early return of prepare_resume. Fixed common pre-effect check + directory and
private mount helpers; never newly prepare intent after a native dispatch.
Required focused evidence: actual managed+ordinary reached startup/resume with
retained and needed resources, duplicate/current-map drift/old-peer rejection,
publication lost reply, overlapping two-owner reservation, exact source-cell
change rejection, directory/mount UNKNOWN preservation and no repeated effect.
Native/backend scheduling and all-writer qualification remain OPEN.

Successful startup/resume terminal CAS must retain sealed share_plan/share_cell
and required existing guest/firmware receipts when adding finish evidence;
current finish() replaces action_receipts outright. Preserve immutable evidence
for future restoration/audit, not only the final status. Existing mapping status
write remains tied to parent completion, not merely the mount child.

### Topology-free startup power boundary disposition after627

Root read driver_resume, resume_state_on_host_boot, _hard_reboot and the explicit
driver_boundary exception for admitted topology=None resume. Preserve that
existing separate startup boundary in D2. Do NOT expand ordinary_power into a
startup-shaped request/terminal contract or invent a synthetic lifecycle token.
The D2 ban on a new opaque legacy wrapper applies to explicit ordinary API
start/HARD being implemented; it does not require redesigning the already
separate ordinary startup power policy. Managed startup remains on its owned
existing/prepared guest route and never falls into ordinary legacy hard reboot.

Prove actual ordinary already-running startup/resume with retained and needed
owned shares. Separately exercise/document stopped/absent routing and UNKNOWN
no re-entry at the existing winning resume boundary. Do not claim individually
decomposed ordinary startup repair from a running-guest positive or a mocked
entire _hard_reboot. New share plan/children/reservations must precede legacy
entry and must not be bypassed or replayed by it. Preserve existing semantics;
if the new shared changes cause an actual stopped/absent regression, report
the exact chain for a targeted correction, not blanket refusal. Carry this
source boundary and test scope explicitly into the complete D2 report/original
parent review and Task7 qualification. No general ordinary startup/native
qualification is established by this disposition.

### Replicated NVMe retention representation release after641

Root read concrete END work.md proposal and FULL prior NVMe source notes.
RELEASE distinct ordinary nvme_md v1 retention evidence, preserving existing
nvme_namespace schemas/receipts. Exact protected replica count/alias/Cinder
identity and every normalized namespace/NQN/host/portal/controller identity
remain bound to authoritative current CI. No cached connector path or ANY host
identity and no hostnqn creation. A true one-replica raw namespace stays typed
single-target, not invented array authority.

Dedicated readonly observer may open only the selected verified NVMe namespace
block FDs for bounded MD1/header/bitmap reads. NEVER open candidate MD device
node for observation: Linux6.8 create_on_open defaults true and stale/missing
MD-node open can allocate an array. Observe current array via exact sysfs/holder
identity, alias stat dev_t and sysfs capacity, with complete correspondence and
before/after current identity checks. No setting change or blanket default-host
rejection. If an MD FD later becomes necessary, source-qualify a noncreating
route first; initial sysfs existence check alone does not remove an open race.

Preserve complete checksum-valid MD1/roles/UUID/geometry/features and qualified
normal internal bitmap header/ranges. Ambiguous valid signatures refuse. Full
healthy RAID1 membership binds every actual namespace; counters/events/dirty
bitmap bits are not immutable retention identity and active retention need not
freeze/read bitmap data. Validate static identity and current health separately.
Unknown/unsupported feature semantics must not be silently masked; qualify any
normal os-brick default feature before claiming normal retained compatibility.
No mdadm, metadata initialization/repair, assemble/stop/create, agent, data-area
scan or device-node creation. Typed finite CI rebind only with complete current
array/member identity proof. Required actual Start/HARD/internal-bitmap positives
and pre-HARD identity/role/checksum/geometry/ambiguity/drift negatives from the
proposal remain; single namespace behavior unchanged.

Assembly remains REQUIRED but not yet released by this retention disposition.
Root is tracing Linux6.8 fixed kernel setup/member/bitmap/start interfaces;
concrete separate phase/error proposal still needed before absent-array edits.
No native device reads or MD operations authorized by local implementation.

Retention metadata-read refinement: current bound array metadata_version selects
exact MD1 location. No blanket reads at0/4096 for1.0 if those bytes are payload.
Read only selected metadata/bitmap extents proved outside data. Check alternate
signatures only when their whole bounded extent is proved non-data; intentionally
unobserved alternatives are not claimed absent. Full current array + selected
member correspondence supplies retention authority, not newest-signature choice.
Absent-array version selection remains a separate pending assembly obligation;
no guessed version or payload scan. Pure version-specific parser is released.

### One-replica existing raw namespace disposition after664

Root read author concrete proposal, installed _handle_single_replica and the
current ordinary prepare/source-plan/volume contract. RELEASE distinct finite
nvme_replica_namespace evidence for SAME existing raw resource only, preserving
old nvme_namespace schemas and original full replica CI/top-level Cinder UUID.
The old helper's blkid-error→None behavior is not acceptable absence authority.

Authority is conjunction: exactly one protected replica; fresh attachment/CI;
its existing device_path and the corresponding original inactive disk source
both identify the SAME freshly proved NVMe namespace dev_t; unique correlation
to this protected BDM/volume and target slot in the sealed source.config_xml;
fresh empty holder set before/after. Derive/check original disk correspondence
from the real immutable source plan, not a free caller raw flag or uncorrelated
disk path. Existing applicable readonly/encryption/source-plan checks remain.

Nested current single-target namespace proof binds NQN/host/portals/controller/
namespace/dev_t. Retain exact protected CI, with no path rebind, reconnect,
metadata scan or claimed proof that bytes contain no MD signature. Revalidate
same current namespace/empty holders at reached pre-HARD and volume boundaries;
all unexpected change/error preserves the existing safe phase outcome. The
sealed original source remains authority after an explicit HARD destroys the
old domain; do not replace it with a regenerated desired XML.

Missing original evidence, MD original source, foreign/nonempty holders,
different namespace or missing current resource cannot use this raw branch.
Absent-array/version classification remains required separate work, not an
inference from holder absence or this release. Prove actual one-replica-list
Start/HARD, MD-origin/no-original/foreign holder/target negatives and unchanged
old no-list namespace control with fake native leaves. No runtime/native work
or speculative array assembly/creation is authorized here.

### First legacy-absent MD1 classifier read policy after666

Root found no authoritative historical metadata_version in supplied Cinder CI;
os-brick create_raid does not pass --metadata. A previously qualified current
nvme_md reference may select its version only when still exactly bound to the
same protected namespace identities. The first legacy-absent case needs its own
format discovery. RELEASE the following finite classifier READ policy for the
concrete absent-array proposal and pure/fake reader implementation. Full assembly
phase/identity/alias/error representation and writes remain NOT released.

This is an explicit narrow refinement of the earlier no-payload-probe rule:
only for absent replicated NVMe MD preparation, fixed MD1 candidate headers may
be read at0,4096,and((capacity/512−16)&~7)*512 on each already exactly proved
selected NVMe namespace FD. These bytes MAY be payload for a different format;
do not describe them as known metadata before classification. No general device
scan, alternate partition/LVM/crypto filesystem detection or extra offsets.
The current-array named-version retention observer stays unchanged.

Bound and verify namespace path/dev_t/FD/capacity/logical-sector/holder absence
before and after; no MD-node open or cached-path authority. Read only a minimal
magic/version prefix first; absent MD magic skips that candidate. Matching magic
with unsupported version, malformed/truncated header, invalid checksum/features/
roles/geometry/ranges or I/O uncertainty refuses classification; never treat it
as absence. Once MD1 framing is recognized, total candidate header+roles stays
<=4096 bytes. Every one of the three locations must be classified, with duplicate
physical locations handled explicitly; two plausible candidates refuse rather
than using ctime/events or the first successful candidate. Zero valid candidates
permits no assembly, fresh array creation, or raw fallback.

After exactly one valid candidate, its bitmap/public reserved extents may be
read only under the existing named-version bounds/metadata geometry rules.
Raw candidate buffers, rejected payload bytes, their hashes and parser exceptions
containing bytes must never escape the private observer via logs, journal,
OVO/RPC, error messages or helper results. Return only the selected version and
finite validated public metadata/identity; canary tests must cover rejected
candidate payload and all public/error channels. No native device reads here.

The ensuing assembly proposal must still bind all replicas, common array/member
identity, clean/synchronized prerequisites, aliases, current absence/exclusion,
separate effects and unknown outcomes. Classifier validity is neither ownership
of an array nor permission to repair/force/stop/write or ignore remote effects.

Assembly source disposition after668: Linux6.8 MD start's fixed kernel
request_module(md-level-1) is part of the modeled owned start effect together
with buffer synchronization/invalidation and normal metadata bookkeeping.
There is no source-qualified process-free start route; both public start paths
reviewed reach do_md_run. Loaded RAID1 alone is not helper-absence evidence.
The concrete proposal must account actual host loader/config/module/udev profile
and completion/unknown behavior; qualification of a standard helper does not
qualify arbitrary custom install hooks. No explicit modprobe, setting changes,
new native test or assembly implementation is released by this disposition.

### Existing-metadata MD restore implementation release after670 proposal

Root read FULL concrete END work.md proposal after670. RELEASE its ordinary-only
nvme_md_restore v1/deferred intent, separate allocation → metadata selection →
each member → start → directory/alias → volume implementation, with these
source-based corrections and binding details. All source/fake tests and remaining
D2 matrix remain required; no native execution, completion or runtime acceptance.

1. Name the phase ordinary_md_metadata, never format. Allocation produces an
empty object whose observable state is clear (md.c4440–4475), not inactive:
no disks, raid_disks0, dev_sectors0, metadata none. Reading state clear does not
authorize writing clear. Later intermediate states are derived from the actual
acknowledged prefix, not one generic active-array observer. Never initialize
on-disk metadata, manually set geometry, write stop/inactive/clear or clean up
after uncertainty. Existing dangling alias is usable only under the exact
prebound symlink/name/absence rules in the proposal, never by alias name alone.

2. One native sysfs write means one actual send, including EINTR. Python3.11
os.write automatically retries interrupted calls (PEP475); it is unsuitable as
proof of this requirement by itself. Use a fixed non-retrying libc/syscall leaf
with qualified ABI, exact fd/buffer/count and errno/result, fake ABI tests for
EINTR/short/zero/error/late result, and no remainder loop or implicit retry wrapper.
Keep independently owned/pinned descriptors alive until the actual native worker
exits; any post-dispatch uncertainty holds the same resources and exact receipt.

3. Before transport completion arrayUUID/dev_t may be unknown. Reserve all known
stable target identities (NQN/namespace/host/portal correlation), protected alias
and selected kernel name before HARD/transport effects. After exact own confirmed
classification, atomically add immutable result-derived arrayUUID/dev_t keys in
the Service-first/current-read publication before ANY allocate/member/start.
No unreserved interval, plan replacement or invented initial UUID. Revalidate all
available classification/resource evidence inside owned stop BEFORE destroy;
fresh evidence cannot excuse a prior DISPATCHED/UNKNOWN owner. Current-read/paging,
lost publication and local gate rules from the proposal remain binding. Host
change/boot/etcd expiry is not remote I/O fencing or remote-effect settlement.

4. Full existing-metadata proof is required: exact complete roles, common static
identity/version, coherent events/resync checkpoint, supported bitmap flags and
bounded meaningful clean bits. Source-qualify bitmap v3/v4 bit-order/tail padding;
do not require every reserved/padding byte zero. No metadata/hash/key bytes in
journal, no fresh array from all-zero/unknown signatures, no degraded/forced
repair, and no write to freeze/clean as a trial. Kernel bookkeeping and fixed
module request are intrinsic parts of owned start as qualified above; report
actual module/loader/config/udev prerequisites and unresolved runtime limits.

5. Close the known next-consumer path seam for BOTH new restoration and existing
MD retention. Installed disconnect distinguishes /dev/md/ prefix; current direct
/dev/md0 or /dev/md_name CI rebinding is not a completed compatibility result.
Use the confirmed protected alias projection and prove the actual later owned
consumer; do not paper over it by declaring old direct-path behavior sufficient.
Preserve a currently valid exact alias when its full array identity is proved.
For missing alias, separately owned no-clobber directory/symlink steps and stable
parent/mount proof are required, followed by finite CI CAS. Never overwrite or
unlink a conflicting alias; an uncertain alias producer excludes other users.

6. Kernel start can trigger the qualified host's udev alias creation. The sealed
plan must explicitly derive the post-start alias case from its own confirmed
array identity: retain an observed exact alias when allowed by qualified host
profile/current exclusion, or publish an absent alias once. Unexpected/foreign
alias refuses. No free-form plan rewrite, trusting a name alone, or treating a
lost own publication as external success. If the selected udev profile cannot
support this relation, record the actual limitation before claiming normal-host
compatibility; do not fix it by a host setting change.

7. Keep active-array retention identity/health separate from absent restoration
cleanliness. Maintain the original single-namespace and one-replica raw envelopes.
All new schema/receipts/OVO/Service checks belong to the still-unreleased D2 atomic
bundle; never reinterpret older pending receipts or add arbitrary callback/path
interfaces. Full required controls in the proposal stand, including concurrent
owners, lost EACH phase/confirm, ordinary next Start and later disconnect.
Freeze/report/review comes only after the entire D2 scope, not this MD milestone.

### Candidate MD host-profile observer disposition after688

Root read author's concrete minimum producer proposal in message after688.
RELEASE bounded candidate-profile observer implementation and pure/fake tests:
actual Linux6.8/x86_64/page-size/boot and current root/namespace identities,
public loaded MD/raid1 state, actual modprobe_path and pinned resolved binary
identity, and fixed private kmod31 --show-depends -- md-level-1 observation.
This is source-bounded candidate evidence, NOT automatic host qualification.
Never substitute an arbitrary /etc attestation, ready boolean, config digest,
udev filename or container executable identity for the kernel helper's context.

The query must use a finite kernel-equivalent environment (kernel kmod.c:
HOME=/, TERM=linux, PATH=/sbin:/usr/sbin:/bin:/usr/bin), no inherited
MODPROBE_OPTIONS/LD_*/config overrides, shell, retries, install or insert action.
Reuse the private bounded/reaped transport with a finite local environment
selection if needed; do not expose arbitrary environment over Nova RPC. Actual
stderr must be captured and any stderr/error/overflow rejected privately. Parse
only the positive qualified MD/raid1 dependency graph; reject install, unknown
action/module and unqualified options without echoing, hashing or serializing
their text. Begin with no options unless an exact option is source-qualified.
Executable/namespace/current profile and graph are rechecked before HARD/start.
Loaded-state alone is not helper absence; -D deliberately ignores loaded state.
No process/sysfs/native device call is authorized for this local test run.

Linux umh.c establishes init-root helper execution, whereas privsep may run in
a container. Record the scope of what was actually observed; an unproved
different-root query cannot be presented as the kernel-helper graph. Exact
vendor/build/config/root equivalence and stable external host actors are
deployment qualification requirements, not facts established by these fakes.
Do not build a general kmod/udev interpreter or invent configuration changes.

Source event result: md.c5799 add_disk (genhd.c483 disk ADD),5817 MD-kobject
ADD; bind_rdev2486 and new_dev4632 add sysfs members/holders without an explicit
namespace-block CHANGE there. do_md_run6201 emits MD disk CHANGE, with additional
capacity notification possible. These are source-bounded observations, not a
claim every indirect kernel event has been enumerated. mdadm4.2 arrays.rules
marks empty clear/inactive arrays SYSTEMD_READY=0. With the actual expected rule
ordering this skips assembly.rules; final active array instead runs detail,
blkid and requests mdmonitor. assembly.rules has NO md-name exclusion: payload
identified as linux_raid_member can trigger nested incremental assembly. Do not
probe guest payload to manufacture absence. Monitor can execute alerts/move
spares, and AUTO -all is not universal when ARRAY matches. Keep these external
effects and actual rule/config qualification explicit. Observed correct alias
and own confirmed start permit only the already-released exact alias relation;
they do not establish that all external writers obey Nova reservation.

Continue durable phase/reservation and typed later-consumer implementation.
This release is not production enablement or acceptance of MD/D2 completion.

Loader grammar follow-up after696: kmod31 print_action517-537 emits builtin
name only when path is NULL and initstate BUILTIN; a nonbuiltin alias with
no path emits nothing. Loadable output includes a space before options even
when empty. Begin the source-bounded loadable MD/raid1 candidate graph; do not
claim builtin compatibility from an invented dependency list. modprobe --version
exits at900-904 before config/module probing, but after environment option parse.
First line and configure feature names/order are verified in source notes.
CC_FEATURE_APPEND macro itself was not retrievable through official web routes.
A strict five-signed-known-token parser is allowed as OUR supported candidate
format, not claimed universal verified output. Actual build/output compatibility
is UNRUN; unknown/private text rejects. This is not a gate on phase integration
and does not require a general interpreter or further macro lookup.

### Alias/directory representation disposition after716

Root read author's finite /dev parent + /dev/md directory + optional alias
proposal. RELEASE typed fixed directory/alias child slots, with explicit retained
(readonly observation) vs created outcomes; no fake mutation claim. Derive the
case from sealed initial evidence or own CONFIRMED start result's post-start
alias observation. An absent alias appearing later is not permission to adopt
an uncertain own publication or change the plan. Bind complete array identity,
boot/ns, pinned parent/object inode and actual mount identity; no foreign/dangling
overwrite, unlink, mknod, hidden retry or compensation.

The shared /dev/md parent itself needs durable current-read exclusion: different
alias names still contend on mkdir. A pending/UNKNOWN directory producer must
exclude another owned operation from adopting its result. Reuse established
directory/resource guards or a finite parent key; share only an already
initialized exact directory identity. Distinct alias/name keys alone are not
sufficient. This extends the already-required two-owner/shared-resource control.

For an absent /dev/md, RELEASE requested mode0755 and owner0:0 as the supported
ordinary udev-profile policy. systemd255 udev-node.c85 requests0755, udevd.c327-332
requires root/umask022. This is NOT universal mdadm CREATE-mode compatibility:
mdadm4.2 config.c185-196 has build-specific defaults and CREATE can override
uid/gid/mode. os-brick delegates to mdadm and supplies no independent mkdir mode.
Prequalify actual worker fsuid/fsgid0 (plus effective IDs), stable root-owned /dev
without SGID, and observed umask preserving0755. Read status; never temporarily
change global umask. Check resulting mode/owner/identity; mismatch after send is
UNKNOWN and retains resource, without automatic chmod/chown/relabel/cleanup.
Retain an existing qualified directory unchanged under its current policy.

systemd's mkdir-label also performs SELinux/Smack work; raw mkdir is not claimed
equivalent for MAC/ACL or custom vendor policy. These remain the explicit
security/runtime qualification row, not a ready boolean or host change here.
CPython3.11.15 POSIX os.mkdir(dir_fd=...) and os.symlink(dir_fd=...) are one
mkdirat/symlinkat call with no EINTR loop (posixmodule4368-4395,8404-8434), so
no ctypes wrapper is required solely for retries on this pinned interpreter.
Linux6.8 proc/array163-187 exposes Umask and fsuid/fsgid; /proc/thread-self/status
selects the actual worker. Keep raw status private and return finite fields.
Native ABI/source/fake controls and full durable phase integration still required.

### Shared parent across BDMs in one immutable Start/HARD plan after743

Root identified two MD BDMs with initially absent /dev/md: independent fixed
directory children would make the second reject the first's completed mkdir.
Root read author's concrete proposal and RELEASES finite sibling realization,
without changing the common phase shape or rewriting the sealed initial plan.
Only a preceding MD BDM in immutable start.volumes may provide directory identity,
from its exact own CONFIRMED ordinary_md_directory receipt/grant. Require same
sealed /dev base plus boot/namespace and initial directory=None. Transfer only
the directory identity, set credentials=None; keep the recipient's own link=None
unless its own confirmed start observation establishes its exact link. No sibling
link transfer, current-path adoption, newest-result heuristic or lost-send guess.
Multiple eligible preceding results must agree on directory identity and use an
unambiguous fixed lineage. The recipient's own confirmed start observation must
agree with the derived parent. Sibling UNKNOWN or same-process lost-confirm
quarantine prevents continuation even if the directory exists or DB reply was
lost. Add meaningful two-BDM positive/uncertain controls; native leaves stay fake.
This is within the earlier parent-exclusion requirement, not D2 acceptance.

### Fixed consumer guard and typed legacy-resume boundary disposition after752

Root read author's fixed reader proposal and source seams. RELEASE fixed OVO
reader with serving-host/cell/engine proof and Service-first paged current read,
bound to actual local Libvirt Host authority rather than instance.host. Original
owner refreshes before Invocation.run; worker receives only an exact private
Invocation/host/CI/resource permit, no caller ready boolean or worker RPC. Existing
unpublished OVO1.20/Service82 atomic bundle may carry this; no independent new
protocol support or PVS resize capability is authorized by this disposition.

A readonly refresh plus permit alone does not publish an in-flight writer. Root
read and RELEASES author's separate finite legacy startup-resume reservation:
immutable selected protected NVMe BDM set plus source cell and actual local host
published before resume dispatch, under Service/current-read. Use exact existing
resume grant/result lineage; do not counterfeit MD setup/array/classification
evidence. topology=None prepare_resume/materialize_resume return before volume
work; actual driver_resume returns False and reaches legacy _hard_reboot. Old
DISPATCHED/UNKNOWN resume rows must remain conservatively represented from their
protected request.bindings, even without the new template. No execution upgrade
of old NOT_SENT. Unknown/legacy selectors never mean no reservation. Durable
producer exclusion survives worker uncertainty/process loss; local lost-confirm
quarantine persists until exact owner settlement. Private permit lifetime is not
a substitute. Other unjournaled legacy writers cannot be claimed protected from
in-flight uncertainty solely by refresh; retain that as an explicit unresolved
row until their actual boundary is covered. Full restore/consumer scope remains
open and no runtime native test or deployment is authorized here.

### Legacy-resume shared-parent cross-kind exclusion after775

Root read the concrete v2 legacy_resume DTO in END work after773. No fake
boot/namespace/parent identity is correct, but this cannot omit the common mkdir
resource. RELEASE author's explicit typed potential-effect key
('md_parent','/dev/md') for every legacy_resume reservation. Cross-v1/v2 and
v2/v2 overlap must conservatively exclude regardless of NQN, alias, or whether
a new observer now sees a directory. This key states a possible effect, not
observed inode or readiness. Preserve existing v1-v1 exact initialized-parent
sharing separately, and never discard already known resource keys.

### Unscoped finite NVMe consumer reservation release after792

Root read all nine points of END task-5e1d2-work.md proposal after792, the actual
journal model, first-LUN admission and source/current-host distinctions. RELEASE
the proposed exact ordinary_nvme_legacy/version1 contract, fixed publish-dispatch/
confirm/unknown OVO methods, public footprint/correlation DTO, host reader and
original-owner synchronous context. This is exclusion around three already
existing fixed consumers, not new arbitrary execution authority, native one-write
proof, source CI identity, or a replay permission. No raw CI/encryption/key/hash
of private CI in the added contract. No worker RPC, no native work in SQL.

Accept explicit current/deleted/absent Instance correlation, including no Instance
row. Existing live row takes actual admission counter CAS without changing its
task/vm/host; deleted row is not resurrected. Zero in non-live cases is only the
required schema slot, never observed generation, and its discriminator must be
validated on every reader/transition. Query all matching UUID rows with a current
locking read; ambiguity refuses. An absent row does not waive retained topology,
same-instance open journals, or first-LUN conflict checks. Actual supplied project
and any retained correlation must agree. Never use destination BDM as source proof:
current_public_match means public correlation only; call_only adds all_host and
source-host mismatch never silently upgrades to exact source identity.

Quiescent topology may coexist with this exclusion-only ordinary NVMe receipt;
it is not a managed-resource execution grant. Active topology/open same-instance
operations refuse, including other admitted hosts; already owned startup/resume
and source-cleanup paths retain their own scopes and must not nest this producer.
Use actual local Host/CONF.host and verified cell/engine. Service first, current
own Instance if present, topology/journal, bounded host current read; never peer
Instance locks. Both first-LUN orderings and absent/deleted/current moved-host
cases require actual repository controls, not synthetic proof by no FK.

Accept one atomic publication+DISPATCHED transaction and no resumable NOT_SENT
path. Lost reply retains exclusion. Only exact original owner, same fixed action,
settled native lifetime and canonical confirmed result retire it. The result
states that the fixed existing call returned, never resource absence or verified
MD metadata. Distinct correlation slot avoids manufacturing a BDM UUID. Reader
must preserve old v1/v2 DTOs, feature-OFF pending rows and malformed/unknown safety.

Native integration has a concrete additional requirement before it can be called
settled: installed os-brick end_raid catches/retries Exception, and its chainer
can suppress BaseException with force. PrivsepTimeout is Exception; the installed
client timeout does not cancel the daemon. A normal connector return can therefore
hide an outstanding effect. RELEASE source-backed private per-invocation connector
and dependency copies (never mutate cached/shared objects), explicit tracked leaves
and local sticky abort before these catches. A private BaseException sentinel is
allowed only inside the client-side call stack, never OVO/privsep serialization.
It must become the fixed public conflict only at the owner boundary after UNKNOWN
is retained. It alone is insufficient: every suppressing chainer/next effect and
decorator link/unlink must honor uncertainty before acting and before return.

Record the actual reached seams and use finite, qualified local handling where
global decorators bypass the copied executor; no global monkeypatch or claim that
a shallow connector copy intercepts every effect. Cover copied LinuxSCSI dependencies,
encrypted link/unlink and internal rollback, force/chainer paths and direct native
seams, plus upper encryptor ordering. Source inventory and meaningful fake-leaf
controls must support each boundary. At minimum actual end_raid with fake timeout
and late worker, forced suppression, next-command/remove/unlink refusal and owned
resume reuse are required. Successful ordinary legacy behavior remains supported;
do not blanket-refuse NVMe or present this as typed later MD disconnect completion.
Independent restore and all other after779 rows continue. Runtime remains UNRUN.

### Shared-secret and upper legacy crypto release after832 reconnect

Root fully read the interim report after832, complete current resource matrix and
both pending proposals in END work. The transport error is not a new user gate.
RELEASE exact ordinary_nvme_legacy participation in the existing shared-secret
exclusion. Fully validate its fixed state/grant; unresolved connect/disconnect
reserves its known volume regardless of encryption metadata, or an explicit
host-wide potential-secret boolean when volume is unknown. Never invent a UUID.
Extend has no secret leaf in the selected _extend_volume boundary; retain that
scope distinction, not a claim about the later public QEMU/encrypted resize path.
Only exact confirmed result releases. Keep all old selector meanings, unknown
and feature-OFF behavior. Use bounded ordered primary current reads under Service
before BDM; known-volume set plus a separate boolean is approved. Include both
publication orders, unrelated volumes, null volume, terminal/unknown and old-peer
controls. No native work or peer Instance locks in that scan.

RELEASE proposed finite upper NVMe crypto helper: exact private permit/Host/current
CI, original-owner Cinder/key reads between settled native leaves, builtin-only
provider mapping and strict secret lookup/define/value/removal with no getValue or
implicit cleanup. Preserve existing selector precedence; strict NO_SECRET is the
only absence. UUID/usage/current identity must bind each leaf. No secret in Nova
RPC/OVO/journal/hash/log/exception or long-lived Invocation attributes.

RELEASE a dedicated typed local privsep crypto entrypoint and the proposed bounded
existing process runner's separate finite status-result mode. Default old runner
API remains unchanged. The entrypoint constructs fixed qualified commands, never
accepts arbitrary argv/roothelper. Return only a typed settled exit code from an
explicit finite set; no raw output/error. Timeouts, malformed/missing status,
overflow or unjoined process stay uncertain. A nonzero exit is not proof of no
effect and must not generally authorize repetition. Preserve process registry,
fork/late-worker quarantine and key confinement; fake daemon/channel canaries and
default API regression controls required. No new real process or device test.

Formatting policy: a completed open exit1 plus negative isLuks alone is NOT
format authority. Require the existing generic adapter's qualified identity-bound
zero-region evidence for the pre-existing legacy initialization branch, including
same selected raw resource, exact permitted reads and a fresh identity/evidence
check immediately before its one format. Existing mapping/recognized header,
unreadable/foreign/changed/unsupported data or any uncertainty cannot format.
Keep the direct explicit ordinary Start/HARD contract unchanged: missing existing
headers do not acquire a restore-time format grant. This reservation does not add
fresh formatting rights to startup/resume or managed restore. If actual caller
origin cannot separate that legacy initialization branch from restoration, record
the precise missing provenance and add a finite caller-bound distinction before
enabling format there; do not infer it from a CLI exit or call_only correlation.
One successful format permits only its qualified same-call follow-up open; failed
format/open cannot become a replay/cleanup branch. Zero-region evidence is not a
claim that the entire volume is empty. No blanket refusal of supported native,
NoOp, existing-header or plain crypto paths. Whole remaining after832 matrix and
original review gates remain required; no freeze/commit/acceptance here.

### Finite initialization origin: attach release / spawn correction after844

Root read the full finite private initialization-origin proposal END work after843.
RELEASE its exact live one-use driver/Host/PID/thread/instance/project/selected-CI
claim representation, optional private config-chain propagation and immutable
optional connect initialization audit sibling. Existing connect {} remains readable
and never gains format permission. The public audit field alone cannot execute
format; the matching live private claim/current grant/successful raw realization
and fresh qualified zero-region evidence are all necessary. Do not place the
claim or private CI in RPC, instance/driver globals, journal or logs.

RELEASE attach origin only at actual explicit attach_volume after its unchanged
reject_untracked/topology guards. Feature-ON unscoped attach stays rejected; no
new generic NVMe/scoped/LXC support is implied. Wrong/expired/reused claim or other
action cannot carry initialization permission. This remains the existing legacy
initialization behavior under stricter evidence, not a restore-time format grant.

Initial-spawn producer needs one concrete correction before source release:
driver.spawn is ALSO called by rebuild (manager3868), migration (7253) and
unshelve (7937), as well as actual initial build (2703). Unconditionally minting
inside driver.spawn would authorize restoration. Bind the producer to the actual
initial-build caller after persisted initial states; other callers keep default
None even if they enter the same driver method. Preserve other virt drivers' old
call shape. Root suggested a base no-op context hook/Libvirt typed override called
only at initial build, private kwarg only when typed claim exists, plus actual
current initial state/host/project/prior-launch checks at publication. This is an
implementation option, not mandated naming. Author must propose its minimal exact
producer/source proof before that initial-spawn addition; no user approval is
pending. Safe runner, shared exclusion, attach and nonformat upper crypto proceed.

### Initial-build producer correction RELEASE after847

Root read author's exact correction END work after847 and the actual four manager
spawn callers. RELEASE base ComputeDriver context hook defaulting to None, called
only at the actual initial _build_and_run_instance spawn site after the existing
BUILDING/SPAWNING save. Libvirt override issues the exact private per-call context
for selected NVMe inputs; optional private spawn keyword is sent only for a non-None
claim. Other drivers retain their old spawn call shape. No new spawn_initial
execution API or instance/driver-global mutable scope. Context exit revokes it.

The finite audit origin is initial_build, NOT spawn. Preserve existing {} records
without initialization authority. At publication require current nondeleted own
Instance with exact host/project, vm_state=building, task_state=spawning,
launched_at=None and no managed topology. These corroborate actual initial-build
caller provenance; fields/timestamp alone never mint a live claim. Rebuild,
migration, unshelve, generic spawn, LXC, repair and startup/resume remain default
None regardless of shared helper reuse. Attach origin retains its separately
released unchanged guards. One exact selected connection claim can be consumed
once; stale/foreign/changed/repeated/private-less requests cannot initialize.

Cover actual initial caller propagation and no-keyword base-driver behavior,
actual restoration callers/defaults, wrong DB state/host/project/prior launch,
private claim lifetime and zero-region/format timeout controls. Public audit plus
private claim still does not replace raw identity/header/zero-region evidence.
Safe native tests remain fakes; no real format, key, device or VM operation.

### Selected MD header readiness in owned upper consumer RELEASE after870

RELEASE the finite selected MD readiness witness proposed by author as a
prerequisite for an OWNED upper-crypto header leaf, not pure readonly retention
authority. Bind the successful private connector realization, exact selected
resolved block/dev_t and existing sysfs block+md object; require admissible
active/clean/read-auto/readonly state before and after the actual header open.
Checks must surround each actual open within the privileged helper boundary,
not only a distant caller check. Reject missing/inactive/changed objects before
opening where observed; do not deliberately open a stale/absent MD node.

Every open/read/close/helper call remains inside the current DISPATCHED scope,
existing MD gate and immutable resource footprint. Pre/post stat/sysfs cannot
prove absence of an intervening create/reuse effect. O_EXCL is not a solution:
Linux6.8 autoload/probe precedes its holder claim. Any drift, native error,
late/unsettled read or close failure remains UNKNOWN and refuses subsequent
crypto, format, cleanup or replay. No scan, assemble, fresh-MD producer or
configuration change is released. The existing retention observer remains
strictly no-MD-open. Retained current state is not historical CI provenance.

Reuse fixed header parsers/qualified zero-region semantics where possible, but
do not call their existing open blindly without adjacent selected readiness
checks. No blanket MD refusal: supported ready selected objects remain possible
inside the owned consumer. Kernel/config/autoload/partition events, all-writer
exclusion and physical device behavior still require runtime qualification.
Tests remain fake leaves only. All remaining matrix rows/review gates apply.

Readiness compatibility clarification: active-idle is a normal active state in
the selected Linux6.8 source and is included. Explicitly classify write-pending;
it is not absence. Existing active-state changes alone need not imply identity
change, but missing/not-ready/broken/unsupported evidence cannot authorize work.

### Fixed legacy seam corrections after877

Author's bounded correction for direct end_raid/disconnect dependencies is
within the existing release: private function globals tied only to exact installed
fixed method bodies, per-invocation strict stat/unlink leaves and existing outer
decorators/locks. No arbitrary caller callable/code, shared os/module mutation
or bypass of the owned consumer. Swallowed uncertainty must escape before any
next controller action and prevent confirmation, including force mode.

Selected external-close target requires finite kernel-name inventory for all
candidates including default, exact full name/UUID/kind and safe keyless single
crypt-segment/dev_t/slave relation to the selected source/raw input. Missing
mapper node does not prove kernel name absent. Existing safe ordinary_dm
observation machinery/ABI and key confinement apply; no raw table return/log.
This corrects the source finding that cryptsetup status0 may accept linear or
anonymous mappings.877 covers selector/typed command seams only. No activation
or acceptance until actual integrated positive/negative controls close these
findings. Other remaining work/source/runtime gates are unchanged.

Null-volume compatibility clarification after885: exact live permit/owner is
always required, but an actually missing volume UUID may skip secret lookup.
Keep the actual metadata getter; empty metadata is a no-op. Native secret
lookup/create/delete requires a valid volume UUID; never call by usage None or
fabricate a UUID. External-only metadata may execute under the existing private
consumer/hostwide potential-secret exclusion with the same exact resource/key
checks. No new global mutex. Cover actual missing-ID getter before activation.

### Marker consistency and existing LUKS family after897

Source-bound inconsistent-input refusal is approved for data.encrypted absent/
False plus explicit nonempty external frontend metadata in this ordinary NVMe
helper, after existing retained-secret precedence. Examined actual Nova/Cinder
callers gate metadata and cannot produce that pair. Do not claim all Cinder
drivers force True: supplied Cinder parser preserves explicit driver False.
No device_path-only extra-publication/marker/decoder extension is released or
needed for a synthetic contradiction. Normal encrypted=True remains supported.

Installed Luks2Encryptor inherits luksOpen without --type and changes only new
format version. Existing external LUKS mapping selection may therefore accept
actual observed LUKS1 or LUKS2, with exact actual full UUID/name/table/raw proof
and no actual-kind drift. Plain remains exact PLAIN. This does not weaken native
QEMU LUKS1 header validation or change the preferred type of a newly authorized
format. The extra lun_startup529 explicit metadata caller uses the scoped
storage driver where NVMe is rejected; it does not create a contradictory
ordinary NVMe input path.

Produced-format evidence correction after907: approved exact primary LUKS
magic+big-endian version signature enum in the new private local header DTO,
separate from structural validity. Zero-region proof requires signature None.
LUKS2 initialization requires observed primary LUKS2 signature after its one
format, and subsequent actual mapping format must equal that newly requested
format. Native LUKS1 retains full parser validation. Update all reached local
DTO validators/callers atomically; no persisted plan/old-row changes, and no
claim primary signature alone validates complete LUKS2 structure.


### Root disposition after913: finite outer uncertainty propagation

The concrete END work after913 proposal is released for implementation with
these source-qualified refinements; no user approval or new public capability.
Use fixed safe no-private-payload OrdinaryNVMeConsumerIncomplete (NovaException),
including selected LegacyCall enter/publication/dispatch/confirm/ack failures.
Preserve existing durable/local pending authority, even committed/lost publish
with no returned record; no fake journal or assertion of native execution for
prepublication refusal. Unknown reconciliation/gate-release errors must not
replace the safe public consequence. Never export the private BaseException.

Exact explicit attach/initial build cleanup exclusions proposed by the author
are required, including outer manager.attach_volume BDM.destroy, NopClaim.abort,
Cinder termination/deletion/unreserve, _cleanup_volumes delete-on-termination,
shutdown network cleanup, resource/Cyborg/Placement release and rescheduling.
Preserve host/node/vm/task/BDMs and claimed resources. Existing unrelated errors
retain their normal cleanup. No global host freeze or generic cleanup waiver.

Refine proposed build result handling: _do_build_and_run_instance returning an
UNRESOLVED sentinel inside existing wrap_instance_event would report event
success (EventReporter.__exit__ gets exc_val=None). Prefer preserving typed error
through decorated _do and converting only in outer locked worker to a distinct
nonterminal build_results.UNRESOLVED, with neither Placement deletion nor
success/failure statistics. Event/fault/notification reporting failures must not
replace this typed consequence and re-enter ordinary FAILED cleanup. Source
points: compute/utils.py EventReporter and wrap_instance_event; manager.py
wrap_instance_fault/reverts_task_state; exception_wrapper.py wrap_exception.
Implement the finite typed-only exception-preservation case, not an unrelated
reporting redesign. Verify actual wrapper chain, lost reporting results and
ordinary error controls before claiming integration.

No common activation until these reached paths are covered and remaining
restore/migration/source-destroy wrappers are inventoried. This release is not
D2 completion, universal caller closure, runtime qualification or a feature gate
change. Full after832 matrix and original parent review BASE remain binding.


### Root disposition after966: completed-transfer callback

After966 END-work proposal released: a fixed incomplete source cleanup after
actual JOB_COMPLETED does not mean the guest stayed on source. Publish actual
destination host/node/compute_id and new migration fields while retaining
migration_context, current task/status/progress and source allocations. Do not
drop context, complete migration, release resources or replay cleanup. Outer
_do_live_migration preserves fixed exception before generic ERROR/task reset.

Root read manager _post_live_migration/_post_live_migration_update_host and
_do_live_migration; object apply/drop context; RT _update_available_resource,
_update_usage_from_migration, _populate_assigned_resources and allocation-heal;
PCI clean_usage. Retained context feeds source old resources/NUMA and destination
new resources, while in-progress migration preserves PCI/Placement accounting.
This is source qualification, not comprehensive PMEM/PCI/runtime proof.

_get_compute_info actually selects the first node for legacy compatibility.
Qualify its returned node against actual migration dest_compute/dest_node and
matching instance/context migration identity when present. Never invent None
node/id or another node on the same host. Stage mutation on clone or equivalent
to keep failed save from masquerading as confirmed original-instance evidence.
One save only; lookup/save failure or lost reply preserves fixed safe consequence
and unresolved original/attempted destination evidence without rollback/retry.
Do not fabricate missing migration context. Tests include exact completed
callback, source disconnect failure, identity mismatch, failed/lost lookup/save,
retained context/resources, no later cleanup/ERROR reset, and ordinary behavior.
This is not a universal migration authority or replay/recovery release.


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


### Root disposition after977: failed fixed authority classification

END-work after977 startup/later-boundary proposal released, including its narrow
unreadable classification policy. After failed fixed lifecycle admission, use
existing validated actual-host/cell ordinary MD reader and local same-instance
quarantine projection. Matching v1/v2/v3 pending authority or local lost-ack
quarantine preserves OrdinaryNVMeConsumerIncomplete through callers. If this
classification is unavailable at that already failed boundary, retain the same
safe consequence conservatively; it grants no execution. Readable unrelated
lifecycle/other-instance records retain existing generic hold/error behavior.
No blanket conversion of every DeviceMutationConflict. Point-lock-only local
boolean query; no DB/RPC/native work under that lock.

DB require_legacy_unprotected distinguishes validated matching ordinary pending
before generic open-row refusal, without raw rows/RPC exposure or state/age-based
exemption. Fixed context covers missing/deleted/moved receiver; never use current
instance.host as source resource evidence. Test real pending publication -> new
later driver boundary/outer cleanup, lost publication/confirmation, OFF, fresh
reader and authority outage, plus unrelated ordinary behavior.

Same-bundle readiness proposal direction accepted, concrete caller map pending.
Current volume_secret:1 readiness in wire.qualify requires feature enabled, so
it cannot unconditionally qualify ordinary flag-OFF calls without changing its
meaning. If needed use a finite new readiness family on the EXISTING readiness
RPC in this unpublished atomic bundle, describing always-on ordinary consumer/
typed caller support. Do not weaken managed admission, invent native-worker RPC
or treat response/service floor as fencing. Both actual source and destination
pre-effect qualification must be mapped before common activation. Existing
uncached all-cell minimum can be inventory only: it skips missing/zero services
and cannot prove old processes exited or cannot return. All-writers rollout and
no old-source automatic compensation remain explicit deployment qualification;
unmodified old source cannot be made safe by new-receiver exception alone.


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


### Root refinement after995: early untracked-storage guard

Source storage_mutation.reject_untracked currently refuses feature-ON before
require_legacy_unprotected; this bypasses the released finite pending classifier.
Move the single existing authority check before the same ON generic refusal.
This grants no untracked admission. Known matching pending or unavailable authority
preserves fixed safe consequence; readable clear/unrelated preserves existing
generic rejection. Exact True is required for clear reply. Include caller-side
transport loss/malformed reply, which a DB-side exception handler cannot catch.
Do not broadly convert known readable unrelated DeviceMutationConflict. Keep
OFF/topology protection and ordinary-error behavior, no worker RPC or fake row.


### Root later-authority refinements and lock996 disposition — 2026-11-18

Previously messaged releases are binding: before Session admission check exact
local State.pending_instance(actual serving host, same instance UUID). A committed
confirmation with lost acknowledgement can leave no durable pending row, so an
only-after-failed-admission classifier misses the retained local quarantine.
This is a point-lock boolean, not a new durable reader or source identity.

require_legacy_unprotected may use a dedicated short writer/current locking SELECT
for finite exact-instance pending classification, including closed unsettled rows.
Keep this helper closed: validate/read/return or fixed refusal; no later Service/
Instance lock, publication or native effect inside its transaction. No reverse
journal-to-Service lock order. This is current classification, not lifecycle
admission/CAS or all-writer proof; SQLite tests do not qualify RR/Galera.

996 interrupted130 exposed real nested internal semaphore: outer terminate
utils.synchronized(instance.uuid) holds the same internal name as boundary's
lockutils.lock(instance.uuid, prefix nova-, external=True). Prefix changes the
external file only, not internal semaphore identity. No Session reached.

RELEASED minimal fix: change ONLY nonexecuting lun_startup.boundary to a distinct
instance-qualified admission gate such as lifecycle-admission:<uuid>, preserving
external=True and prefix. Preserve every actual native-owner UUID lock (receive
stop/start, metadata/initialize/resume/driver resume). No global reentrant lock,
caller-held flag, custom semaphore bypass, or fixture patch hiding the conflict.

Source proof read by root: boundary returns before native body; _admit_writer
owns the transaction; _admit uses Instance generation CAS before open/topology
checks and writes retained action in the same transaction. Native ownership and
first-LUN exclusion remain SQL authority. Explain in code that this gate only
serializes admission and is not native-effect exclusion or all-writer fencing.

Author regression: actual outer terminate -> actual driver boundary with real
UUID locks and finite deadline; pending same/other instance, OFF/ON/unreadable,
ordinary behavior controls. Revisit original ComputeTestCase.test_stop historical
hang selector. Do not relabel996 as behavioral RED/pass. New failures require
source diagnosis. Existing after832 matrix, common-activation hold and original
parent full-review BASE dd627dafe4ce5a95b1f0db7a2f5c56847021f6b8 unchanged.


### Root ordinary same-bundle readiness live slice release after1013

FULLREAD work END proposal at5424+, fixed helper/family and live source/target
slice RELEASED. Add ordinary_nvme:1 ONLY on existing readiness RPC6.7, provisional
atomic OVO1.20. Exact returned DTO {version:1, host:actual local host,
cell_uuid:actual serving cell}; strict int1, not bool. Actual LibvirtDriver,
existing serving-host mapping/current engine proof, short current Service>=82
read. API mapping reads outside SQL transaction; no journal write/native probe or
caller-selected authority. Other readiness families preserve feature-ON gates.

Caller requires exact DTO against validated actual source/destination and same
cell. Matching endpoint reply proves only responding code and current DB version
observation, never whole bundle/all writer drain/old process fencing or native
kernel/libvirt readiness. Existing default-false runtime qualification remains.

Live source: before event/disk/pre-live work, refresh actual Migration ID+instance,
verify UUID, live type, source=self.host,dest argument, project/current instance,
current same cell and preparing relation. Reuse existing Migration field earlier
only after correlation. Live target: readonly current BDM inspection then verify
same refreshed ID/instance/UUID/type/source/dest=self.host/preparing/current cell
before network notifications, connector, attachment_create or BDMsave. Received
object is correlation input, never RPC caller identity/source-CI authority.

Potential predicate is known nvmeof or unresolved volume connection_info; known
other supported protocol retains compatibility. No connector/discovery/realpath
or CI footprint authority. Local pending/lost-ack typed preservation takes
precedence over a readiness failure; no failed readiness grants native effects.

Source warning: _serving_host requires admin; actual manager live/pre_live do not
explicitly elevate. Preserve existing internal elevation and project/instance
validation convention; do not weaken _serving_host or accidentally reject normal
authorized paths merely because incoming context is not yet elevated.

Author controls: both flags; old conductor/unknown family/old RPC/Service81;
strict wrong host/cell/malformed/unavailable result; actual existing Migration
serialization and receiving chain; refuse before event/disk/connector/Cinder/BDM
native effects. All fake peers/leaves, no native tests. Keep source map's cold,
local pre-Cinder, asynchronous and cross-cell obligations explicitly open. This
release does not enable common unscoped producer or claim live-only gate covers
all callers. Original parent review and full after832 matrix unchanged.


### Root endpoint-policy refinement and reached task rollback consequence

ordinary_nvme endpoint reports current code/schema compatibility, not dispatch
permission. Root accepts author refinement: remove extra Service.forced_down
predicate from this fixed readonly compatibility helper and cover it locally.
Do not relax forced_down/owner predicates on actual publication/admission/native
execution. Scheduling disabled/forced-down state alone need not hide which code
answers a source-cleanup compatibility question; reply grants no cleanup right.

Root source trace END nvme-source-notes after1013 identifies actual destructive
cross-cell rollback on the already released fixed OrdinaryNVMeConsumerIncomplete.
The existing typed-retention rule applies to this finite reached chain as well:
TaskBase.rollback_wrapper; CrossCellMigrationTask and directly called completed
subtask rollbacks; FinishResizeAtDestTask inner source-state reset; MigrationTask
Placement rollback; conductor._cold_migrate outer task reset; cross-cell confirm/
revert rollback state changes. Preserve this exact fixed type before those generic
handlers, keeping ordinary exception behavior. No broad catch-all suppression,
new status/operation authority, blind success, skipped normal rollback or cell
mapping change inferred from an error. Retain both existing sides when outcome
is uncertain; successful transfer publication needs its separate actual proof.

Implement/tests may continue after current live slice without a new root/user
gate: actual TaskBase/nested task/conductor chain with fake remote leaf raising
fixed type, no completed-task attachment/image/DB destruction or allocation/task
reset, normal-error rollback control, and direct relevant rollback entrypoint
controls. Existing event/error-report wrappers must still preserve the fixed type
if reporting fails. This closes only finite caller consequences; cross-cell
pre-effect readiness and compute snapshot paths still require actual routing and
receiving coverage, and common activation remains held. Managed LUN cross-cell
support remains excluded by plan. Original whole-parent review scope unchanged.


Root added finite reached consequence site after1030: same-cell
manager.confirm_resize nested do_confirm_resize unconditional finally currently
deletes Placement/scheduler/stashed flavor after fixed incomplete from inner
_confirm_resize. Apply existing exact typed-retention rule here, with actual outer
control plus ordinary-error/success cleanup control. Read source note END for
cold prep's legitimately not-yet-assigned destination and phase-specific host
relations; no mutation to manufacture readiness correlation.


### Root six-phase cold compatibility and durable pre-predicate correction

FULLREAD END work5539+ cold phase proposal after1035 RELEASED. Closed prep/resize/
finish/confirm/revert/finish_revert table, same host allowed, selected prep node
separate from unset or stale Migration.dest fields, actual unique host/node/id
proof, project before elevation, same cell, no new wire/mutation/grant. Preserve
exact typed error through prep reschedule and final notification and all existing
finally scopes. API confirm leaves task None and status confirming; API revert
sets resize_reverting/reverting; source resize publishes destination Instance
before finish. Root source checked these producer relations. Use phase-specific
host/node/task/status and old/new flavor correlation, not live helper reuse.

Also include reached compute confirm_snapshot_based_resize_at_source do_confirm
unconditional allocation-finally in exact typed consequence work, with normal
success/error controls; this does not complete cross-cell readiness.

Root found real live pre-predicate gap: helper checks local State, then returns
on known-other/no-volume BDM before durable Reader. Existing DB guard_instance_write
124/_guard_instance_owner139 permits ordinary legacy lifecycle changes;
_invalidate153 keeps needs_reconciliation with DISPATCHED. Current BDM can differ
from retained source request or disappear. Fresh local State after restart cannot
replace durable same-instance classification. Author1036 reproduces events reached.

Do NOT solve by moving existing runtime.Reader unconditionally: DB
ordinary_md_reservations._read51 calls local_power.publication_barrier163, requiring
Service>=82 and touching the Service anchor. That would add a new code-version
precondition for readable clear known-other ordinary migrations.

RELEASED fixed classifier alternative: provisional OVO1.20 method, no execution
RPC; actual serving host/cell/engine via existing mapping proof OUTSIDE txn;
short current locking same-instance journal read ONLY, reuse/factor the existing
require_legacy_unprotected KINDS/full pending parser loop. No unrelated open-row
refusal, no Service floor, no later Service/Instance lock/native/publication.
Return closed typed DTO bound to version1/actual host/cell/instance_uuid and exact
pending bool. This bool classifies current exclusions only; it is not readiness,
admission/CAS/lifetime proof or effect grant. Missing/malformed/unreadable result
keeps fixed incomplete. Do not treat generic old-method conflict as proven clear.

Invoke after caller instance/project validation and local quarantine, BEFORE
potential early-return. Readable clear known-other path skips endpoint/Service
floor qualification. Potential NVMe still requires current actual endpoint82;
reuse returned verified cell rather than duplicate broad Reader scan when safe.
Controls: actual publish -> changed FC or absent BDM -> fresh local State ->
actual live caller refused; readable clear Service81/disabled branch continues
without capability check; same/other instance, malformed/unreadable and old-method
loss fixed. No common activation; cold/local/crosscell obligations remain open.

Classifier scope clarification: shared exact-instance KINDS loop spans that
verified cell, as require_legacy_unprotected does; do not restrict it to rows
admitted on the current serving host. Same VM can retain a source operation on
another host. DTO host binds the observing endpoint/current DB, not row ownership
or source CI. Every selected row uses full pending parser; result is only matching
instance pending bool, no unrelated-instance resource exclusion or owner rewrite.


### Root confirm-on-delete compatibility release after1058

Source verified API._confirm_resize_on_deleting2606–2641: same-cell synchronous
confirm uses current finished/confirming Migration while task is deleting or
soft-deleting. CrossCell ConfirmResizeTask._finish_confirm_in_target_cell also
explicitly accepts [None, DELETING, SOFT_DELETING]. RELEASE confirm-only task
set (None, deleting, soft-deleting), with received/current task equality and
all existing phase/status/project/destination/local-source/node/prior checks.
No broad task normalization. Require actual same-cell API->RPC->receiver control
for both delete tasks and unrelated-task negative. This is compatibility of
existing confirm entry, not completion of delete lifecycle ownership task5e4.


### Root local receiving readiness release after1058

FULLREAD author ENDwork Local caller/readiness proposal and exact manager
receiving entry bodies, Guard.issue/LegacyCall._enter, Session._native. RELEASE
finite local helper and listed initial-build/attach/swap/extend/unshelve/rebuild/
shutdown/delete entries. Exact actual Libvirt only; project/instance validation
uses ORIGINAL request context before internal elevation. In particular swap,
_attach_volume, shutdown, rebuild must not pass an already-elevated replacement
that erases the request-project distinction. Source cleanup/evacuate local host
is manager.host, never inferred from mutable instance.host. Passed/current BDM
values are only conservative potential selection, not old source CI authority.

Run prior exact-instance durable/local classification before potential. No-volume
and known-other clear skip Service floor; unresolved/new swap connection selects
finite local capability even when old protocol is known other. Prefer a fixed
local swap entry/helper over arbitrary caller-selected policy; no fabricated
NVMe CI/UUID. If moving swap's readonly BDM lookup before START notification,
preserve normal mutation/cleanup order after the guard. Missing BDM extend keeps
existing no-effect early return. Existing managed attach/swap/PVS scopes retain
their accepted producer contract; no nested ordinary reservation or NVMe scope
expansion. Helpers do not grant initialization, restore, evacuation or native I/O.

Original-owner LegacyCall must qualify exact actual owning libvirt driver/native
host and current conductor cell/Service observation BEFORE publication/Invocation
and native work. Guard private association must supply actual driver identity,
not a caller boolean or hypervisor string. Already-owned resume's fixed original
owner preparation may qualify capability before dispatch, but must not run the
unowned pending classifier against its own admitted row or duplicate LegacyCall.
No RPC from native worker; original owner/thread/PID and local quarantine stay.

Tests actual receiving branches before named Cinder/notification/BDM/native
effects, both flags, matching pending even changed/absent current BDM, clear
known-other and non-Libvirt, old/unavailable/malformed local conductor, authorized
project and foreignproject, unresolved swap target with old FC, retained scope
branches and original-owner capability ordering. Use existing real SQL/RPC fake
transport, no native operations. This scoped release does not activate common
unscoped mint or close crosscell/evacuation/full after832 matrix.


### Root cross-cell observation and routing release after1060

FULLREAD author ENDwork Cross-cell fixed instance observation and phase proposal
and actual source TaskBase/TargetDBSetup/PrepDest/PrepSource/FinishDest/Confirm/
Revert bodies, corresponding compute phases and docs. RELEASE exact proposed
query_ordinary_nvme_instance fixed readonly method, request/reply shape and
closed task/receiver phase map on provisional atomic RPC6.14. No new execution
RPC/global bump/table/flag. Original request project authorization precedes
elevation; exact response host/cell/UUID/project/version/profile/pending; no
secret/native/context blob. Profile observes exact actual receiver driver.

Current pending query covers local quarantine and full same-instance durable
rows even absent/deleted local Instance and before profile selection. No Service
floor for pure exclusion/profile observation; only actual Libvirt plus potential
volume selection uses separate ordinary_nvme:1 capability. Other driver profile
keeps its existing behavior after a clear observation; no Libvirt CI parser as
universal driver discriminator. Missing old probe remains fixed incomplete:
this is an explicit all-participant atomic-upgrade dependency, not compatibility
with unchanged old compute/conductor. Document that deployment boundary.

Conductor two-cell correlation and compute-local OVO distinction are binding:
changing context cannot retarget fixed compute ConductorAPI. Each peer RPC gets
its actual mapped transport/context and reply compare. UUID is common migration
identity across cells; IDs and copied compute_id/dest_compute_id are not common
node authority. Begin/target-copy target absence and finish-revert deletedtarget
are explicit read-only exclusion cases, never success/adoption/replay authority.
Root verified source stays post-migrating/resize_migrated at confirm while
target is finished/confirming; target finish starts pre-migrating/sourcehost
copy and updates actual dest after spawn. Use exact phase map, not samecell
helper reuse or broad status/task acceptance. Recheck observations before effect.

Responding process local quarantine + DB observation is still not all-worker
fencing, lease, CAS or guarantee against a later writer. Actual native producer
and resource gates remain mandatory and full all-writer/runtime qualification
stays open. Do not send probe/RPC from a native worker. Source/target pending
refusal must survive nested task rollback, target precheck conversion/finally,
source power conversion and reached snapshot-image cleanup. Keep normal error
cleanup unchanged; test actual routes, not only a synthetic helper exception.

Required controls are exactly author's two-cell/absent/deleted/profile/phase/
wrongroute/project/migration/lostACK/pending/normalerror set. Real serialized
ComputeRPC and actual distinct DB IDs; fake external/native leaves. No whole
crosscell runtime proof or common unscoped activation follows from this release.

### Root local detach entry addition after1060

Source _detach_volume8580 (line shifts expected) is used by public detach,
_cleanup_volumes and rebuild, plus managed scoped executor. Existing untracked
guard checks DB but not local lostACK; then START notification and native
block_stats/VolumeUsage.save precede driver consumer. Add released local helper
there AFTER untracked guard and BEFORE those effects for unscoped branch,
using actual BDM/original context; keep managed scope unchanged. Test actual
public detach->lookup->helper and clear normal/known-other behavior. No extra
new _swap/_init hook required solely for test-only direct calls: current source
shows _do_swap is their sole unscoped production chain, already released.


### Root actual cross-cell target connection correction after1085

Root FULLREAD setup cachedtarget context and new independently reconstructed
begin route. Actual _setup_target_cell_db creates _target_cell_context before
begin; begin did not validate that future writer context. CellMapping UUID alone
and identical copied node rows do not bind DB/transport address. set_target_cell
326–368 caches DB/MQ tuple by UUID only. _route must not infer current engine
from newly fetched mapping while set_target_cell can return cached connection.

RELEASE author's narrow correction: pass actual future target context into
setup's begin recheck, verify via existing _serving_host actual-engine/current
mapping proof; use verified target context for prep BDM reads. Each actual
route DB context used to read current rows needs same proof. Retain private
current mapping DB/transport identity in before/after observations, no public
URL/hash/log/receipt. No cache eviction, cache mutation, fallback transport or
connection retry. No claim of atomic lifetime route fence after observation.

Root checked Nova ClientRouter433–443 uses context.mq_connection, installed
oslo_messaging Transport111 retains _driver, BaseDriver339 retains _url. Fixed
source-pinned private MQ identity comparison is released with strict typed
TransportURL profile and complete fields. CRITICAL TransportURL.__eq__361–364
ignores query: compare transport, virtual_host, complete hosts and query.
Reject blank/nonstring mapping URL before parse, which otherwise falls back
to CONF.transport_url. Never repr/log TransportHost/URL: repr contains credentials.
Keep none/default profile explicit and bounded; unknown actual transport shape
holds, no permissive assumed match. Runtime MQ/DNS/allwriters proof remainsopen.

Require injected actual target-context/retained-UUID address drift before target
write plus query-only MQ change, positive current configured route, no secret
error disclosure. Author must record genuine failure before correction and
retain normal two-cell/otherprofile cases. This is scoped current route proof,
not new readiness service or native permission.


### Root common NVMe entry integration release after1117

FULLREAD exact ENDwork Combined affected verification1117 and finite common-entry
proposal, actual _connect_volume/_disconnect_volume/_extend_volume/public extend,
actual lower NVMe volume-driver entries, LegacyCall enter/exit/owned, attach_volume,
_create_guest_with_network, _lxc_disk_handler and Initialization/_Claim source.
Combined readiness/crosscell114/114 is scoped supporting evidence, not all-writer
fencing or old-peer compatibility. RELEASE exact proposed common mint sites in
this local atomic bundle; former activation hold is lifted for this finite code
integration only, not feature enablement/deployment or D2 completion.

Use actual Host Guard and reciprocal actual LibvirtDriver association, original
thread/PID and current capability before publication. Re-enter only each fixed
method after its installed permit; no caller callback, new execution RPC or
separate lower extend grant. Connect lifetime includes connector+upper crypto;
disconnect includes crypto/secret, existing multiattach decision and connector;
public extend includes lower result and actual upper QEMU resize. Existing owned
startup/resume reuses its permit without nested publication/gates/RPC. Preserve
current managed storage/PVS exclusions and non-NVMe behavior.

Initialization input through build chain is existing live Initialization, while
LegacyCall consumes one exact _Claim. Derive it only on new unowned connect before
CI mutation; re-entry must not consume again. Explicit attach alone may create
attach origin around its connect, exact unscoped NVMe plus valid volume identity.
No new origin for swap/restore/pre-live/LXC/nullable-volume; live provenance, DB
corroboration and existing finite zero/holders checks remain. No public request
can manufacture this capability. Private copied argument intent and realized CI
retain current separation; fixed DISPATCHED/UNKNOWN effect never replayed.

The two inventoried generic driver cleanup catches are within existing fixed-only
consequence release: attach_volume guest/metadata/save and _create_guest_with_network.
Prove reached failures then preserve only OrdinaryNVMeConsumerIncomplete, leaving
ordinary-error cleanup. LXC setup connect occurs before handler yield/finally;
no LXC format origin or broad cleanup waiver follows. Existing outer typed
manager/conductor paths and all pending/ACK reservations remain mandatory OFF.

REQUIRE proposal's actual common-entry REDs without preinstalled context, actual
DB/conductor publication, lower volume driver/private native seam and upper crypto,
fixed whole extend, connect/disconnect settlement, resume no nesting, initial-build
vs attach vs restore origins, missing/moved/deleted current instance cases and
actual source host, pre/postpublication failure, committed lost confirmation/local
quarantine and outer cleanup retention. Finite fake native leaves only. Historical
destroy_timed_out uses legitimate authority+lock fixtures, never a guard bypass.
No arbitrary unsupported resource refusal is completion of other matrix rows.
Full after1116 resource matrix, remaining plan, frozen affected selection and
original parentBASEdd627da independent review stay required. No COMPLETE/freeze/
commit/review acceptance from this release; no user gate is needed.


### Root finite ordinary swap lifetime release after1148

Root FULLREAD ENDwork "Finite ordinary manager-swap lifetime proposal after1148
(before edits)" plus actual manager _do_swap_volume/_swap_volume/_init_volume_connection,
Libvirt swap/_swap_volume, existing Cinder once adapter and typed swap save/copy
interfaces. RELEASE this finite private ordinary Libvirt caller integration with
all eight proposal points and following decisions; this is not typed MD teardown
release, public protocol expansion or runtime/whole-D2 acceptance.

Choose proposal3 positive BOTH-known-non-NVMe early completion: publish potential
exclusion BEFORE initialize/update, perform exactly one fixed discovery call,
then confirm a finite not_nvme disposition and receive matching owner ACK before
continuing the unchanged non-NVMe body with the SAME returned CI. No second
initialization/update on fallback/reentry. Missing, malformed or unrecognized
protocol is not a positive non-NVMe result. Discovery loss/error or lost
not_nvme confirmation remains potential UNKNOWN/quarantine and bypasses ordinary
compensation. Known normal non-NVMe errors AFTER successful release preserve the
old legacy behavior; test both sides of this boundary explicitly.

If either side is NVMe, the fixed private swap lifetime covers new connect,
actual Guest copy/pivot/configuration, old disconnect, Cinder success completion,
and actual BDM publication before final owner ACK. Original instance lock then
sorted two-volume secret gates then host MD gate; do not mint nested common
legacy operations or mutate cached shared driver/Host/API objects. Bind the two
exact private CI roles once from actual source/discovery; no creation/format
claim is supplied. Both UUIDs stay in secret exclusion and potential all_host/
md_parent footprint stays conservative across the complete lifetime.

New durable kind/phase is finite and original old rows remain unchanged. Include
current exact old attachment identity in public correlation (or demonstrate its
existing exact generation-bound equivalent) so old connection removal/own BDM
publication cannot select a changed attachment by UUID alone. Keep raw CI and
private-derived hashes out of this added journal. Current serving cell/engine,
owner thread/PID and actual reciprocal driver/Host checks remain mandatory.

Fixed same-grant BDM save is authorized as a narrow owner-write hook, bound to
current old BDM/IDs/admission generation, current exact dispatch grant, and
settled guest/Cinder outcomes. No global guard waiver, arbitrary writer callback,
replay after save uncertainty, destination-BDM ownership inference or external
execution API. Validate Cinder save_volume_id against actual supported migration
versus simple-swap result semantics, not just membership in an arbitrary list.

Implement the named inner catch/finally preservation and fixed one-call Cinder
leaves before relying on outer context normalization. Selected NVMe uncertainty
forbids every following effect/cleanup; ordinary non-NVMe continuation keeps its
existing rules after positive acknowledged release. Bound copy-ready observation
and use native effect tracking; no native-LUKS swap support addition. Qualified
other protocols must retain their existing behavior without declaring unknown
SDK/native dependencies proven. All proposal8 controls remain required with
external leaves fake; no native/sysfs/process/cluster operation authorized.

Sole author continues RED→fix→affected verification and durable evidence. Root
reads artifacts only; no duplicate implementation/tests. Full after1116 matrix
and later plan remain required; source-ready individual steps are not frozen
D2 completion. Original parentBASEdd627da and finalBASEfab4aa5 review gates remain.


### Root swap atomic save and stale-source correction after1158

Author source correction accepted: ordinary BlockDeviceMapping.save does not
itself invoke a generic journal BDM guard; do not describe it as guarded.
RELEASE one narrow fixed transaction that validates current Service/own
Instance/journal/old BDM and exact grant, writes the new BDM and CONFIRMS the phase
atomically after every native/Guest/Cinder effect is positively settled. This
avoids storing a private-CI-derived hash or a separate DB save/confirm interval.
Lost reply retains local exact-grant quarantine; no retry, replay or rollback.
Output remains finite public identities/disposition, not private CI or MD proof.

Root current-source finding: SwapCall captures self.old from caller BDM before
publication, while current _publish/_enter compare only public IDs/mountpoint/
attachment/protocol. Same IDs and same protocol with changed CI can admit stale
caller source. Before activation require exact ephemeral expected-old-BDM/private
CI comparison against the locked current row in publication (fixed extra OVO
argument allowed, not stored in added journal, no private hash). Recheck exact
expected old source binding in the final atomic save. Actual original Guest/XML
source identity is complementary, never replaced by ID/protocol correlation.
Author adds reached same-protocol changed-CI RED and fixes; no global BDM writer
hook/bypass is requested. Other release requirements remain unchanged.


### Root actual request-context correction before swap activation

Current private SwapCall.discover uses guard.reader.context for Cinder. Actual
LibvirtDriver498-499 builds that Guard with get_admin_context(), whereas existing
_do_swap_volume passes its original authorized request context.elevated().
Cinder _get_auth88-102 changes tokenless admin to _ADMIN_AUTH, and endpoint_template
uses context fields. Therefore using Guard context changes auth/project/catalog/
request routing; the current same-context fixture does not prove preservation.
Pass actual manager request context separately into the private fixed SwapCall,
use it for all Cinder/encryption operations, and keep the Guard admin context for
Nova serving-cell/journal observation only. Distinct request-project versus
Guard-admin regression is required; do not print credentials. This is an
in-scope preservation fix, not new permission or auth scope expansion.


### Root private swap source projection release after1185

Root qualified upstream libvirt v10.0.0 source/type/auth behavior; pinned files,
line anchors and SHA256 are END task-5e1d2-nvme-source-notes.md. RELEASE the
author's NEW PRIVATE swap-only source projection. Do not weaken generic
device_mutation.disk_replace/capture_disk_detach, old DTOs or journal validation.
This is a local compatibility implementation release, not runtime qualification.

Bind old source to the exact original private BDM CI plus actual live/config disk,
and new source to actual fixed driver-generated destination configuration. Before
the first Guest mutation, separate source-owned values from the unchanged
frontend: disk type; complete source and auth; driver format/metadata-cache;
source backing chain. Retain target, device, bus, address, alias, serial, boot,
readonly/shareable and all other frontend fields under the original per-scope
comparison. Copy changes source, not arbitrary frontend to new conf defaults.
Unsupported/unbound source constructs require explicit remaining qualification,
not dropping unknown XML or treating it as equality. Native-LUKS refusal remains
before connect; metadata lookups preserve the actual request context.

Auth may occur at disk level or inside source. Require one unambiguous exact
auth value, including nested secret type/UUID and username; reject duplicates,
unexpected children/attributes and altered auth. Do not use the existing shallow
_source child projection to erase nested secret identity. Libvirt retains an
internal diskElementAuth flag while replacing src, so current XML without auth
does not alone determine where the next authenticated source will be formatted.
The two source-qualified locations may normalize to the same exact auth value;
arbitrary auth disappearance/addition is never normalization.

Use source-qualified mirror shapes: format is explicit, mirror auth is inside
source, and live source indices are runtime allocations. For FILE copy mirrors,
libvirt10 additionally emits legacy file/format attributes: admit them only for
that source kind and with exact equality to the bound child path/format. Handle
mirror format metadata_cache explicitly when selected; no arbitrary XML waiver.
Validate indices as
bounded positive unique uint32 values and bind observed mirror identity through
successful pivot; persistent XML can omit the runtime index. Do not accept
index/source/format/auth drift, invent an index from CI, or require absent index
solely because the initial fake fixture lacked one. Existing ordinary_xml index
validation can help but does not itself traverse mirror graphs. Keep old and new
backing graph changes explicit, with no unknown new backing dependency admitted.

Controls cover actual RBD/file→NVMe and NVMe→RBD/file private configuration paths,
both auth locations, auth substitution/duplication, source type/format changes,
known backing-chain transition, indexed mirror/live versus index-free persistent
XML, unrelated frontend drift, loss and no second effect. This does not expand
the public LUN/PVS protocol set. Non-NVMe halves still require owned native-call
accounting and inner uncertainty preservation. Native SDK/compiled/shared-secret
qualification remains in the full matrix, not inferred from pure XML success.


### Root fixed undefine resource-preservation correction after1194

Root exact libvirt10 source finding: qemu_driver.c6477–6612 removes an existing
managed-save file when UNDEFINE_MANAGED_SAVE is set and unlinks local NVRAM when
UNDEFINE_NVRAM is set, EVEN for an active guest. Current private switch_guest
copies both destructive flags from the old ordinary helper. No firmware/save
removal authority is part of this fixed disk-source replacement; later XML
comparison does not prove these resources retained.

RELEASE narrow correction in the NEW private swap path: fixed KEEP_NVRAM, neither
delete flag, no fallback. Before undefine positively require the actual tracked
domain hasManagedSaveImage result to prove no managed-save image (exact supported
zero result); absent/malformed/positive/lost observation refuses before undefine.
Existing active/running-state requirement remains. Add reached Guest controls
for UEFI flag/resource preservation and managed-save presence/loss with zero
undefine/copy effects, then affected verification. Do not silently retain a
delete flag merely because original helper used it. Ordinary acknowledged
non-NVMe legacy continuation is outside this narrow correction. Source-qualified
state preservation/whole guest-profile obligations remain in the full matrix;
no native execution or production acceptance follows.


### Root superseding persistent-domain copy decision after1199

The preceding KEEP_NVRAM correction closes deletion but leaves another actual
undefine effect: domain_conf.c28434–28459 unlinks autostart and clears its flag.
Use the already supported, narrower fixed ABI instead. Existing
Guest.BlockDevice.copy accepts transient=True; pinned libvirt-domain.c11095+
documents that TRANSIENT_JOB permits copy on a persistent guest and that a
transient guest already has these job lifetime semantics. qemu_driver.c14156+
enforces the persistent restriction only when that flag is absent. This avoids
temporary undefine and its unrelated firmware/config/autostart deletion effects.

RELEASE and supersede only the previous undefine choice: call fixed
dev.copy(destination_xml, reuse_ext=True, transient=True) and NEVER undefine in
this new private swap path. No fallback to undefine, no restart/pause or retry.
Keep exact managed-save==0 precheck, original persistent/active state checks,
positive mirror and pivot proof, and one positively gated final define/config
confirmation. This does not change the existing acknowledged non-NVMe legacy
body or generic typed swap path. Source qualification does not prove real QEMU.

Adapt reached tests to assert exact COPY_REUSE_EXT|COPY_TRANSIENT_JOB, zero
undefine calls, retained NVRAM/autostart and no copy after managed-save presence,
malformed value or lost observation. Rerun the affected private-chain tests after
this change; keep previous1197–1200 outcomes as evidence for their then-current
code, not current final expectations. Do not grow an unrelated resource-restore
sequence when the fixed API can preserve those resources in place.

### Root finite SCSI crypto disposition after1215

RELEASE the concrete SCSI-specific proposal at ENDwork after1215 within the
existing single private SwapCall lifetime. It is required compatibility work
for the selected FC/iSCSI half, not a new public LUN protocol or a generic block
device waiver. Preserve NVMe/MD grammars and old sealed DTOs. New private local
version2 SCSI readiness/header evidence must bind exact CI transport projection,
twice-observed SCSI/partition/DM graph, selected path/link/resolved block/sysfs
identity. Native new-connect authority comes only from the actual successful
private adapter result; old removal comes only from the consumed protected old
role after proved Guest switch. Exact encoded os-brick link round-trip and
current mapper-to-raw relation must be demonstrated, not guessed from realpath.

Keep public entrypoints fixed and typed. Internal shared cores may use only a
closed private family selector; no arbitrary callback, command or path family
is transmitted through RPC. Every FD read/open/link/close recheck binds the
same readiness graph, mapping name/full UUID, device numbers and supported
table/cipher/options. Only the already-qualified one-effect process leaves may
execute. No format authority exists for swap, including zero-region headers;
native LUKS remains refused before connection as in the original swap flow.
No untracked encryption metadata/key call, no replay/cleanup after uncertainty.

Current source has an asymmetric unfinished case: generic upper detach does
not call permit.realization/header._ready, so old external-SCSI crypto can reach
close without a SCSI-specific raw proof even though new SCSI external attach
refuses. Close that path as part of this work, before claiming encrypted-half
coverage; any temporary unsupported branch must be explicit and remain open
until the qualified implementation lands. Plaintext/retained-secret/no-op
success does not prove external crypto.

Use proposed reached manager/adapter/Guest/atomic-BDM controls in both directions,
plus graph/transport/WWID/table/dev_t/link drift, wrong mapping/header identity,
loss of open/link/close, key canary and zero-region/existing-map refusal. Inspect
the actual new fixed FD/privsep/process boundaries with external leaves fake;
do not rerun unchanged broad suites per small step. Source/build/hardware and
remaining all-writer gates are still open and must retain their original matrix
placement, not be silently postponed or called satisfied by these local tests.
Typed MD destructive detach remains unreleased pending incoming-use proof.

### Root SCSI encrypted-result decorator refinement after1226

Confirmed exact installed os-brick utils.connect_volume_prepare_result298–347
uses global priv_rootwrap.link_root(realpath(raw), encoded_link, force=True),
then attempts forced disconnect on link error. Exact installed FC/iSCSI/base
and Nova volume driver bodies have no other encrypted readers. RELEASE the
author's narrow fixed private swap seam: pass encrypted=False only on the
private transport call copy to suppress that decorator branch; preserve the
original protected CI encrypted flag. Do not change shared generic adapters.

After actual successful raw adapter result, capture the SCSI v2 graph and
exact raw/encoded-link round-trip. Perform fixed owned no-clobber raw-link
publication under the same Invocation before upper crypto. Existing exactly
matching raw link may be retained only with its captured identity and fresh
recheck; foreign/broken/replaced target is not adoptable. No force overwrite,
generic callback/global monkeypatch or inner disconnect compensation. Loss or
partial result keeps parent UNKNOWN and forbids upper crypto and Cinder.
Reached decorated-connector test must forbid the original link_root path and
exercise actual fixed result/link loss and mapping/alias substitution controls.

### Root fixed old SCSI final-link hook after1243

RELEASE author's fixed private _AdapterScope final-link hook at existing
storage_adapters._complete_disconnect after positively confirmed
connection_devices_absent. Current generic branch otherwise reaches permissive
rootwrap.unlink_root. New hook is exact consumed old disconnect role/call/grant/
CI only; no nested or standalone teardown grant. Retain original encrypted-link
inode/device/mode/target witness, own settled fixed close result and actual
current mapping absence. Compare the SAME now-dangling symlink identity, issue
one fixed unlink and verify absence. No retry/cleanup or replacement adoption;
any ambiguity keeps whole parent UNKNOWN and prevents Cinder/BDM completion.
Raw graph cannot be freshly required after proven raw connection removal;
its earlier exact close/removal lineage stays private call-bound. Keep shared
generic adapters' default behavior unchanged outside the new fixed role.

Qualify no-op/back-end encryption separately: encrypted=True may yield a raw
os-brick custom link without a DM mapping or close. Do not invent a close result
or blanket-require one for that branch; if reached, bind its original raw-link
witness to the same actual removal and finite final-link step. Existing native
LUKS swap restriction is unchanged. Cover actual adapter old-chain terminal
ordering, link substitution/loss, consumed-role reentry and no-op disposition.

### Root private NFS graph refinement after1267

The already-released pure graph -> private swap XML projection may fill an
OMITTED old backing suffix only after validating the same owned graph against
the actual old path/format and every explicitly present prefix. Preserve the
raw observed XML/frontend; do not change generic descriptor/DTO semantics.
An explicit empty <backingStore/> terminates the chain and must not be expanded
to a nonempty graph. Preserve that syntactic distinction before _source's
absent/empty normalization. New destination graph must contain exactly one
node for existing full-copy flags; no new destination chain/SHALLOW authority.

Verified primary libvirt documentation (2026-11-18):
https://www.libvirt.org/formatdomain.html and
https://www.libvirt.org/kbase/backing_chains.html define empty backingStore as
the end of the chain/no further backing, distinct from metadata discovery.
Actual owned observer/mount lifetime and rechecks still await author's finite
NFS proposal; pure graph tests do not prove that integration.

### Root finite mounted-NFS lifetime disposition after1272

Read FULL six-point ENDwork proposal and output/restoration follow-up. RELEASE
points1–4 and their pure/DB/reached mounted-retention controls as the fixed NFS
half of this existing SwapCall. This does not release needed native mount or
last-user umount2 before the source decision for point5 below.

Use the proposed separate strict v2 potential-host-mount exclusion with actual
operation/host/instance/grant, never a fake path or directory anchor. Preserve
v1 DTOs and output. Include validated swap rows in the current paged reader;
make both publication orders conflict under Service-first locking before BDM.
No peer Instance lock, SQL/RPC under manager/point lock or worker, or exemption
for UNKNOWN/feature OFF. The existing local exact-grant lostACK quarantine must
be consulted by fixed mount readers as well; only the exact active own call may
exclude itself, never a copied record or merely equal instance/volume fields.

Acquire secret -> MD -> mount gate before manager use_count and hold through
atomic BDM/result + exact local ACK. Positive not_nvme finishes/releases before
ordinary continuation. No recursive call to unscoped mount wrapper under gate.
Use fixed same-invocation private role methods, not borrowed lifecycle/removal
grants. An actual shared current mount may be retained only from exact current
identity/export/options and correlated users/references; historical names or
ambiguous source are not sufficient for successful retained/Cinder completion.

Approve new ordinary_nfs_swap reference direction in NEW optional version2 swap
output: exact current BDM/volume/attachment, target and ORIGINAL retained guest
serial, source path/export/format, current graph top-file and mount relation,
own result. Never pretend original guest serial equals replacement volume ID.
Write exact finite schema before implementation. Atomic save corroborates it
against protected ephemeral CI and native result; no raw CI/XML/options/secret
hash in new output. Fresh restoration requires authoritative confirmed receipt,
current matching BDM public projection, actual guest target/source/serial and
current mount/graph. Reject ambiguous eligible receipts; historical mount ID is
not proof of current boot/namespace ownership. Local reference transition occurs
only after ownACK; post-confirm failure preserves local quarantine.

Recheck graph identity/control/backing/header policy at the proposed boundaries;
normal destination data/physical QCOW growth must not be mistaken for foreign
identity. Earlier private full-copy destination and explicit terminal rules stay.
Native LUKS restriction unchanged. External encrypted NFS/file-loop remains a
separate required compatibility row, not covered by unencrypted graph success.
Point5 needed mount/mkdir/last-user cleanup remains required, not silently
waived; root is tracing the pinned upstream helper rather than permitting the
generic mount wrapper or an unqualified replacement NFS kernel parser.

### Root mounted-NFS options observation after1285

RELEASE private retained mount option observation as specified at END
task-5e1d2-nfs-mount-source.md (Linux6.8 super.c/proc_namespace.c source read).
Capture exact current mount/super option fields and optional propagation tags
from the same fixed proc read, bound to pinned mount identity and graph. Keep
bounded, strictly framed original text; do not interpret as executable options,
discard unknown values, normalize/sort away information or put it in output/
journal/log/hash. Requested/configured options are a separate exact private
input: historical retention never promised argv equality to kernel show_options.
Fresh current comparison must still reject drift. Preserve existing public/v1
grammar via a private separate observer wrapper. This releases read-only mounted
retention observation, not any needed mount/unmount native effect.

### Root point5 finite directory/NFSv4-unmount source disposition

Read END task-5e1d2-nfs-mount-source.md for exact source and conditions. RELEASE
the existing fixed per-component directory ABI for actual NFS base/export hash,
and the positively NFSv4 last-user normal umount2 branch under the same immutable
SwapCall. Reuse parent-FD NOFOLLOW-only pattern, no held target FDs at send, exact
boot/namespace/unique mount/parent/graph/options/current users, no root/children/
propagation, no generic helper or fallback. Only settled own success plus exact
absence can produce old outcome=unmounted; all uncertainty preserves parent and
prevents Cinder/BDM completion. Account actual mtab/utab policy; kernel-backed
observation is not proof that a real userspace mount table needs no update.
Do not broaden this to NFSv3 or infer protocol from Cinder's generic nfs key.
Needed mounting, V3 mountd UMNT and its configuration/dependencies remain open
and required, not waived. This is candidate source implementation/fake tests,
not installed native readiness or deployment. Continue1–4 first as appropriate.

### Root normal NFS removal equivalent: V3 notification hold resolved

END nfs-mount-source.md resolves V3: actual helper ignores advisory UMNT failure;
it cannot certify server-side accounting/callbacks/fencing. RELEASE the same
fixed normal local umount2 for actual nfs/nfs4 with ALL prior exact last-user,
parent/namespace/identity/absence predicates. Intentionally omit mountd UMNT;
state final driver/runbook difference (server rmtab/showmount may stay stale,
optional mountd HA callout is not invoked). This is a safe local detach
equivalent, not a claim of identical utility side effects. No new RPC stack or
remote-server attestation is required for local release. Needed mount and local
mtab/utab policy remain open; no new NFSv2 mount/public LUN protocol scope.

### Root intentional mounted new-NFS resize transition after1319

RELEASE private one-use begin/confirm transition for the new NFS role only.
Bind exact immutable call.arguments.resize_to (GiB converted to bytes within
native/observer bounds). After pivot prove settled current live target/source
using existing Proof BEFORE resize; freshly validate same graph, policy and
private ownership. No shrink. Make the existing real Guest resize call once;
fresh post-observation must show raw physical_size or QCOW virtual_size exactly
target with unchanged identity, format, control, backing and mount policy.
Preserve existing stable_header qualifications for normal QCOW allocation.
Only then advance the private new witness. Do not exempt old NFS size changes,
weaken public graph grammar or accept arbitrary observed size. Failed call,
lost reply, drift, duplicate begin/confirm or inexact result preserves parent
uncertainty and forbids define/Cinder/BDM completion/retry/cleanup. Cover actual
manager path and one-call loss controls; no native execution is authorized.

### Root finite last-user/table profile release after1322

FULLREAD ENDwork candidate after1322; RELEASE that exact finite source-candidate
implementation and fake-ABI/actual compound manager controls. Supported positive
kernel-backed /etc/mtab link/proc identity; qualified default /run/mount/utab
profile with no override; pinned bounded read-only strict util-linux2.40.2
writer-format parser; no decoded exact-target entry, valid unrelated entries
permitted. This is not a universal parser or evidence of deployed build/root/
environment compatibility. Worker environment alone never proves a historical
writer's configuration. Keep native qualification explicit and incomplete.
An absent /run/mount requires pinned existing /run plus repeated exact absent
child. Symlink/nonregular/errors/oversize/malformed records cannot prove absence.

Root read util-linux2.40.2 lib/mangle.c: writer escapes space/tab/LF/backslash
only; parser must preserve correctly encoded other-target values. The upstream
reader accepts broader input, so document the finite writer-profile boundary.
Keep table bytes/options/attrs private, with identity/content rechecks around
the owned effect. Unqualified profiles or exact-target bookkeeping entries
refuse before send; no rewrite/adoption. Last-user normal umount2 remains bound
to exact own source, full current users/unknown exclusions, parent/namespace/
boot/unique mount/options, no root/child/propagating mount, no held target FD,
one normal NOFOLLOW syscall, no helper/mountd RPC/retry/fallback. Own settled
success plus exact terminal absence and stable parent/context/table required;
loss or post-send drift keeps wholeparent UNKNOWN and prevents Cinder/BDM
completion. Hold local resource exclusion through exact own ACK. Needed mount
and all other original compatibility rows remain required; no native execution.

### Root original-frontend association release after1343

FULLREAD ENDwork next-consumer proposal. RELEASE optional swap outputv3 with
closed frontend v1 (instance_uuid, bdm_uuid, current saved volume_id and
attachment_id, target, nullable bounded original serial) and optional existing
NFS output. Preserve v1/v2 history; no rewriting or source/path/new-CI-serial
heuristic. Both actual verified scopes must agree before first Guest change.
Absent serial is absence, not a globally unique identity; unique target and
fresh current source remain mandatory. Present serial uniqueness remains.

Release the proposed current host/cell authoritative receipt reader: current
exact BDM binding, validated CONFIRMED own grant, bounded history pages,
agreement of eligible associations, no newest guess. Current pending/local
UNKNOWN outranks historical association. Sealed Start/HARD input before any
stop, original-owner extend capture, separately sealed ordinary metadata-removal
association, unchanged binding.volume_id. Remove exactly one corroborated
tagged DiskMetadata; never all serial=None entries. No native subworker RPC or
raw XML/CI/source/auth hashes in public rows. Destructive MD/NVMe detach remains
HELD. Same-cell migration/new attachment must carry lineage explicitly in later
5f/5g; do not relax current-binding predicates or claim that coverage now.

Frontend extend publication refinement: RELEASE an explicit optional sealed
reference in the own extend request, preserving all old request shapes. Private
expected full current BDM remains an ephemeral OVO argument. Publisher checks
historical confirmed grant/association again under Service->own Instance->
journal->current BDM locks, exact current binding before granting its own
effect. Native permit derives only from returned own sealed intent, not the
earlier historical read. No native I/O/RPC inside the writer or native worker.
Cover capture-to-publication binding/attachment/pending drift and mismatched
returned association, with actual present-old-serial positive path.

### Root first explicit needed-NFS creation profile after1343

FULLREAD ENDwork seven-point proposal. RELEASE finite candidate implementation
and fake tests with the source corrections in END nfs-mount-source.md. Existing
mounted branches keep their grammar. Actual configured/CI -o inputs must supply
all required fields; no defaults invented. Numeric IPv4, explicit4.1/4.2, TCP,
sec=sys, rw, hard, port2049, explicit clientaddr/timeo/retrans only; optional
addr must equal export address. First timeo is an explicit multiple of10 within
10..6000; retrans1..INT_MAX. No downgrade/address fallback/helper/retry/cleanup.
rw maps to VFS flags0 and is removed from NFS data. Generic syscall type nfs
becomes actual nfs4. Supplied clientaddr is syntax-qualified, not forced local
interface matching. Unrestricted real-root fixed source+target AUTO semantics
skip fstab; no empty-fstab gate. Preserve proposed fixed absent/empty helper
configuration/.d checks and explicit build/root/environment qualification.

Postcondition requires actual selected version/TCP/sec=sys/hard/no soft flags,
rw, exact server/export/clientaddr/timeo/retrans; v4 absent port means2049.
Mountinfo NFS root is '/', devname uses reconstructed nfs_path. Preserve full
literal policy and safely extract selected fields without splitting quoted
LSM values. No duplicate/contradictory selected fields accepted. NFS client/SB
reuse can retain previous display fields; do not assume fresh filesystem IDs
or universal requested-string equivalence. First branch actual mismatch after
own call is UNKNOWN/retained, never adoption/cleanup. Broader shared-client and
alias equivalence remain required compatibility work.

Bind actual network namespace in this new creation witness as well as compute/
privsep mount epoch and credentials; kernel fc->net_ns selects the client cache.
Read/recheck only, no namespace switch. Kernel module/idmap/GSS/referral activity
is intrinsic to NFS mounting; sec=sys is not proof of no upcalls/processes.
Keep all proposed immutable grant, per-component mkdir, held prefix/parent/FD,
absence, no target/parent propagation, late completion, file graph and own ACK
conditions. No installed qualification, system helper build/config edit,
native execution or deployment release. Defaults/V3/IPv6/DNS/security/file
crypto and the full original D2 matrix remain REQUIRED, not waived.

### Root first addressed post-swap metadata selection refinement after1364

RELEASE the author's finite optional compute_volume_detach frontend reference
and frontend_metadata selector for topology=None/current Guest only. Root
FULLREAD actual _build_disk_metadata: serial is BDM.volume_id, not Guest
serial, and path is unset. _prepare_device_bus uses actual assigned address;
config.LibvirtConfigGuestDeviceAddressDrive.format_address returns None.
Therefore first addressed selector is actual PCIDeviceBus with a populated
canonical PCI address, not reconstructed SCSI/IDE coordinates. Closed selector
version/kind/address/tag, exact binding.tag, exact producer-equivalent bus and
tags=[tag], unique among full Guest disks and immutable metadata_before. Treat
the selected metadata serial as opaque historical payload. Never select by
frontend.serial, serial=None, tag alone, inferred path or guessed history.

Both actual source scopes must prove frontend target/serial under the existing
capture_disk_detach source/mode proof. The fixed new OVO seal wrapper uses the
same unreleased atomic object1.20 bundle, serving host/cell/engine checked
outside writer, then Service -> explicit current own Instance -> own journal
and full current frontend history -> existing exact BDM/seal in one writer.
Important: _locked itself starts with a plain _row read before instance_barrier;
acquire the own Instance barrier explicitly first so this does not open a
pre-Instance RR snapshot. Generic seal may repeat already-held locks; no new
peer journal lock after BDM. No native work/RPC in SQL or subworker.

Runtime scoped detach removes exactly the selected immutable metadata entry;
keep binding.volume_id unchanged. New disk_frontend_v1 mode has selected-entry
before/after hashes and exact CAS/merge against current actual metadata; every
unrelated entry and existing envelope remains as observed. Changed or ambiguous
selected entry refuses; old disk_target_v1 and historical intents remain read
compatible. Enforce closed mode/selector/reference relations in pure intent
validation, native scoped path and DB receipt/completion. Descriptor post-remove
check may use the proven original serial only when nonnull; target/source/alias
checks remain. No global deletion of serial=None or unrelated entry.

Addressless SCSI/IDE/other buses, absent metadata, offloaded paths and later
producer/lineage disposition remain REQUIRED separate compatibility rows.
No destructive MD/NVMe teardown release, native execution or final readiness.

Untagged boundary: tag=None normally has no generated DiskMetadata. Permit the
frontend association for source/post-detach checks while leaving metadata
unchanged; do not require a PCI selector or invent a [None] tagged entry.
The addressed selector is for an actual tagged entry requiring removal.
Include untagged preserved old serial and absent serial controls. This does
not waive the separate tagged/addressless/missing-entry compatibility row.


### Root finite PVS RBD resize source relation after1411

Genuine1411 reaches source mismatch after actual Guest+SQL swap. Release the
proposed dedicated capture_rbd_resize path only for PVS extension, keeping
actual per-scope baseline/full target hashes and generic attach/detach source
comparison unchanged. Fixed private selector, never serialized readiness flag,
caller callback or stripped substitute XML. Require exact current BDM, RBD
protocol/name/ordered hosts and selected target; qualified finite runtime
source index plus global index uniqueness; exactly one disk- or source-level
auth with exact username/type/deep UUID. CONFIG/LIVE indices may differ at
initial capture, but retained actual per-scope baseline remains exact through
extension. No new secret lookup/fetch/auth effect.

Root read original LibvirtNetVolumeDriver._set_auth_config_rbd and
LibvirtConfigGuestDisk.format_dom. Expected auth must be a fixed read-only
projection of that ORIGINAL producer on fresh config, privately snapshotted;
not inferred from observed XML or invented from incomplete CI. Enabled auth
with nonnull CI secret uses CI username/UUID; enabled with null CI secret uses
both configured rbd_user and configured rbd_secret_uuid, plus CI secret_type.
Disabled auth with configured UUID uses configured user/UUID plus CI
secret_type; disabled with no configured UUID emits no auth. Malformed inputs
must fail before host/Guest effect. Existing exact-source compatibility stays;
if finite new relation only covers raw profile, richer profiles remain required,
not silently declared unnecessary. Actual observed source/hash is retained in
baseline, existing current binding/source hash remains unchanged. Full baseline
check after native effect catches source/auth/index drift and retains UNKNOWN.

Add genuine1411 chain, wrong name/host/auth/deep UUID/index/duplicate target
before effects, after-effect drift and old exact-source controls. Continue
actual FC/iSCSI reverse chains using current installed adapter bodies. No
broader protocol, generic normalization, typed MD teardown or runtime release.


### Root restored NFS detach relation release after1422

Read seven-point ENDwork proposal after1422 genuine actual authoritative
restore -> normal detach key mismatch. RELEASE exactly that finite implementation:
outer removal v2 retains ordinary_nfs_bdm reference v1 for exclusion and carries
selected_swap exact original logical v1 reference + public finite graph_before;
private literal policy/users/removal-parent witness remains owner-local. No
Ceph reference version change, implicit kind alias, guessed serial or readiness
flag. Pure schema binds current exact BDM/source/export/target/format and
original serial to sealed frontend. Pending DTO v2 preserves selected ref,
ordinary v1 reference and actual own grant; old v1/Ceph forms remain valid.

Fixed frontend-detach publisher must collect bounded authoritative journal/
receipt history and all exclusions before locking current BDM, under serving
engine/Service/own Instance order. Do NOT call startup.mount_references literally
inside this writer: that helper interleaves BDM queries while traversing
journals. Compare complete selected logical ref, current binding and frontend;
DB never asserts fresh physical graph. Current-BDM filtering applies to confirmed
restoration, never to UNKNOWN pending whose BDM might already be absent.

Original-owner private adapter is minted only from exact returned sealed intent
and winning grant. Register local pending before Guest effect; retain original
manager/generation/point and whole native-worker lifetime through ACK. Prepare
from sealed arguments, not nfs_mount property that requires prior Guest removal.
Fresh graph/policy, actual both-scope source/target/original serial and complete
current-user inventory required before Guest change; same-mount peers require
full chains and old file/backing absence. Unknown stopped/cache inventory is
not retained success. Last-user preflight uses existing fixed inspect_remove.
After settled Guest detach, recheck same private evidence; use exactly one fixed
umount_owned or positively proved retained result, never generic shell helper.
Strict verify_removed parent/epoch/tables/absence after own return and before
Cinder/confirmation; no old-file reopening after release. Any loss/drift retains
UNKNOWN/pending and forbids cleanup/retry. Advisory UMNT omission unchanged.

Validate exact CONFIRMED own receipt/grant/output and private own result before
removing selected original runtime key, its nfs_swaps and exact old observation/
attachment. Preserve peers; retire pending last, no SQL/native under point locks.
Local failed advancement retains pending even if DB confirmed. Tests must reach
actual driver/Guest/fixed leaf/Cinder/BDM/ACK after fixed authoritative restore,
with fresh IDs and runtime index, shared/last user, drift/loss/pending/duplicate
cases listed in ENDwork. Diagnostic native marker is not completion proof.
Broader generic NFS removal, cache/stopped graphs and full matrix remain required;
no destructive MD/NVMe release or native execution.

### Root finite indexed file/block PVS source relation after1423

Accept capture_file_block_resize only for current NFS/FC/iSCSI PVS extension.
Expected source derives from existing pvs.source(current connection). Validate
global positive uint32 unique runtime indices and exact selected source type,
path/attributes/children; remove only validated top index from a PRIVATE
comparison copy. Preserve actual full root/per-scope target hashes/delta, exact
post-effect baseline and generic capture_disk_detach. Source-realistic actual
mirror/LIVE nonzero index, CONFIG absent cases required. The same relation may
be reused only in explicitly selected restored-NFS detach, not as blanket
normalization or inherited authority. Current fixture index-free positives are
valid evidence for their shape, insufficient for this qualified source shape.


### Root current-producer tagged SCSI metadata release after1459

1459 genuine ACTIVE serialized detach fails at PCI-only capture before Guest.
Original _build_disk_metadata emits serial=current BDM.volume_id while Guest
keeps original serial. _prepare_device_bus constructs SCSIDeviceBus but does not
assign address when drive formatter returns None; primitive data is {}, not
address:null. RELEASE exact six-point ENDwork proposal: closed selectorv2
{version:2, kind:SCSIDeviceBus, volume_id:current binding UUID, tag:current tag}.
Existing PCI selectorv1 and untagged behavior remain exact. No serial/path/tag
heuristic, old-serial substitution, manufactured drive address or new native grant.

Capture requires both actual Guest scope target/source/original serial and
selected target bus=scsi/address type=drive. Pure validate_intent must separately
bind selector volume_id/tag to protected current binding and selector kind to
selected full baseline delta target bus/drive. Current binding disk_bus None or
scsi only. Select exactly one current-UUID DiskMetadata BEFORE bus/tag filtering;
then require actual producer SCSIDeviceBus namespace/version/empty data and exact
tag. Duplicates with different tag/bus are ambiguity. Preserve opaque selected
payload with full entry CAS and all unrelated current metadata changes.

Retain disk_frontend_v1 result mode because it hashes full selected before/after
entry; new selection is explicit in sealed selector version, not reinterpretation
of old selector/receipt. Required tests in ENDwork include real producer/ACTIVE
FC, iSCSI/stopped, current UUID vs preserved/nullable Guest serial, duplicate/
malformed bus/tag, tampered protected UUID/target bus/drive, selected CAS drift,
unrelated entry preservation, stale historical refusal and oldv1 readability.
One affected selection after focused controls. Addressless historical stale
serial, IDE/USB/offloaded, migration lineage and whole matrix remain required.
Typed MD teardown remains held; no native execution or deployment qualification.


### Root explicit incoming attach lifetime release after1465
Root read seven-point ENDwork proposal and actual manager._attach_volume,
public manager.attach_volume outer destroy, both DriverBDM Cinder branches,
update_db finally/save, Libvirt attach/_connect, Initialization/_Claim and
LegacyCall publication/confirm lifetime. The described native-only completion
gap is source-confirmed. RELEASE this finite explicit unscoped manager attach
slice with all seven points and existing safety boundaries; implementation and
focused evidence remain the sole author's responsibility.

Keep these relationships explicit in implementation/report:
- Current API when device_mutation_enabled selects storage_mutation.attach;
its owned driver currently refuses nvmeof in _connect_volume. This proposal
covers the unscoped manager path. It does NOT complete enabled scoped attach
compatibility. Add that concrete routing gap to required matrix alongside
initial build/prelive/LXC/API-local-delete; no guard waiver or nested owner.
- Before any discovery, publish a current exact incoming BDM and preserve the
existing Service -> own Instance -> peer journal/resource -> BDM order. The
new kind/projection must participate in all authoritative readers, first-LUN
both publication orders, volume-secret exclusion, startup restoration and
local pending; old versions stay readable. No call_only incoming substitute.
- Same grant stages allowed CI/size state before Cinder in-use, stays DISPATCHED
through remaining effects, and confirms only against exact staged binding and
own settled results. Returned saved/confirmed replies are checked against
immutable operation and original-owner private state. Lost replies never mean
permission to redispatch; later decorator save only verifies the same result.
- Cinder discovery result is private and consumed once. The non-NVMe early
release requires positive supported protocol classification and exact own ACK;
malformed/unknown protocol, lost discovery or lost ACK retains potential hold.
No repeated discovery/connector construction to manufacture continuation.
- Cover each inner catch/finally before the manager wrapper can see it. A wrapper
that converts exceptions only after BDM compensation/finally is too late.
Private owner-bound routing is not a generic callback/executor or permissive
untracked bypass. Exact type/host/PID/thread/source checks remain.
- Direct Libvirt attach requires explicit incoming owner treatment; do not
present lower common connect completion as whole attach completion. Existing
initialization authority remains single-use under same parent, including crypto.
- Native Guest success includes positive both-scope selected source and retained
frontend verification; BDM/metadata/Cinder/notification loss remains incomplete.
The fake-leaf end-to-end tests must show pending owner at each actual boundary,
no compensation and no destructive peer admission, not just helper assertions.

Typed MD/controller destructive teardown remains HELD. Full ENDwork matrix and
whole original parent review requirements unchanged. Root will inspect source
and raw evidence without rerunning author tests or editing implementation.


### Root reached connector source correction after1479 (not a native grant)
Author selected fixed private NVMe branch within DriverBDM._do_attach after
one connector/discovery, calling original LibvirtDriver.attach_volume, actual
DriverBDM.save fixed stage and corresponding Cinder once terminal method.
This is consistent with released whole-manager lifetime: no selected inner
legacy compensation is reached; non-NVMe gets one-use same-CI handoff after
exact own ACK/gate close and retains original error behavior.

Before activation, proposal's "bounded readonly connector" assumption must be
corrected. Original driver.get_volume_connector calls installed os_brick
connector.get_connector_properties over unix_connector_list. Source read only:
- base113 returns multipath/enforce_multipath; RBD56 returns do_local_attach=False.
- RemoteFS67, local31, Huawei53, ScaleIO123, VMware67, StorPool103 return {};
GPFS inherits Local, ppc64/s390x FC inherit FC, actual platform filters apply.
- Existing scoped storage_adapters.connector_properties covers only qualified
Base/ISCSI/FC subset. It is not whole installed connector property parity.
- NVMeOFConnector.get_connector_properties791+ calls _get_host_uuid (findmnt then
blkid, source overlay special case), priv get_system_uuid (sysfs then dmidecode),
utils.get_host_nqn225+ and get_nvme_host_id245+. Both helpers interpret IOError
as permission to create; creators make /etc/nvme, write/chmod hostnqn/hostid.
HostNQN creation can also run nvme show-hostnqn/gen-hostnqn. Errors may be
swallowed into empty/None; a successful outer helper return is not proof of
settled inner effects. Existing ordinary_nvme_native._data bounded NQN path
belongs to lower connect and does not cover this earlier generic getter.
- LightOS get_connector_properties99+ unconditionally calls get_host_nqn again,
even if NVMe.nvme_present was false, then find_dsc (HTTP HEAD localhost fixed
DISCOVERY_CLIENT_PORT /metrics, no explicit timeout, catches errors as empty)
and get_ip_addresses (psutil.net_if_addrs, IPv6 policy/filter). Returns
nqn/found_dsc/host_ips when NQN exists; don't silently omit these fields or
RBD do_local_attach in a replacement described as ordinary parity.

Author acknowledged gap and will submit finite private getter boundary with
source/effect inventory before activating manager integration. Independent
AttachmentProof/same-owner stage/permit work remains authorized. No real getter,
CLI/privsep, native device or network call was performed during this root audit.


### Root finite incoming connector-properties disposition after1481
Root read full seven-point ENDwork connector proposal and installed getter
source. RELEASE the finite Linux/x86_64 private collector with all seven points,
including actual installed-collector parity using fake leaves and all stated
remaining profiles. No manager activation until its concrete foundation is
reviewed; independent Guest/stage/permit work may continue. This is a fixed
local producer inside the already published owner, not a generic helper grant.

Implementation/review conditions tied to the reached sources:
- Maintain actual collector field/merge order, Base flags, RBD do_local_attach,
NVMe and unconditional later LightOS NQN read. Preserve existing valid payloads;
root filesystem UUID output is not necessarily an RFC UUID, unlike the finite
system-UUID creation input. No implicit rewrite of an existing initiator/NQN/id.
- Positive optional-file absence is separate from EACCES/short read/parse/identity
or helper failures. Identity creation uses no-clobber only, parent and actual
executing namespace bound; a second creator/EEXIST cannot be adopted as own
settled effect. Need exact single write length, close/post observation and
explicit durability semantics; post-read alone is not power-loss durability.
Do not silently qualify missing-systemUUID random/show/gen fallback by skipping it.
- Fixed query argv and operands must be source-bound. In particular blkid's
operand is the validated findmnt source, never a free caller device/option;
missing executable/settled ordinary nonzero are distinct from timeout/lost/late
worker. Qualified process environment/intrinsic probes remain explicit limits.
No real commands/devices/privsep execution in local verification.
- LightOS HEAD must observe the original connector's network namespace and an
actual loopback destination; don't assume privileged worker localhost equals
compute localhost. Preserve reached IPv4/IPv6/response semantics within finite
profile, timeout/late effect never optional-negative. Close all own HTTP resources.
- Current pre-discovery exclusion exists before every collector leaf and remains
until exact own ACK (non-NVMe) or end of the selected whole attach lifetime.
One-use private collector result proceeds to original Cinder context exactly once.
Test missing setup, partial write, changed file identity, second NQN observation,
late/timeout process/HTTP, original non-NVMe continuation and no compensation.

All broader getter/architecture/generation/namespace/build qualification stays
in mandatory matrix until implemented/proven; do not shrink full plan or infer
production support from finite fake-leaf positives. Typed MD/controller removal
remains held; whole original-parent and final branch reviews remain required.


### Root fixed current-check release after1485
Author confirmed cached BDM gap. RELEASE finite provisional OVO check returning
only exact existing record/current binding under serving-cell and current
Service -> own Instance -> own journal -> BDM order. Verify exact revision,
owner, original grant, generation and original-before or exact staged binding.
No journal revision/dispatch/progress advance or fresh grant; private CI never
durable. If Service no-op anchor used, this is no logical state mutation,
not literally read-only SQL. No worker-thread DB reads or query in generic
_active nested worker paths. Original owner compares exact returned record/binding.

Invoke after potentially long connector/get-volume work immediately BEFORE
single Cinder initialize/update, before selected attach work, and before lower
connect/Guest entry after prior work. Known drift/read loss becomes fixed
incomplete before next effect, no compensation. Actual discovery->DB drift RED
and post-connect->Guest drift control required; a DB observation never proves
native source exclusion or closes pending API-local-delete/all-writer rows.


### Root internal connector-query transport disposition after1495
Root FULLREAD existing ordinary_crypt_process.run/drainer. RELEASE private
connector_query=True mode with exactly four qualified argv forms (findmnt,
its captured/validated blkid operand, dmidecode, nvme version), strict bool and
no input/pass_fds/custom environment/status_codes mixing. Return bounded private
stdout plus integer settled exit0..255 only after process is reaped and both
output streams EOF. Signal/timeout/overflow/spawn ambiguity remains conflict,
drain and retained capacity; no signal/retry/PID adoption/late success callback.
Existing bytes and crypto status-only modes stay unchanged. No new RPC accepts
argv: fixed connector leaf constructs commands and checks executable/source.
Positive missing executable is a qualified observation, never inferred from an
arbitrary spawn exception. Fake mode-isolation/argv/late-result controls required.

Source correction retained: canonical systemUUID identity creation is allowed
only where installed NVMe getter calls get_host_nqn(suuid) when nvme_present.
LightOS-only missing NQN calls get_host_nqn() without suuid, requiring its still
unqualified show/gen fallback; do not create a new DMI shortcut in that branch.

### Root identity-creation primitive disposition after1507
Root source/read-only review RELEASES fixed Linux/x86_64 libc openat/fsync/close
inside the already released finite collector only. Actual pinned CPython3.11.15
Modules/posixmodule.c confirms os.open/fsync EINTR retry. Its os.close is one
call with error propagation; PEP475 prose about ignoring EINTR is not accurate
for this implementation. Root corrected that initial PEP-based claim to author.
Source /private/tmp/lun-cpython-3.11.15-posixmodule.c SHA256
44520a72b98305cae02791885c6000417b906678f05d33b8a9087a2594eb4d43,
https://github.com/python/cpython/blob/v3.11.15/Modules/posixmodule.c .
Fixed literal names, held qualified parent, no-clobber open,
single full write, single close (ownership relinquished before call), file and
parent sync remain required; no retry/adoption/unlink/chmod/global umask mutation.
Use existing actual-thread credentials.umask and post-open exact mode0644 checks.
Sync return is a local durability request, not hardware power-loss qualification.

Concrete review finding after1507: own-created file final proof must compare
exact post-write identity/content, including mode/size/timestamps; current
dev+ino and stripped value alone accept same-inode chmod0600 or appended newline
after close. Author to establish behavioral RED, correct, and add scoped controls.
No native execution or manager activation authorized by this disposition.

### Root HTTP transport disposition after1511
RELEASE finite internal/fake transport with source-qualified ordered loopback
addresses, actual original compute network namespace, fixed HEAD /metrics and
Host localhost:6060. Preserve IPv6/IPv4 order. Retry a different address only
after an explicitly settled pre-request connection failure and own socket close;
never retry HEAD/send/read/timeout. Disable auto-open/re-resolution/tunnel/debug
when giving HTTP client an already connected socket. No redirects or body.
Require absolute monotonic whole-operation deadline AND total response bound:
CPython HTTPResponse.begin can loop over100 responses, and per-socket timeout
does not bound a trickling peer. Validate complete response framing; only settled
200 means found and complete other status means empty. Malformed/truncated/late
results stay unknown. Close response and socket even after partial response.
Real localhost getaddrinfo/NSS remains a separate dependency with bounded owner/
in-flight retention and namespace evidence; do not call it implicitly or treat
arbitrary DNS failure as known absence. Qualified fake candidates permit transport
work while resolver qualification is pending. Family-unavailable fallback and
broader NSS/build profiles remain required. No native/network/manager activation.

### Root blkid effect-inventory correction, before collector execution
Fixed argv transport support is not permission to treat its executable as a
readonly query. Actual original os-brick NVMe _get_host_uuid uses bare
blkid <root-source> -s UUID -o value. Pinned util-linux2.40.2 misc-utils/blkid.c
876 obtains default cache,986 BLKID_DEV_NORMAL,1004 blkid_put_cache;
libblkid/src/cache.c130 flushes and discards result; save.c104+ can mkdir,
mkstemp/chmod/fopen(w)/rename/unlink. Exit0 cannot prove those effects settled.
Bare original blkid collector execution HELD for concrete source-bound disposition.
No-persistent-cache alternative needs exact device/profile and value semantics;
-c /dev/null still fopen/write(null), lowprobe changes cache/probe behavior.
Independent HTTP/reader work continues; no new permission/architecture scope.
Primary https://github.com/util-linux/util-linux/tree/v2.40.2/libblkid/src .
Files /private/tmp/lun-util-linux-2.40.2-blkid.c SHA256
ef6ab874455f6899f3a3524bd3b56afc0daea77337ad10376c1ad05efcb57605;
same-prefix-blkid-cache.c SHA256
580a245ca42b7c46a3d64867b4f04d4d85eeae3c1a1ea907e2000607eeaeeaf6;
same-prefix-blkid-save.c SHA256
e00d4d39c5faa3c22a640b51613c7c56bf35e57ebeef89315ddbd90755d7ed77.

### Root finite findmnt refinement disposition after1522
RELEASE private fixed argv ['/usr/bin/findmnt','-C','-v','/','-n','-o','SOURCE']
in the new collector transport instead of bare original form; generic original
getter stays unchanged. Source-pinned util-linux2.40.2 -C sets FL_NOCACHE, skips
mnt_new_cache; libmount fs.c1584 returns before source canonicalization/tag reads.
Native target '/' still compares directly. Keep positional source-to-target
matching, no arbitrary command/options. Require qualified bounded complete
kernel mountinfo with unique literal root and no source alias original would
canonicalize to '/', actual executing mount/root context and unchanged before/
after graph; selected output must agree with that original qualified profile.
Only actual overlay output avoids blkid. Other roots/table fallback/aliases/
compiled dependencies remain required, no filename-hash-only qualification.
Source/fake tests only. Author may propose equivalent direct kernel-table
producer if simpler, but no silent original-source semantic change.
Primary https://github.com/util-linux/util-linux/blob/v2.40.2/misc-utils/findmnt.c
SHA25632046d6adae6eca5abeaad51ada1e87c04f50620fdf29f5b24e8a346abba0f7e;
libmount/src/fs.c SHA256
09626d0345a161050f6264b1d608f9cba93488ec48c9c80950c0d80656eb443d.

### Root pseudo-only overlay foundation after1524
RELEASE initial complete-table profile restricted to a literal finite subset of
pinned util-linux2.40.2 pseudofs list in libmount/src/utils.c301–366. Valid subset
includes overlay,proc,sysfs,tmpfs,devtmpfs,devpts,cgroup,cgroup2,securityfs,pstore,
mqueue,debugfs,tracefs,hugetlbfs,fusectl,configfs,binfmt_misc,nsfs,efivarfs,ramfs,
rootfs. fs.c750 classifies these;509 compares pseudo source by exact strcmp;
1586 returns before canonicalization. Reject EACH source literal '/' before
pseudo exemption. Require strict canonical mountpoints and unique '/' root,
root fstype/source overlay, held actual root/context and repeated full table.
No arbitrary source realpath/walking in this first profile. It is a FOUNDATION,
not realistic Kolla coverage: ordinary ext4/xfs/btrfs device bind mounts remain
required. Later source alias exclusion must use qualified bounded O_PATH/no-follow
components without block data open or implicit automount, with separate concrete
disposition. No invented filesystem-name exemptions.
/private/tmp/lun-util-linux-2.40.2-mount-utils.c SHA256
806206dc802d200b935c622f32bb8874d6e31e4c1255f6a5046f2d54608d0dc9.

### Root original executable-origin correction after1530
Single-path optional-negative fixed1530, but actual full lookup remains required.
Source: NVMeOFConnector.nvme_present directly invokes UNDECORATED custom_execute
in compute; dmidecode is inside decorated os_brick default get_system_uuid;
findmnt/blkid use default execute(run_as_root=True)->decorated execute_root.
LibvirtDriver.get_volume_connector supplies no execute override. processutils
uses env=None unless explicitly overridden, so PATH belongs to the actual
executing process; nova worker, os-brick worker and compute are not interchangeable.
Original root_helper argument is discarded. Qualify actual caller/worker source,
credentials/root/namespaces/PATH and selected program; do not infer equality from
similar containers or a local root worker observation. No real helper execution.

Pinned CPython subprocess1879 uses os.get_exec_path(env): None uses origin
os.environ; unset PATH uses defpath and empty entries mean cwd. posixsubprocess
706 loops execv/execve over all candidates, remembering first nonENOENT/ENOTDIR
failure. It is not first os.access(X_OK), and no shell fallback is involved.
Finite absolute/no-empty PATH profile may qualify prior positive absences plus
selected known binary/load profile; unqualified errors stay unknown. Complete
search alternatives/credentials/dependencies remain required. Capturing only PATH
is sufficient for this investigation; never dump secret-containing environment.
Source /private/tmp/lun-cpython-3.11.15-posixsubprocess.c SHA256
4406f6fbf442540141e621bc6c560d81490dd9a16f3159aaf5a17b847b032629.

### Root necessary companion os-brick boundary release after1532
RELEASE a local companion os-brick6.11.1 source/artifact as part of the same
atomic bundle. Actual oslo_privsep._entrypoint233 requires module prefix, so a
Nova function cannot legitimately impersonate an os-brick default entrypoint.
No prefix/__module__ spoof, monkeypatch or installed site-packages edits. Sole
author may prepare isolated source under /Users/dmitry/Desktop/cinder/work after
checking for existing source, pin immutable upstream/tag/provenance and compare
reached baseline with installed6.11.1. Root remains controls/review only.
Companion BASE, ordered patch, validation and checksums join final delivery;
no install/deploy/push/merge/new native execution authorized.

Fixed new os_brick.privileged observer belongs in actual os-brick default context.
Send concrete closed wire/owner/query contract before integration: no argv/path/
env/callback-taking RPC; bind worker incarnation and actual thread namespaces/
root/credentials, retain parent uncertainty after reply loss or worker restart.
Compute nvme-version, ordinary identity reads and caches remain distinct actual
compute-origin work. Missing companion/oldpeer must refuse before effects through
readiness; no default enablement or manager activation. All matrix rows remain.

Environment correction: ordinary_crypt_process fixed sanitized env differs from
original processutils env=None. Source-qualify relevant finite environment
projection per purpose; never infer equality from binary/PATH alone. Do not
dump/log/hash raw environment or allow arbitrary inherited LD_PRELOAD/plugin
configuration simply for legacy emulation. Initial observer can be prepared
independently; fixed executable dispatch still requires source/dependency profile.

Compute cache/read foundation also RELEASED: actual existing bool cache reused;
when None, fixed named sysfs nvme_core/parameters/multipath and proc
sys/net/ipv6/conf/default/disable_ipv6 readers with held no-follow parents,
correct filesystem magic, complete bounded read, actual compute-thread context,
positive repeated absence distinct from failure. Assign only after settled stable
read and unchanged None; cache drift refuses rather than overwrites. No arbitrary
path/helper callback or broad getter fallback, no actual native tests.

### Root closed companion observer contract release after1537
Root FULLREAD six-point ENDwork proposal and provenance. RELEASE initial no-arg
observe_origin and separate compute-origin producer/DTOv1 exactly proposed.
Future closed purpose/expected-origin interface is accepted design; executable
dispatch remains held under proposal point6 until source-qualified search,
environment and purpose implementation. No Nova dependency/import in os-brick;
fixed sanitized companion errors, no private values in logs/error text. Add
fork/incarnation regeneration and restart/old-worker refusal controls. Compare
actual semantic thread context without requiring same pool-thread identity.
Owner/readiness integration remains required; observer is not a grant/settlement.
Root verified tag object2b82cb76f3e90a3ac19bbd3d83b230067ec9ff18, BASE
eb1854e64363ebf9f6e435b3702182c693b7bf5a and independently byte-compared all10
reached baseline files with installed6.11.1: equal. No author test reruns.

### Root companion transport redaction condition after1537
Actual installed oslo_privsep.daemon._create_done_callback503 logs entire reply
repr at DEBUG before channel.send. Plain dict with private PATH violates the
no-private-log boundary despite no logging in companion itself. Serializer uses
msgpack.packb(use_bin_type=True,unicode_errors='surrogateescape') with default
strict_types; Deserializer use_list=False yields tuples for wire arrays, and
remote_call returns decoded object directly. No normal request-payload log found.
Root accepts finite private dict-subclass safe repr/str result wrapper only if
actual installed Serializer/Deserializer roundtrip plus daemon callback logging
tests prove redaction of a fake sentinel while preserving the closed payload.
Explicit tuple/list grammar/normalization; no broad logging disable/monkeypatch,
raw environment, pickle or private OSError text. This is a source-found condition,
not a production log-setting recommendation. Future query DTO/results need same
boundary. Required combined D2/final reviews include entire companion BASE..HEAD
in addition to the original full Nova ranges; no partial-range review shortcut.

### Root observer review and fixed resolver/search release after1546
Root source/raw/manifest review confirms1545 GREEN3/.002 actual fake-FD reader,
root and namespace controls, and1546 GREEN13/.006 companion module including
actual daemon error path. No native daemon or namespace access occurred.
Transport condition1542/1543 is resolved in finite1544–1546 controls. Installed
PrivsepLogHandler also formats getMessage and clears args before OOB emission.
Observer integration and private decoded-dict handling remain mandatory.

RELEASE fixed compute localhost resolver local implementation/fake controls:
actual socket.getaddrinfo('localhost',6060,0,SOCK_STREAM,0,0), original ordered
results, all validated loopback before HEAD, actual compute-thread NETNS/context
before/after. One bounded retained native-thread slot and absolute deadline;
start/timeout ambiguity retains handle, discards late result, parent UNKNOWN.
No retry, literal-address substitution, fork-handle reuse or NSS error=absence.
NSS/config/library and final owner qualification remain required.

RELEASE ENDwork finite executable SEARCH OBSERVATION only. Original actual
origin PATH/unset defpath, bounded absolute nonempty entries, exact order incl
duplicates. Held-root single-component O_PATH|NOFOLLOW walk; check each parent
filesystem before descent. Linux open(2) explicitly permits pinning an
untriggered automount without triggering it and fstatfs detection; readlinkat(2)
empty path reads held O_PATH|NOFOLLOW link. Use held-link target plus metadata
and current parent binding rechecks. Absolute target restarts only same held
root, relative target uses its containing directory. Preserve lookup order;
first profile may reject dot/dotdot targets, never collapse symlink/.. semantics.
Prior candidates require repeated ENOENT, all candidates absent for typed absent.
ENOTDIR/EACCES/non-executable/loader errors remain incomplete. Selected regular
root-owned non-writable executable gets bounded full bytes and identity checks;
no device dataopen, realpath/access shortcut or arbitrary path/command RPC.
Reject autofs before child lookup. Non-autofs is not a complete native-I/O or
dependency qualification; NFS/FUSE/overlay lower filesystems may block. Retained
NativeControl must own the entire observer lifetime before actual integration;
byte/component limits do not bound wall time. Purpose environment/build/loader
dependencies remain required before command execution; manager still held.
Sources read2026-11-19: https://man7.org/linux/man-pages/man2/open.2.html and
https://man7.org/linux/man-pages/man2/readlink.2.html.

### Root fixed resolver source review after1554
Root read full resolver plus affected transport/tests and raw/manifest1551,
1552–1554 without reruns.1549 duplicate ordered-address defect and1550 boolean
socket-kind defect resolved in1551 GREEN18/.234. New root finding: final owner
checked mutable caller DTO while worker checked private snapshot.1552 genuine
FAIL1/.138 ->1553 GREEN7/.171 fixes final check to same private entry origin.
1554 GREEN9/.183 adds actual original native Thread blocked in fake NSS through
caller timeout, capacity1 refusal of second dispatch, late result discard and
retirement only after thread completion; start-then-raise ambiguity also retains
handle without replay. No actual DNS/NSS/network/context observation. Finite
resolver review has no further concrete finding. Continue released search;
runtime profile, single-owner collector and manager integration remain required.

### Root search review1560 and direct worker overlay equivalent release
Root full source/tests and raw/manifest1555–1560 reviewed, no author test reruns.
1558 genuine changed caller PATH selected alternate executable;1559 freezes
before validation/mapping/derivation.1560 GREEN9/.015 adds relative/unset PATH,
malformed entries/wrong purpose, selected content/context drift, loop/shortread.
All filesystem leaves fake. Search is observation, no executable authorization.

RELEASE fixed os-brick-worker root_overlay(expected_origin) as safe equivalent
finite original _get_host_uuid branch. Already-reviewed complete held pseudo-
only mountinfo, exact unique root source/fstype overlay and no source '/' prove
literal overlay under source-qualified default kernel-table interpretation.
Direct observed overlay means original getter's None result without launching
findmnt or blkid; explicitly document algorithm equivalence, not CLI execution.
Verify actual os-brick worker origin/credentials/root/mount namespace; map
calling-thread mountinfo to original child /proc/self table. Unsupported/error
never returns None/absence. No table fallback, caller path/argv/env or implicit
Nova-worker equality. Prefer shared fixed parser/observer and Nova delegation
instead of duplicated implementations where practical; no Nova dependency in
companion. Broader block-bind/default-cache/custom tool profiles stay required.
NVMe version/dmidecode still require genuine selected-program/query qualification.
No manager activation or general command grant follows.

### Root fixed file/interface/FC dispositions after1577
Root read full fixed-reader and interface code/tests plus raw/manifest evidence
through1577. Initiator mixed-FSUID issue closed by initiator-only root UID quartet
(1576 FAIL1/.003 ->1577 GREEN9/.026); DMI direct-read keeps actual worker profile.
Source: Linuxv6.8 security/commoncap.c873–874 resets fsuid/fsgid on exec. Four-module
companion+Nova affected1570 GREEN77/.480 predates this focused fix; no aggregate
unique-test or full collector claim. Interface expected bool is now compared to
actual compute_flag('ipv6') before original psutil call and actual cache after;
1573 FAIL1/.146 ->1574 GREEN3/.150 ->1575 GREEN11/.202. Native lifetime/compiled
psutil and common owner integration still required, not a bool readiness grant.

RELEASE ENDwork finite FC proposal after1577: actual compute origin, separate
WWPN/WWNN observations in original order, fixed held sysfs prefix/class links/
canonical directories, complete bounded enumeration and 3attrs, exact Online
projection, no sort or implicit partial/empty result on error. Internal Reader
factoring may support fixed compute origin; public worker endpoints must retain
osbrick-only validation. Root independently checked CPython3.11.15 glob wrapper
and pinned posixmodule scanner, Linuxv6.8 fc_host class and classdev parent/name.
Exact observed ../../devices/.../fc_host/<samehost> relation required; do not
infer all paths match from source alone. CPython scandir duplicates FD and
rewinds on close but ignores native closedir result. Python close(None) is not
proof that hidden C close status was zero; own FD errors and actual runtime
qualification remain explicit. FC port-state read may call a driver callback;
sysfs magic does not prove absence of hardware work. NativeControl must retain
the complete read lifetime. No native calls or manager activation authorized.

User base-OS/version clarification is pending for genuine nvme CLI package/build
mapping. Independent readers/identity/orchestration continue. Source research is
task-5e1d2-nvme-version-source.md, reference-only, not a deployed build assertion.

### Root disposition after FC1581
Fullread FC source/tests/shared Reader; raw/manifest1578 missingmoduleERROR2/.001
->1579 GREEN11/.043,1580 GREEN7/.039,1581 GREEN90/.557 verified without reruns.
No remaining concrete finite FC finding; hidden native closedir and driver-read
lifetime qualifications retained. RELEASE all three ENDwork identity bridge
stages observation->creator->owned bridge. Original selected-file compute read
and osbrick creator origins confirmed in utils.py227-263 and privileged/nvmeof.py
33-140; actual NVMe and separate LightOS caller order confirmed. Cross-origin
boot/root/mnt/parents with independent creds/incarnation; exact hostid newline;
shared fixed no-clobber core, no obsolete root-only dual-file integration route.
Query provenance and outer owner authorize creation, never bool or existence.
Lost/late result stays unresolved; no manager activation or unsupported fallback.
Proceed between these released stages without ceremonial root checkpoints.

### Root handoff disposition after1625
Root fullread collector/Owned/AttachCall handoff and fixed-reader fixture/tests;
raw/manifest through1625 verified without repeating author tests.1625 stable
affected GREEN84/8.733.1621 unstable-source fixture diagnostic remains excluded
from acceptance;1622 is its stable replacement.1623 last-current incomplete
publication regression was genuine and closed in1624 with local post-RPC check.
No concrete finite handoff finding remains. Actual same AttachCall collects and
consumes once before both Cinder branches, retains pending on lost results, and
rejects foreign/substituted consumed results. This accepts only the stated fixed
fake/source profile; manager, genuine CLI environment and original matrix remain
required. Do not rerun the unchanged passing selection or activate manager.

Next original-matrix local-delete row is in read-only proposal stage. Root source
inventory task-5e1d2-local-delete-source.md records public _delete effects before
_local_delete, current guards, and their limits. Give exact entry, transaction/
lock order, effect span and preserved legacy positive before implementation.
An early pending classifier is refusal only, not durable first-admission
arbitration or settlement. Service down/changed task_state cannot authorize
cleanup of pending physical work. Do not silently implement full later5e4 here.

RELEASE after reading concrete ENDwork proposal: implement ONLY early mapped-cell
pending refusal with current actual mapping/engine/project validation and closed
ordered journal projection, before every _delete effect. No Service/flag floor.
No-cell/missing mapping remains original legacy flow outside this partial slice,
not a clear DTO or cleanup permission. Preserve its unchanged positive control.
Read-only BuildRequest producer evidence does not release a new winner hook or
prove legacy/no-cell/cross-cell universality. First-admission lifetime interlock,
local lost-ACK exclusion and whole local-delete matrix remain required.

Root disposition after1638: bounded mapped-cell early refusal source/tests/raw/
manifest reviewed, no concrete finite finding.1636 stable affected GREEN116/6.238
including real DB/public pending and clear controls, actual common/swap/incoming
publishers, original legacy delete routes and OVO hash. Provisional1.20 actual
hash97c0f737e7a0b172ae96f448de665b1f. Intermediate fixture/hash failures retained
in1628-1635;1637 unused test import removed,1638 compile8 +F/E9/W6 +tracked diff
check passed. Real DB controls use serialized OVO with compute SQL disabled and
sync tpool; all external effects fake, no concurrency/backend/native proof.
No further unchanged rerun. Next proposal must map remaining lifetime admission
to the one prepared5e4 contract and its exact dependent producers; do not relabel
this bounded classifier as full delete admission or close the original matrix.

### Current IDE/USB metadata release after1638
Root read full six-point ENDwork proposal and actual producer/descriptor source.
RELEASE closed selectorv3 for current IDEDeviceBus/USBDeviceBus UUID/tag only;
PCI1/SCSI2 unchanged, output mode disk_frontend_v1 unchanged. Actual original
producer bus data{} (address unset) is distinct from full actual XML address.
Bind exact protected binding and baseline target/bus/address family; unique UUID
before kind/tag, full selected-entry CAS and unchanged peers. No old serial or
tag-only heuristic. Existing _serialized_address retains dotted USB port, and
removal captures existing full hashes without synthesizing a runtime alias.
First actual serialized receiving positives use STOPPED/config IDE and USB,
valid pre-existing controllers/occupancy in source XML, preserved old/nullable
Guest serial and original _build_disk_metadata. No new stop/controller action
or native running-IDE claim. Promised meaningful negative controls and one
affected selection required. Historical/offloaded/migration/runtime variants,
full D2, manager and destructive MD release remain open. Proceed through released
steps without additional ceremonial checkpoints.

Root USB correction release after1640: actual Guest.get_disk loses USB address
through generic config roundtrip, causing check_detach_configuration failure
before Guest effect (1640 is11pass/12, not GREEN). Root read exact trace and
source; RELEASE author's private stopped selectorv3USB route only. Fresh owned
inactive full XML, exact protected target, duplicate/current-before/raw selected
checks unchanged, private subclass returns deep-copied actual disk DOM. Existing
Guest/native scope sends once; initial absent target conflicts, final complete
removal proof precedes backend. No global parser or comparison weakening. Test
exact transmitted address/alias/peer preservation, fresh drift and committed
one-detach loss/no cleanup/replay. Running/unqualified/historical rows remain.

Root precision after1645: generic target_v1 check_before compares selected
target/domain, not whole config. Controller drift control genuinely reached a
completed detach. The released private observed stopped-USB route must compare
fresh _ordinary_hash(root) with sealed ordinary.scope_hashes['config'] while
target is present, before returning private DOM/send; do not modify generic
target_v1 behavior or absent-target post-send observation. Author may finish
paired controller negative/USB positive/loss, one affected selection and static
checks.1643 alias and1645 missing copy were fixture faults, not product defects.

### Forward current metadata refresh release after1652
Root read seven-point B proposal in ENDwork and historical source note. RELEASE
optional server-generated immutable selector+selected-entry hash in existing
swap correlationv2, current Extra after BDM lock, actual owned before-copy
Guest/source/bus/address plus fresh metadata corroboration. Fixed atomic save
updates selected serial only to actual save_volume_id with BDM+outputv4 receipt;
full selected-entry CAS, unrelated peers preserved, destination UUID collision
rejected, Cinder migration same-ID no-op. Captured candidate+swapped MUST usev4;
v1-v3 downgrade cannot skip refresh. v4 requires candidate. Original not_nvme
continuation, untagged/PCI/initially unavailable candidate remain no-refresh;
captured-then-drift cannot silently become unavailable. All old records remain
readable without inferred metadata origin. No new consumer lineage chain or
native bus grant. Author executes proposed meaningful RED/actual chain and
negative/atomic/loss controls, one affected selection/static then evidence ledger.
Original already-historical/offloaded/migration/remaining matrix still required;
no new manager activation or destructive MD/native readiness authorization.


### Root next query step1 release after1675
RELEASE separate exact local NVMe held-selection lifetime produced by actual
companion _Search, preserving old search observer. It is provenance, not an
execution grant. Bind original open lifetime, purpose, frozen compute origin,
PID/incarnation and owner thread; copied DTO/forged/foreign/closed/forked/repeated
use cannot authorize consumption. Future fixed leaf obtains actual held readable
FD with before/after checks, not a reopened selected.path. No arbitrary FD/path/
argv/env RPC or callback authority. Future execution additionally requires the
actual consumed Owned/AttachCall/Invocation/grant/version step. Actual spawn,
manager and destructive MD activation remain held. Unknown-child retained
selection/FD lifetime is a required later integration boundary, not permission
to invent a speculative process transport in this step. Tests first, then one
focused affected/static selection and precise source/fake ledger.

Loader qualification scope decision for next proposal: source-qualified fixed
build/dependency/environment and actual storage/worker exclusion remain required.
Do not silently claim that held/hash-checked DSOs are immutable while the loader
opens them by name. Equally, the approved feature plan does not require defending
against a privileged administrator concurrently replacing trusted Nova code or
ELF packages. Use the same trusted code-deployment assumption for Python and
native components; document concurrent code/package updates as outside supported
in-flight operation conditions and requiring normal compute maintenance. This
is not a new readiness boolean or fence evidence and does not excuse native
storage writers, worker uncertainty, environment interposition or observed drift.
Next proposal should give a bounded conventional loader disposition under this
assumption, not a new all-host fence/copied custom loader merely to assert
absolute code immutability. No steps2-5 implementation release yet.


### Root step1 reviewed1682 and cache step2a release
1680 affected21 contains20pass+one close-loss fixture error;1681 corrected
registered-close injection GREEN1/.002 with outside selected-FD close marker.
1682 compile2/isolatedF-E9-W6/tracked diffcheck GREEN. Source read complete,
no further finite finding; no broad repeat or true-green21 claim.

Root read refined conventional loader A-E and actual four glibc cache files.
RELEASE step2a pure bounded cache parser ONLY: standalone new1.1 little-endian,
48-byte header/24-byte entries, fully framed supported extension sections,
actual numeric comparator and descending ordering; reject nonliteral comparator-
equivalent required SONAMEs, require unique eligible0x303/osversion0/hwcap0
required mapping. Preserve string suffix sharing and raw generator bytes without
attestation. Validate sizes/counts/overflow/offsets/NUL/section ranges/alignment/
overlap and required duplicate/hwcap cases. Pure parsed output is not a loader,
owner or executable grant. No target cache read, new ELF/env profile, process,
manager or MD activation. Broader existing cache/resolution cases stay required.
Normal actual-writer-shaped fixtures plus adversarial comparator/framing tests,
then one affected/static selection; next label1683. Companion has no Nova import
or RPC. Later loader/ELF/env/spawn steps still need source disposition.

glibc SRPM source preparation now established locally:49 initial BSD patch
successes; patch67 failed parsing quoted diff inside commit message, with no
source hunk applied. git apply --check then343 remaining patches succeeded.
All392 declared spec patches applied to reference source. Four cache file hashes
are identical to author's initial recorded hashes. prepared-source.json and
both application logs preserve evidence. No RPM prep script/build/program was
run; post-autosetup spec actions only read (locale verification/ABI file copies).

## Root release after1689: fixed reference2b only

Root read five-point after1689 proposal and RELEASES pure fixed-reference2b:
closed ten ELF roles, exact length/full SHA256 to source inventory, fixed closure,
no caller manifest/IO/RPC/authority/spawn. Exact bytes suffice for inspected ELF
structure; no redundant general production ELF parser. Record separate actual
reference ten-file positive and unit controls, never fake hashes as native proof.
Static initializer/loader/env qualification remains root work. Later held-path/
cache/interpreter/preload/DSO and consumed owner transport are NOT yet released.
All original matrix and full plan remain mandatory. Next author label1690.


## Root RELEASE held resolution2c after1693

Root read all seven-point ENDwork proposal and actual existing Search/selection
source. RELEASE the proposed closed companion observation context, source/fake
checks only: actual untaken registered selection, one-use qualification start,
same held main FD offset reads, held root/path/cache/preload/interpreter and
nine own-parser DSO paths, exact reference bytes and same-object loader relation,
private current rechecks/sticky invalidation and structured close. Libraries
and config readers need regular root-owned non-group/other writable files, no
main execute-bit requirement. Empty preload or held current ENOENT only. Keep
old observer APIs unchanged for nonparticipants. No arbitrary path/FD/manifest
input, RPC, callback, execution permission or actual target reads in validation.

Main set-id mode refusal belongs here. Filecapability/AT_SECURE/environment/cwd
and future fixed consumed owner/selection/transport relation remain pre-spawn
requirements; this step does not imply they are satisfied. Bound file reads and
all current checks must later be contained in retained NativeControl; complete
package-change exclusion is the trusted maintenance assumption already recorded,
not a claimed property of hashes or repeated checks. No child exists in this
step, and no unknown-child lifetime implementation is being inferred.

Use finite per-role limits (zero only permitted for preload), complete length/EOF
and actual same FD. Rechecks catch current observed drift; no default loader
fallback. Tests need reached external witnesses for failure injections, close
loss invalidation, stale/copy/thread/PID provenance, unchanged main FD and no
special-file data open. Fake small reference leaves are mechanics evidence only;
actual reference positive remains1692. One focused affected/static selection
when complete; no unrelated broad rerun. Root initializer/env source note is now
updated, and the full original matrix remains active after this bounded step.

## Root RELEASE native environment/cwd2d after1699

Root read all seven-point proposal plus CPython3.11.15 posixmodule11229..11247
and prepared glibc stdlib/setenv.c128..175. The stale environ array issue is real:
PyDLL holds the GIL per call, not across a Python iteration; a second pointer
check cannot establish lifetime. No claim of loop atomicity is permitted.

Choose the minimal supported STABLE PROCESS ENVIRONMENT profile, as an explicit
trusted service-runtime/deployment condition: once compute serves these calls,
its native environment is configuration fixed until worker restart. No Python
or C environment mutation may overlap bounded capture or this live context.
This is an assumption, not an enforced lock or proof from rechecks. Known
observed drift still permanently refuses; arbitrary concurrent native pointer
writes are outside the trusted process-runtime model. Do not add a compiled
snapshot helper, global lock/switch-interval change, setenv patch or host fence.

Source-bounded check: no production Nova environment writes found by targeted
os.environ/putenv/unsetenv search; reached installed oslo_privsep/os-brick/eventlet
and oslo_concurrency paths likewise show no runtime write, except
lockutils._lock_wrapper sets OSLO_LOCK_PATH for its standalone test-wrapper
console entry. That is not the serving compute version-query path. This limited
inspection is not a theorem about arbitrary plugins/C extensions. Target
qualification/operator docs must state the stable environment condition and
must not enable a profile with live parent environment mutation.

RELEASE2d otherwise as proposed: actual same live selection+loader, one-use
local registration, bounded full PRIVATE native bytes snapshot (4096 entries,
64KiB per entry INCLUDING NUL,1MiB total INCLUDING NULs), native policy/effective
C/POSIX across12 categories, original Python/native PATH meanings kept separate,
held cwd directory identity without invented ownership constraint, complete
current rechecks/sticky invalidation/structured cleanup. Bound strnlen before
copying and reject duplicate/invalid names/framing; no proc-environ substitute,
caller environment/path/FD/argv, RPC/export, parent mutation or spawn grant.

Tests use fake ABI/FD leaves and external reached witnesses. A bounded snapshot
is not atomic or wall-clock bounded and real ABI acceptance is not implied by
these fixtures. Record the runtime assumption in production module docs and
work/report, not solely this ignored brief. Main filecapability/child LSM and
SIGPIPE/restore_signals/actual consumed-owner transport remain pre-spawn work.
Full original D2/lifecycle/HA matrix and defaults-off requirement stay active.

## Root RELEASE main-file security2e after1707

Root read the complete seven-point proposal at ENDwork10086 onward. Release
only its independently testable closed main-file security observation now;
retained worker/owner rendezvous/fixed spawn remain a separate next release.
Same live actual selected/loader/environment identities, one-use private
registration, actual held readable main descriptor, literal security.capability
via fixed libc fgetxattr(fd, name, NULL, 0), explicit ssize_t/int/pointer/size_t
ABI and private errno capture. Clear errno before the fixed call. Only exact
integer -1 with ENODATA is positive absence; any success including zero or any
other failure refuses. No caller descriptor/name/path, value read/allocation,
reopen, EINTR retry, chmod/xattr write, RPC, bool permission or spawn authority.
Keep existing main regular/root/nonwritable/no-setid checks and current actual
contexts/FD identity before and after; sticky invalidation and structured close.

Source/fake tests only: actual selected+loader+environment composition with fake
libc/FD leaves, reached ENODATA positive; present/empty/errno/malformed results,
descriptor drift, copied/foreign/stale/consumed/closed/thread/PID provenance;
fixed facade call/prototype/errno behavior and no value copying/real xattr read.
One affected/static selection when settled. Next label1708; no re-run of2d.

Normal exec may transform credentials; no child-equals-parent requirement.
The proposed target runtime condition (normal fixed exec, no unqualified LSM
transition/secureexec, equivalent proc-FD mediation, qualified inherited
seccomp/user namespace/securebits) must be explicit in source/report and target
qualification. It is not established by this observer, parent auxv, a caller
flag, reference hashes or distro name. No new readiness bypass; feature remains
off and manager/native qualification still open. All original D2 rows retained.

## Root RELEASE retained fixed version transport after1713

Root read all seven proposal points and practical fork refinement. Release the
closed Nova transport + actual Owned version-step integration, following those
requirements with the clarifications below. Main-security2e source/spec review
is accepted; next validation1714. No repeat of1712/13 or broad D2 selection.

1. No generic caller argv/path/FD/env/callback or RPC. Original owner validates
the actual Owned/AttachCall/Invocation/STATE/immutable grant and consumed version
step before final collect consumption, sets one-use flag before work, and keeps
owner-only current RPC before/after. Actual source integration must use this
gate; direct truthful expected-origin DTO is not permission. Missing executable
uses complete actual search absence under the same owner, without spawn.

2. Register scope.worker before original native thread launch; entry retains
that registration until terminal worker cleanup, independently of owner timeout.
Create and retain all selected/loader/env/security contexts in that same native
thread. Capacity8, absolute30-second deadline includes preparation/rendezvous/
spawn/drain. Owner wait must yield appropriately for Nova eventlet without
performing DB/current RPC in native worker. No registry/scope lock across IO,
RPC, join or wait. READY rendezvous lets original owner recheck current durable
binding after slow preparation; release only same actual live entry before its
deadline. Worker rechecks local provenance/scope/deadline before its fixed spawn.
Concurrent timeout/late READY/current reply cannot reopen permission.

3. Fixed args=['nvme','version'], executable held /proc/self/fd/main,
cwd held /proc/self/fd/cwd, pass_fds=(main,), bothFD>2; env=None under the explicit
stable native environment profile; shell=False/close_fds=True/restore_signals=True,
no preexec callback or credential/session/namespace modification. Main taken
once. Preserve original normal exec semantics, not child-parent credential
equality. Target code/ELF/loader/env/LSM/seccomp/Python assumptions remain explicit
qualification conditions, not asserted by tests/hash/OS name/readiness bool.

4. Bounded4096 each stdout/stderr, empty stdin closed once, original native
subprocess/threading, one child attempt. Successful response needs known settled
exact integer0..255 exit plus both EOF and successful own resource closes before
same-owner current check/result projection. No raw output/FD/env in errors/logs/
journal. Timeout/loss/signal/overflow/close/partial uncertainty marks parent
incomplete and discards result. Known late child is drained/reaped without
signal/retry/publication, then own contexts can close. Unknown Popen handle or
ambiguous thread-start keeps capacity/registration/surviving graph quarantined;
no retry or PID adoption. Do not silently unwind thread-affine contexts while
unknown child may exist. No automatic clearing of parent UNKNOWN on late exit.

5. Pinned CPython source shows our preexec=None internal fork/vfork skips Python
at-fork hooks. Ordinary os.fork/other preexec-based subprocesses are separate.
Release proposed SHORT registry snapshot/before-parent lock and child quarantine
for positively recorded raw transport FDs, with close-started marked BEFORE the
single close to avoid numeric-FD reuse. No native IO/owner check under lock;
no buffered close, context checks/unwind, wait/poll/signal or Popen destructor in
child. Preserve complete KNOWN entry/context/Popen graphs in _INHERITED and reset
local PID/incarnation/registry/lock. All ordinary worker/owner paths check actual
incarnation before IO/result, inherited entries never authorize a new operation.
Do not claim the entire partial Popen or in-progress context-constructor graph
is available before return; those gaps are explicitly unsupported/unqualified,
retained where known and never inferred closed or complete. No global fork/
storage fence or broad process monkeypatch. Runtime qualification must retain
this fork-overlap limitation and test the intended actual Python/privsep paths.

6. First tests cover the actual closed worker/child mechanics with fake OS/
Popen/clock/scheduling leaves; then reach real IncomingDBTest AttachCall/Owned
through the producer before fake native leaves. Do not substitute fake Owned or
readiness. Cover the existing proposal matrix incl READY DB drift, blocked
preflight/spawn/child, timeout/late success, registration lifetime, both EOF/reap,
stderr/stdout overflow, pipe/selector/context close failures, start-then-raise/
missing handle, exact argument shape, absent/nonzero, repeat/copy/fork and no
postloss discovery/identity creation. External reached witnesses outside broad
exception normalization. One affected/static selection after each settled
finite slice; report concrete gap rather than expanding protocol silently.

This is source/fake implementation release, not permission to execute target
binaries/fork/native storage or deploy. Feature remains off; target acceptance
unavailable is a task7 qualification boundary, not reason for permanent source
stubs. Original full D2/lifecycle/HA matrix and independent-review gates remain.

### Root transport settlement refinement (source finding before implementation)

Popen.poll/wait masks ECHILD as zero in pinned CPython; do not use that zero as
exact nvme completion. Fixed original-os waitpid of the actual returned owned
Popen.pid with WNOHANG, in the sole retained worker, must supply genuine exact
PID/status. WIFEXITED yields0..255; actual signal is incomplete but reaped.
ECHILD/unknown wait error is sticky incomplete, with no further wait on that
numeric PID or synthetic exit. Set process.returncode only after genuine
terminal status so eventual Popen destruction does not poll a reused PID; keep
uncertain objects quarantined. No arbitrary PID/callback or signal. Add reached
ECHILD regression plus known0/nonzero/signal tests. Source details in Rocky98
note. Continue the same release/label stream without broad reruns.

### Root import-provenance disposition after1720

Use original os and fixed original select.epoll for OWN drain/settlement; do not
rely on original('selectors') alone. Keep installed original Popen class as-is;
1720 proves its globals retain Eventlet os.read/waitpid/Lock dependencies. Source
hub uses original-thread local state, so those green waits remain within the
retained native thread. This constructor is the already permitted potentially
blocking spawn boundary; no fully-unpatched claim. No stdlib cloning/global
patch/import-cache rewriting. Constructor failures/type errors/timeout retain
UNKNOWN; successful result still needs returned handle plus genuine own status,
both EOF and own closes. Keep blocked-Popen/nohandle controls and record actual
import provenance/runtime limitation; target qualification remains task7.


### Root retained-version finite disposition after1747
Full changed source and raw/recorder reviewed; no remaining concrete finding in
this finite source/fake slice.1745 affected170/18.085 has169 passing and1 fixture
ERROR (repeat discovery autospec), not all-green.1746 independent fixture split
GREEN2/.689;1747 compile8/F-E9-W6/tracked diff exit0.1742/1744 retained-child and
post-context controls passed. No repeated unchanged selection or root unit run.
Next concrete proposal maps collector parity/remaining fixed query producers and
joined incoming lifetime before manager activation. No source stub is justified
by unavailable target; runtime ELF/environment/LSM/Python/Eventlet/fork-overlap
qualification remains task7, feature disabled. Original full D2 matrix retained.


### Root joined collector and manager release after1747
Root read complete seven-point ENDwork proposal and actual manager attach_volume/
_attach_volume, update_db/attach/_do_attach/both Cinder branches/save, AttachCall
lifecycle and SwapCall private handoff. RELEASE steps1–6 source/fake integration.
Step1 joins PRESENT CLI with actual full private Guest/stage/Cinder/ACK, both
attachment-id/legacy, existing then missing identity. Manager admission is only
exact current Libvirt/unscoped Guard.attach, existing UUID lock, lifetime before
START through BDM decorator save, usage/END construction and final complete.

Concrete source correction: update_db unscoped reject_untracked sees own freshly
published pending record and refuses before attach. Add exact private AttachCall
attach-only prologue (same actual BDM/context/API/driver/instance/owner/current),
not generic bypass or supplied flag. Detect/validate original manager context
before _do_attach's legacy elevated copy; retain exact context on owned route.
Every inner catch/finally must normalize actual unfinished owner errors BEFORE
BDM.save/remote compensation, including early get/AZ and later decorator save;
manager outer wrapper alone is insufficient. Missing/unbound guard/companion
refuses fixed incomplete before outer BDM.destroy. No catch-authority via hasattr.

Positively non-NVMe requires exact own ACK and gate release, then private one-use
same CI/connector/context/volume/driver/API/BDM handoff; no second getter/export.
Preserve original later-error compensation for this finished branch. Unknown
protocol/ACK/export loss never continues. Test actual payload construction with
real Flavor and meaningful START/usage/END failures, both BDM paths, exact final
ACK, committed loss at collector/export/Guest/stage/Cinder, current drift and
missing companion; retain nonLibvirt/scoped/no-driver positive paths. One finite
affected/static selection after settled corrections, not broad unchanged reruns.

No deployment/target readiness/profile restriction accepted. Broader collector
root/DMI/LightOS/runtime profiles, all incoming initial/build/prelive/LXC/local
delete arbitration, managed first-LUN/scoped compatibility and full D2 remain
required. Proceed without ceremonial step approvals within this release.


### Root manager review findings after1752 / public controls1754
New legacy_connection validation currently emits DeviceMutationConflict after
finished=True. That is caught as ordinary failure, causing update_db.save and
manager compensation. Normalize failed private handoff to fixed incomplete
BEFORE continuation even after nonNVMe ACK; genuine later errors after valid
handoff retain original semantics. Bind exact before snapshot and confirmed
not_nvme output/protocol, not merely state CONFIRMED plus CI !=nvme. Add reached
negative proving no save/driver/remote cleanup. _volume_attach sets volume_size
before current handoff location; that field proxies directly to _bdm_obj and is
protected. Consume validated owned handoff before this mutation, preserving old
no-owner order, and include initial volume_size=None positive.

1753 public fixture lacked actual InstanceAction, failing before body;1754 adds
real action_start and GREEN7/2.563 with original public decorators, UUID lock,
actual payloads and selected loss paths. Root read source/raw/recorder. Strengthen
existing notification/finalACK failure controls with outside reached markers:
START loss reaches notify-start with effects=[]/before binding; usage/END reaches
its named notification, staged BDM and Cinder, no final ACK; final ACK loss must
explicitly show one confirm attempt. Generic incomplete alone is insufficient.
No unchanged broad rerun. Author is implementing these in released finite slice.

Root disposition after1756: reviewed genuine1755 negatives and1756GREEN11/2.927,
source and all outside witnesses. Handoff rejection, exact binding/output and
None-size ordering findings resolved locally; notification/finalACK controls now
prove intended reach. Continue already released remaining controls and finite
affected/static, no extra ceremonial approval or unchanged broad rerun.


### Root finite manager acceptance after1762 and overlay-bind release
Full changed source/helper and raw/recorder reviewed.1759 remains FAILED51/299
(248pass); root classified all51 blocks as49 missing clear external OVO fixture,
1 unconfigured NewFlow Cinder reply,1 stale scoped preflight.1760GREEN143/1.827
corrects fixture contracts without production changes;1761GREEN3/1.938 adds
public persisted-BDM drift before connect/Guest and committed final decorator
save loss.1762compile7/F-E9-W6/tracked diff exit0. Finite joined manager source/
fake slice accepted, not full D2/runtime. No unchanged248 or root unit rerun.

RELEASE next seven-point ENDwork overlay+ordinary block bind proposal. Root read
actual overlay parser/observer and origin root/ns/O_PATH mechanics, plus pinned
/private/tmp/lun-util-linux-2.40.2-mount-fs.c1530–1638. Literal SOURCE '/' precedes
TARGET; for nonpseudo canonical paths, positively held BLOCK object cannot be
root directory. This is source-alias exclusion only, no mount dev==rdev/topology
claim. Preserve strict public pure parser and original pseudo behavior; extended
private owned observer admits ext4/xfs/btrfs canonical block source or exact held
/dev/mapper/one-name link to ../dm-N via same held /dev. Reject arbitrary links,
missing source, tags, literal/root aliases and nonblock. Bound total held FDs/
components as well as table; non-autofs held parent before each descent. Retain
objects/names/links through full table/root/origin checks and own closes before
fixed v1 result. No generic realpath/dotdot, block data open, callback authority,
raw path/table/log export or new endpoint. Actual Owned/public-manager joined
positive and changed-source-before-discovery controls required. Then one finite
affected/static; no target filesystem/process action. Missing/otheraliases/
nonoverlay/blkid/DMI/LightOS and complete original D2 matrix remain required.

Root finite overlay disposition after1774: full changed source/dependency/test/
joined fixture and raw/recorder reviewed.1772GREEN3/.022,1773affectedGREEN158/
37.718,1774compile4/F-E9-W6/both diff exit0. No further finite finding; accepted
source/fake slice only. Caveats1763/1765/1767–68 and real1769→1770 correction stay
in evidence ledger. No root or unchanged broad rerun. Next concrete proposal
for missing block-source path needs libmount path-resolution failure/no-tag
semantics plus held absence/current-root/parent proof; no silent ordinary-source
absence assumption. Full original matrix remains required.


### Root exact missing block-source disposition after1774
RELEASE six-point ENDwork proposal. Read local pinned v2.40.2 canonicalize_path:
realpath failure returns strdup(original), not NULL. canonicalize_path_and_cache
and mnt_resolve_path preserve it; mount-fs non-tag source compare against
canonical '/' returns nonmatch. Exact canonical nonroot literal + positively
observed ENOENT supports this finite overlay projection only, not missing
storage/use or cleanup. Raw local ranges corrected in ENDwork: canonicalize128–
130, mount-cache513–568; file bytes/SHA authoritative over web-rendered lines.

Own strict absent(parentFD,single-name) list only; exact errnoENOENT from held
non-autofs parent. Retain preceding current names/root/ns/link graph across
outer exits, stop at first missing component, no remainder traversal. Final
same-child O_PATH/no-follow check must still yield ENOENT; any appearing inode,
other error, parent/table/origin drift or close failure refuses. Root itself
never absent-success. Exact supported mapper dangling target allowed; arbitrary
links/tags unchanged. Total512 counts absent observations too;128sources/
64components/pure strict parser/generic Reader/search remain as before. Actual
joined manager positive and appearing-source-before-query/export controls plus
meaningful literal/errno/outer-exit/close/bounds controls, then affected/static.
No new endpoint/result/grant/readiness or native runtime claim. Pinned source
interpretation is not target util-linux/Rocky deployment qualification. Entire
original matrix remains active; proceed without additional checkpoint.


Root finite missing-source disposition after1780: source/tests/joined fixture,
raw1775–1780 and exact recorder reviewed.1779GREEN169/36.270 same3moduleaffected;
1780compile4/F-E9-W6/both tracked diff checks exit0. Strict ENOENT/current-parent/
outer-exit/appearance/close/bounds and manager-before-query refusal controls
verified; no further finite finding. Accepted source/fake slice only; no root
rerun or target/native qualification. Proceed original scoped incoming mapping
and concrete proposal; remaining collector/matrix/lifecycle/HA/admin/fullreview/
package remain required. No additional user checkpoint. Next1781.


### Root scoped ordinary incoming foundation disposition after1780
RELEASE A/B/C from ENDwork proposal WITH the subsequent exact-discovery/
realization/NativeControl refinement, not the superseded protocol-only checkpoint.
Root read actual receive/_AttachInvocation/_LegacyAttachInvocation, NativeControl,
scoped factory/collector, selected volume enrichments, existing local_chain and
metadata/BDM/final writers. ONE original parent/dispatch grant; no nested
AttachCall journal, synthesized Invocation.session or substituted authority row.

Fixed serving seal validates optional closed marker plus private actual fullBDM
under Service->ownInstance->journal/history/resources->BDM; generic seal must not
mint marker. New projection6 is original-parent potential before collector/export,
with exact original live scope registration, all current/first-LUN/secret-peer
readers updated. Existing rows/readers continue exact prior semantics; readiness
must reject actual old peer before effects. No feature/default-off drift.

connector_selected receipt binds normalized discovery fullCI digest, closed
stable digest/protocol/ids, original phase/seal/grant/currentBDM. EphemeralCI is
not journal/log data; no raw credentials in outputs. Live fixed owner one actual
collector/export/result identity is required before writer. Postconnect allowed
changes are only source-qualified device_path, plus FC returned multipath_id;
private lower-result realization binds finalCI and later BDM/final proof. Hashes
alone are not storage/resource authority. Wrong result/protocol/owner/copy/history
or forbidden change cannot retire potential or construct permit.

New-marker receipt order connector_selected->optionalmetadata->BDM only; old
metadata->BDM exact chain preserved. Metadata no-op/duplicate/committed loss keeps
prefix; no overwrite. Exact owner-thread current through original _rpc, no RPC
in native workers/locks. Positive notNVMe ownACK requires helper workers1, all
collector workers settled, exact same liveentry and receipt; retires ONLY MD
entry, not original parent/guards/worker. NVMe entry survives helper settlement,
confirm and successful finish reply; any loss keeps quarantine. No DB history
alone retirement or reconstructed live owner.

Implement foundation and actual-parent tests first: current refusal witness,
marker mint/old records/forged protocol and CI, prefix/noop/lost replies, both
first-LUN/secret-peer admission orders, changed BDM, wrong scope/thread/ACK. Then
finite affected/static. D/E collector/native/Guest integration remains required
under same lifetime; this foundation is not completion or new permanent stub.
All original D2/lifecycle/HA/admin/finalreview/package rows remain open. Next1781.

Scoped A/B/C monotonic-selection clarification: exact valid nonNVMe
connector_selected remains known after a later parent UNKNOWN; durable v6 must
not reappear after positive own ACK because subsequent ordinary Guest/Cinder
failed. Lost own ACK still retains same local entry. Missing/malformed/ambiguous
selection remains potential/refusal. Fixed protocol/discovery/stableCI must never
change afterward. Historical read proof is not active mutation authority:
mark_unknown increments revision/status; preserve generic _grant DISPATCHED
requirements and exact current local_chain. Paired controls must traverse actual
DB mark_unknown/revision, not merely patch state in a dict. No user checkpoint.

Scoped fixed-current source correction: root read instance_barrier/_locked/
guard_instance_write/_invalidate and actual db.instance_update. Barrier increments
Instance.device_admission_generation on every generic locked call, while original
parent admission_generation is not refreshed. Therefore direct equality is not
this parent's authority and would reject its own legitimate receipts. APPROVE
read/current Service->ownInstance FOR UPDATE->currentjournal/BDM, exact original
owner_generation/grant/revision/open status/_state and sealed fullBDM relation,
without counter mutation. Seal/actual writers retain original barrier. Tests:
current leaves counter unchanged; own receipt remains usable; actual protected
state A->B->A invalidates parent and current refuses. No new generation/fencing
claim, no replacement _record or weakened active grant.

Root dependency disposition after1790: RELEASE narrow D prerequisite for
positive localACK: closed exact live scoped-owner discovery producer under SAME
original parent/registration, existing actual Owned collector plus single export.
No DTO/boolean ACK shortcut, copied collector, generic callback, public receiver
activation or lower/Guest effect yet. E full integration remains required.
Read coherent DB seal/current/selected and chain/writer/tests through1790;
raw1784–1790 verified, no finite foundation acceptance yet. Historical projection
must also handle actual guard_instance_write invalidation (status/revision changes
while phase remains DISPATCHED): valid nonNVMe selection stays known, missing
selection stays potential/refusal. Never loosen active _grant for this read.

Scoped timestamp representation correction after1811: root verified installed
oslo_versionedobjects fields.py469-501 DateTime coerce/to_primitive and _utils.py
seconds-only ISO format. Original legacy serialized dispatch loses microseconds;
fixed classmethod DB reply retains them. Compare only created_at/updated_at via
SAME actual coerce+to_primitive projection, keep original representation only when
equal at that native wire precision. Never drop authority fields or introduce
general time tolerance. Current reply changed by a full second must fail; actual
legacy serialized current positive required. Writer updates may naturally change
timestamps; this informational representation rule cannot replace revision/owner/
grant/seal/BDM checks.1803 earlier diagnostic error was descriptor binding only.


Root E1 concrete refinement after1833 finite foundation: actual driver_for_attach factory mints one private same-scope witness binding exact original driver/nativeHost, its exact owned copy/OwnedHost and Cinder wrapper. Guard remains on original host/driver; no broad type-only copied-driver acceptance. ScopedCall.take_non_nvme_connection consumes the actual selected same CI once, exact context/instance/BDM plus same-scope wrapped raw Cinder API. It first verifies own committed nonNVMe selection/MD-onlyACK, then fixed current under same original scope despite the retired MD entry. Any malformed/changed/copy/repeated/lost-current attempt poisons original scope and cannot export again. This is a private continuation prerequisite, not lower effect/native authority or public activation. Actual further lower/Guest/metadata/BDM/finalACK obligations remain E2 onward. No new journal or session and no Guard rebinding. Test actual factory+actual producer, failed current and CI/driver/context/wrapper/copy substitutions with outside reached witnesses.

### Root default-NFSv4 detached creation continuation after2140

RELEASE local candidate/test implementation per appended source disposition.
Pure default argv [], ['-o',''], ['-o','defaults'] admits private policy v2,
separate from explicit v1. Numeric IPv4, source-qualified helper-config/root/
namespace/table constraints remain. Do not invent timeo/retrans/sec or force4.2.
Use owned detached fs_context and bounded4.2/4.1/4.0 preference; advance only on
settled CREATE EPROTONOSUPPORT/EINVAL/EACCES before publication, never on
transport loss/EINTR/other stage error. At most one move_mount to held target,
no fallback to legacy mount, no retry/adoption/cleanup of target. Recheck existing
complete witnesses before attempts and publication; preserve original postgraph.
Private v2 result binds own selected minor/callback address to observed policy.
Kernel internal RPC/GSS/referral state is not claimed absent. Source/build/ABI/
LSM/native Rocky qualification remains mandatory. V3/DNS/IPv6, nonempty helper
config, mixed custom options and remaining original matrix remain required;
whole5e1d2 stays OPEN. No public feature activation or version change.
