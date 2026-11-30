# Task5e1c2 — prepared guest and actual startup materialization

Status: implementation submitted for independent review, NOT self-accepted.
BASE: `32301989bb10fecb2c4fd1bded2bc4c8d186c570`.
Branch/worktree: `feature/lun-hotplug`, `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`.
Commit: `6857a839d4a093300106a9133ee980edda73b2ac` (parent is exact BASE).

## Result and boundary

Missing-domain managed startup now assembles one private full guest, seals a
purpose-specific plan under the existing startup owner, and materializes local
disk, serial and volume slots on that same guest before the real resume phase.
Actual initialize, manager resume and direct driver fallback are wired. BIOS
schema2/no external firmware is a real positive. Current accepted boot is
restored; pending PVS desired policy is not consumed or published.

Full preparation precedes VIF plugging, share mounts, Image constructors/cache
writes, serial allocation and volume connect. Constructor-free disk probing and
normal capability/configuration reads are read-only preparation, not deployment.
An incomplete guest refuses normal XML serialization. The real `_create_guest`
remains inside the existing resume invocation and running observation remains
required for resume confirmation. Materialization alone cannot finish startup.

No local-power start/hard-reboot, target full-guest, cleanup, new grant engine,
remote publication, host lifecycle, firmware packaging or arbitrary Instance
writer was added. Existing TargetSession/PreparedVolumes staging and stop-only
LocalPowerSession boundaries remain distinct. No children, installs, network,
native host/cloud/power/security actions, push, merge or deployment were run.

## Exact interfaces and producer/consumer wire

- New `nova.compute.guest_plan`: VERSION1, SERVICE_VERSION78; finite `validate`,
  `phases`, `slot`, `intent`, `result`, `complete`. Plan exact keys:
  `version, token_id, owner, topology_revision, inputs_sha256, boot_mode,
  frontend, disks, serials, volumes, config, firmware`.
- New remotable `InstanceDeviceMutation.startup_guest_inputs(context, token_id,
  revision, owner)` and `startup_prepare_guest(context, token_id, revision,
  owner, plan)` call purpose-specific `db.main.startup.guest_inputs` and
  `prepare_guest`. Both execute through the actual existing owner/Instance
  barrier. Inputs and plan live in fixed action_receipts keys; first capture/seal
  requires no prior phases, repeat identical value is read-only, substitution
  refuses. Existing check recaptures all inputs for drift.
- Captured inputs version1: source host/node/vm_state/task_state/power_state;
  `boot_policy.INSTANCE_FIELDS`; system_metadata; all nondeleted BDM
  `boot_policy.BDM_FIELDS + volume_size, guest_format`; NIC_FIELDS; raw flavor,
  vcpu_model, current-schema NUMA. The latter three are canonical JSON strings
  on the conductor wire so nested OVO primitives are not auto-hydrated.
  No legacy NUMA lazy migration writer is called during preparation.
- New private `lun_guest.PreparedGuest(_KEY, driver, instance, session, network,
  image, disk_info, bdi, shares)` is local only, not an OVO/wire constructor.
  `prepare(...)` requires exact real startup Session and missing domain, calls
  `_assemble_guest_config` once and `.seal`. `_capable` excludes TargetSession
  and LocalPowerSession, requires startup/resume compute owner and current
  session check. No injectable callbacks/ready registry are accepted.
- `LibvirtDriver._prepare_guest_config(...)` returns the private prepared
  object. `_materialize_guest_config(prepared, lun_session)` checks exact type
  and session. Managed `_get_guest_config` is the actual-capable-session
  prepare/materialize compatibility wrapper; ordinary unmanaged calls continue
  through `_assemble_guest_config` with existing builder behavior.
- `Backend.guest_projection(instance, name, image_type, mapping, cache_mode,
  extra_specs, disk_unit, boot_order)` is constructor-free. Existing Flat,
  Qcow2 and RBD only; cached/uncached raw/qcow2 formats are observed read-only;
  unsupported/missing/failed-probe resources refuse. RBD config-drive can select
  existing local Flat fallback. Local ephemeral encryption is not qualified by
  this projection. It does not create/download/resize an image.
- `guest_disk:<disk|disk.local|disk.swap|disk.config|disk.ephN>` intent is
  `{version, plan_sha256, slot}`. Slot exact keys are
  `{slot,name,backend,mapping,unit,frontend,resource}`; resource exact `{xml}`.
  Disk result exact `{slot,backend,resource,frontend}`. The real selected
  constructor and libvirt_info run once through NativeControl; result is
  compared with projected backend/resource identity before confirmation.
- `guest_serial:<decimal index>` intent uses the same finite envelope; slot
  exact `{slot,frontend,host,range,incarnation}`; result exact
  `{slot,host,port,incarnation,frontend}`. Actual allocator reserves once.
  Selected host/range and process UUID are bound; PID change creates a fresh
  process incarnation, invalidating inherited prepared objects/receipts.
  Port is verified in process-local ALLOCATED_PORTS before confirmation and
  before ready XML/resume. It is not a held socket or a guarantee QEMU can bind.
- Materialization order is fixed: all guest_disk slots, guest_serial slots,
  existing `connect:<bdm_uuid>` slots. DB enforces order, exact plan intent and
  confirmed predecessors. Existing NativeControl/Invocation dispatch/confirm/
  UNKNOWN/join accounting is reused; reply loss/entered failure cannot replay.
- Existing connect attachment/CI/provenance/connector/WWID authority remains
  unchanged. Every planned volume mapping/selected adapter is checked during
  seal before otherwise-valid local/serial/connect effects. Real scoped volume
  config receives explicit pinned image and cloned flavor so it does not
  perform a lazy conductor call inside a native helper. Confirmed CI persistence
  remains only the existing startup.confirm writer.
- Resume requires all plan slots confirmed, exact local prepared/guest/session/
  owned-instance identity, current config and serial reservation. Finish with
  guest_plan requires confirmed real resume. No second whole assembly occurs.

## Body/helper matrix

| Body/helper | Preparation | Materialization / final authority |
| --- | --- | --- |
| initialize -> _resume | full prepare before VIF/share | fixed slots then resume; real localroot+serial+LUN positive |
| resume -> _resume | same prepare, existing no-VIF behavior preserved | fixed slots then resume; positive |
| direct driver_resume fallback | prepares before VIF/share | fixed slots then scoped real resume; root+serial positive |
| already scoped driver_resume | consumes exact ready object; no conductor inside native | `_create_guest` only resume; existing guest source validation and power behavior retained |
| existing-domain validation | protected boot binding read outside native; `_existing_guest` read-only native observation | no local resource allocation/rebuild; existing restore_connections retained |
| _assemble_guest_config | one clone-only full assembly; private frontend validation | never itself connects/allocates for managed preparation |
| _get_guest_disk_config | projection on cloned input/mapping | constructor + libvirt_info in guest_disk only |
| console builders | full saved target/class/nested model/address before allocation | acquire_port in guest_serial only |
| _get_volume_config | DeferredVolume placeholder; binding/adapter validation | actual scoped volume helper with explicit image/flavor |
| raw NUMA / vCPU | pure raw NUMA reconstruction; deep nested vCPU/metadata copy | no lazy migration or arbitrary save |
| serial XML | refuses before ready and after lost process reservation | no replay/release/automatic cleanup on uncertainty |
| TargetSession / pre_live_migration | existing PreparedVolumes path retained | existing destination connect grants only |
| LocalPowerSession | exact stop owner cannot borrow guest phases | start/hard-reboot producer/grants/publication remain d/e |

Finite successful clone outputs are only vcpu_model, default_ephemeral_device,
default_swap_device, image_hw_machine_type metadata, disk mapping (including
units), confirmed connection_info. They are copied to the actual owned instance
and this operation's BDI/mapping in memory after all slot confirmations/current
check. There is no Instance.save, generic dict patch or second metadata owner.
No publication is inferred from these in-memory values. d/e must supply their
real fixed terminal writer with successful native lifecycle and boot publication.

## Saved console and firmware compatibility

The old source `_shape` omitted nested `target/model`. This unit captures and
reconstructs that identity explicitly, including the absence of a model. The
new serial builder constructs saved target/model/address before allocation;
`saved_frontend` also reconstructs it. Historical descriptors that lack this
new identity retain existing-domain observation semantics through the explicit
observation-only restore mode; strict executable reconstruction refuses an
incomplete historical descriptor. A future real capture/adoption can establish
complete identity; no schema1 BIOS guess or startup admission does that.

`lun_firmware.observe(topology, instance, owner, token_id)` and
`validate(evidence, topology, instance_uuid, owner, token_id)` are the fixed
observer/consumer boundary. BIOS-no-files evidence binds exact profile,
instance/token/owner/topology revision. Schema1 is unavailable. File-based
firmware routes to concrete `_observe_local_file_dac_v1` and
`_validate_local_file_dac_v1` seams, which c3 must implement together with actual
qualified file/DAC evidence. They currently refuse rather than provide fake
success. This does NOT close wholec UEFI readiness; a permanent refusal is not
an accepted final firmware solution. No matching-origin/root-access/ready-boolean
shortcut exists.

## Versions

- InstanceDeviceMutation VERSION/MIN_VERSION `1.15`; fingerprint
  `9b70557f0f610e08881857be9230b68f`.
- InstanceLunTopology VERSION/MIN_VERSION `1.3`; existing field fingerprint
  `b987d898d9a7514712d7a47337a68d86`, version bump for nested console identity.
- Global nova-compute service version `78`; guest input gate `78`.
- Compute RPC remains `6.12`; scheduler `4.6`; no new compute RPC endpoint.
- Existing local_power contract SERVICE_VERSION remains `77` and is not
  misrepresented as granting startup guest materialization.
- Old mutation1.14/topology1.2 serialization and service77 guest input production
  explicitly refuse. Existing target/localpower version assertions were corrected
  to current global values without relaxing their old-peer refusal assertions.

## Verification and exact evidence

Cached Python3.11.15; no installations. `validation/run-unit.py` used for every
unit invocation, `NOVA_UNIT_SYNC_TPOOL=1` only the selected fake-libvirt unit runs.
The helper `validation/task-5e1c2/run.py` records argv, cwd, env and exit code
before printing a tail, preserving full raw stdout/stderr in individual logs.
`commands.jsonl` is the exact per-run manifest from red4 onward, including the
ONE affected covering selection and final static/dependency checks.

Evidence recording limitation: the initial eight red/green runs retained full
raw logs and their exit statuses in tool output but preceded the JSON recorder.
Their selectors/argv are reconstructed separately in
`initial-commands-reconstructed.json`, explicitly marked reconstructed; original
shell redirection/tail wrappers were not retained there. They are NOT claimed
to be contemporaneously complete exact shell records. No initial failure was
removed or relabelled as a success.

The affected cover ran ONCE: 239 tests / 35.822s, 238 passed, one stale target
version expectation failed (`1.12` versus `1.15`; its other old global expectations
were likewise updated from75/6.10 to78/6.12). Target staging, startup, changed
builder/topology, selected unmanaged and selected encrypted/NFS/RBD/CDROM/stop
paths themselves passed. A separate version-control red exposed localpower's
old global1.14/77 expectations; after exact correction the two selected version
tests passed. The full239 cover was NOT repeated. This is scoped coverage plus
focused correction, not a claim of an all-green fullNova suite.

The cover selectors are preserved in `cover-selectors.txt`; they contain the
new guest module, startup module, actual target staging contract class, changed
topology module, selected actual managed driver tests plus ordinary guest paths,
selected stop resource-retention positives and OVO/service fingerprints. This
selection is justified by changed seams; accepted predecessor231/264/stop211
whole selections were not rerun.

Final changed-path E/F/W with existing tox ignore profile: exit0 (empty raw log).
In-memory compile: 19 paths including validation helper, exit0. git diff --check:
exit0. No bytecode generation used for compile validation. Final source hashes
and path inventory are `source-sha256.txt`, `changed-python-paths.txt`.

Test interpretation and red/correction details:

- red1 proved missing input capture/projection APIs. red2 initially had one
  unusable mocked-backend fixture; corrected test proved two early constructors.
  green2 refused before those effects. red3 first had a missing test import;
  corrected fixture exposed old VIF-before-input-capture ordering; actual direct
  startup passed after production reorder.
- red4 exposed forged path acceptance; corrected validation binds actual admitted
  local path/mapping. Green4 briefly exposed normalized Flavor OVO defaults;
  correction compared consistent raw identity, not caller digest assertions.
- red5 added initialize/resume positives after common production wiring and
  already passed: it is not falsely described as a failing red phase.
- red6 proved old-service and original nested-input mutation gaps. An attempted
  snapshot of device_admission_generation was invalid because the barrier itself
  increments it; removed that mutable counter while immutable token/owner binding
  remains. One fixture JSON API typo was also corrected, all nine focused pass.
- red7 exposed nested Flavor auto-hydration through conductor and a process-PID
  mocking fixture problem. Raw canonical strings fixed the wire; narrowed fake
  PID change proved/fixed allocator incarnation refusal without real forking.
- red8 proved stale ready XML acceptance and original-owned flavor/vCPU lazy
  mutation. red9 proved missing nested console model. Extracted helper typo was
  corrected; cloning before blockinfo fixed the last original-input mutation.
- red10 proved saved_frontend needed nested model reconstruction; red11 required
  topology peer bump; green10-11 four positives passed.
- red12 proved omitted disk/serial slots needed complete guest inventory checks.
- red13 actual SQL-disabled compute + ConductorWire hook proved a boot-binding
  conductor call inside native resume. Splitting protected validation from the
  read-only native existing-domain observer fixed it; positive passed.
- red14 proved unsupported volume identity could survive prepare until later
  resource work; all volume identities/adapters now qualify before any effect.
- red15 proved need for historical existing-domain observation without granting
  incomplete executable rebuild. That test passed; simultaneous fingerprint
  check failed as expected before exact fingerprint update, then passed in cover.

Actual root+serial+LUN positives wrap the real full builder, backend constructor,
serial allocator, DB/OVO session and actual scoped volume config. External libvirt,
Cinder/FC discovery and bind peers are faked. The main LibvirtConnTestCase has its
pre-existing Image.resolve_driver_format stub; separate temporary-directory
ProjectionTest exercises the real Flat constructor/disk.info cache writer for
cached/uncached raw and qcow2. The actual conductor positive has a protected root
boot BDM, compute SQL disabled, and forbids conductor calls while native helpers
are unsettled. Root+serial direct fallback and initialize/resume+LUN are separate
positive chains, not a pure class-only proof.

Partial constructor failure retains UNKNOWN with no replay; serial failure after
confirmed disk likewise retains UNKNOWN; wrong WWID/connect uncertainty retains
existing connect uncertainty. No automatic cleanup/release/retry is added. Tests
cover omitted slots, forged resource, substituted plan/config, premature resume,
released/forked/process-changed serial reservations, real stop owner rejection,
cloned vCPU persistence staying unchanged in DB, raw NUMA bypassing lazy load,
and operation-BDI pending boot_order being ignored. The last is startup consumer
coverage, NOT a new end-to-end PVS desired-policy producer/terminal publication
proof; c1 producer evidence and d/e terminal responsibilities remain separate.

## Limitations and required next owners

1. c3 must implement/validate actual file-based UEFI observation through the
   explicit producer/consumer seam before wholec can be accepted.
2. d/e must own real start/hard-reboot input plan/grants/native continuation and
   exact DB publication; c2 cannot lend startup admission or publish desired boot.
3. Complete target guest materialization remains5e3/f/g/h; current target staging
   positive was preserved and covered, not expanded to power or local resources.
4. No native QEMU/libvirt, physical storage, allocator process-crash runtime,
   multi-process concurrency, real RPC transport, hardware firmware/DAC, HA or
   deployment acceptance is proved. Fake tpool is synchronous and proves no
   scheduling. macOS capability shim fails native syscalls closed; storage_client
   unavailable means VSBD cannot run. Known policy/pbr/SQLAlchemy/Eventlet warnings
   remain in the full logs. Dependencies are recorded separately.
5. Known deletion error and nested-lock cleanup hang remain mandatory5e4/final
   gaps, untouched. Accepted c1/stop evidence remains scoped prior evidence only.
6. Historical incomplete serial identity can be observed on an existing domain
   but cannot be used to reconstruct an executable guest without actual complete
   capture. This is intentional fail-closed reconstruction, not assumed identity.
7. Initial command recorder gap above is an evidence limitation, not hidden.
8. Root must read this report and run fresh independent review of exact BASE..HEAD;
   author has not accepted this unit or the whole feature.

## Raw results and source manifest

| Raw log stem | Count/time | Result |
| --- | --- | --- |
| `affected-cover` | Ran 239 tests in 35.822s | FAILED (failures=1) |
| `changed-seam-controls` | Ran 5 tests in 0.989s | OK |
| `green1` | Ran 3 tests in 0.332s | OK |
| `green10-11` | Ran 4 tests in 0.905s | OK |
| `green12` | Ran 3 tests in 0.915s | OK |
| `green13` | Ran 1 test in 0.757s | OK |
| `green14-final-focused` | Ran 4 tests in 1.043s | OK |
| `green15-versions` | Ran 2 tests in 0.145s | FAILED (failures=1) |
| `green2` | Ran 1 test in 0.440s | OK |
| `green3-attempt1` | Ran 1 test in 0.527s | OK |
| `green4-correction` | Ran 2 tests in 0.643s | OK |
| `green4` | Ran 2 tests in 0.602s | FAILED (errors=2) |
| `green6-correction` | Ran 9 tests in 0.843s | OK |
| `green6` | Ran 9 tests in 0.807s | FAILED (errors=3) |
| `green7` | Ran 2 tests in 0.833s | OK |
| `green8-9-correction` | Ran 4 tests in 1.010s | FAILED (failures=1) |
| `green8-9` | Ran 4 tests in 0.952s | FAILED (errors=2) |
| `red1` | Ran 3 tests in 0.317s | FAILED (failures=3) |
| `red10` | Ran 1 test in 0.502s | FAILED (errors=1) |
| `red11` | Ran 1 test in 0.223s | FAILED (failures=1) |
| `red12` | Ran 1 test in 0.509s | FAILED (failures=1) |
| `red13` | Ran 1 test in 0.747s | FAILED (failures=1) |
| `red14` | Ran 1 test in 0.540s | FAILED (failures=1) |
| `red15` | Ran 1 test in 0.129s | FAILED (errors=1) |
| `red2-correction` | Ran 1 test in 0.445s | FAILED (failures=1) |
| `red2` | Ran 2 tests in 0.509s | FAILED (failures=1, errors=1) |
| `red3-fixture` | Ran 1 test in 0.502s | FAILED (errors=1) |
| `red3` | Ran 1 test in 0.444s | FAILED (errors=1) |
| `red4` | Ran 6 tests in 1.128s | FAILED (failures=1) |
| `red5` | Ran 2 tests in 0.743s | OK |
| `red6` | Ran 2 tests in 0.533s | FAILED (failures=2) |
| `red7-fork-correction` | Ran 1 test in 0.518s | FAILED (failures=1) |
| `red7` | Ran 5 tests in 1.090s | FAILED (errors=2) |
| `red8` | Ran 2 tests in 0.784s | FAILED (failures=2) |
| `red9` | Ran 1 test in 0.500s | FAILED (failures=1) |
| `version-control-red` | Ran 1 test in 0.233s | FAILED (failures=1) |
| `version-correction` | Ran 2 tests in 0.516s | OK |

```text
95a2edd35928a46c7d68493f6645c2ae3272e7d07b6312e3f9e0b539b513aec1  nova/compute/guest_plan.py
a55a0308a4a3c4bc9b8f640437d215162645cd7110c38960cad356498ac8c6b5  nova/compute/lun_startup.py
378166056d68cafa200b41d2d24338d92d76ca650c5379e7809d30313e1f4163  nova/db/main/startup.py
4440e750dd744ad06ef01342f88dcc68d231e857dab26a6e909556c721f8c7ff  nova/objects/device_mutation.py
b6b94363b62468af324b90de2081ba21185bb8dc7151855465916b00e1b2436e  nova/objects/lun_hotplug.py
6698981cbaba8b36be2b815bd7289aa35490837d459b48bd2034fc1a5b3512f9  nova/objects/service.py
78eff5a05c177fa51b528a26ef5617aeffb204746baec3cf55dcdd4c4f8c8c61  nova/tests/unit/compute/test_lun_guest.py
3214222f1a9ead23e5b1ee3b311f1a99149bd92ea555bf4e9802a7e92a0344f0  nova/tests/unit/compute/test_lun_local_power.py
9f170454356de33b1a933a7544a203e4b60c4a9ad090d92810cff02757f081f7  nova/tests/unit/compute/test_lun_startup.py
a1424103c34194cf8c672ab01a6f0268e4ce4997c612d29614152059af59a3a4  nova/tests/unit/compute/test_lun_target.py
674ab88a42493d2e5b909c084c3b352898ec9d5422d22377b5b430b0eb3d9025  nova/tests/unit/objects/test_objects.py
7354990a9dee7e810942f63c22229c655181fbd20885c66efab37cf50323daaf  nova/tests/unit/virt/libvirt/test_driver.py
c9439d279cea8ffee43b9a3a85d69c061dbfa3d606fb1aaeeab19cee30c3c520  nova/tests/unit/virt/libvirt/test_lun_topology.py
4f3ba933577b0ac5e51d7eafd64c1e5ec169ebb602fcfc76be41d3d1ec4378d0  nova/virt/libvirt/driver.py
fb001a745382308943697022648be5ef3b10dc15b47d56c4442a101bba67e4d5  nova/virt/libvirt/imagebackend.py
09216ece8c65e496c5a58bcd62ea11765651fc5b6ea86d4a2b45b4c2a0eb2144  nova/virt/libvirt/lun_firmware.py
9fa577d804f4c30120897635ff9749f0d23da5157930e9d01ff203e82fc8eb7c  nova/virt/libvirt/lun_guest.py
9ec7bcef776d7afb25c5c30e44c8b6afd955369b00d439e113ed4217bc36de51  nova/virt/libvirt/lun_topology.py
```

Dependencies:
```text
eventlet==0.39.0
oslo.versionedobjects==3.6.0
SQLAlchemy==2.0.51
oslo.db==17.2.2
libvirt-python==11.10.0
os-brick==6.11.1
oslo.service==4.1.2
```


## Commit and handoff audit

Local source/test/manifest commit:
`6857a839d4a093300106a9133ee980edda73b2ac`.
Parent verified exactly `32301989bb10fecb2c4fd1bded2bc4c8d186c570`.
25 committed paths:18 Python source/test paths and7 validation manifest/helper
paths. Raw `.log` files are retained locally under validation/task-5e1c2 but are
ignored by repository logging rules; report/checkpoints are retained under the
existing ignored .superpowers directory. Nothing was pushed.

Final exact commands after staging (cwd as above; no special env):

```text
git diff --cached --check
# exit0, empty stdout/stderr
git commit -m "Prepare managed guests once before startup materialization"
# exit0: [feature/lun-hotplug 6857a83],25 files,2348 insertions,429 deletions
git rev-parse HEAD
# exit0:6857a839d4a093300106a9133ee980edda73b2ac
git status --short
# exit0, empty output
git log -1 --format='%H%n%P%n%s'
# exit0:HEAD above,BASE above,commit subject above
git diff 32301989bb10fecb2c4fd1bded2bc4c8d186c570..HEAD --check
# exit0, empty stdout/stderr
```

Some older tests previously fabricated a complete guest with no real plan.
Their boot/machine compatibility assertions now call the appropriate pure
compatibility helpers; the former unsealed mocked startup-positive is an explicit
refusal. Actual admitted positive coverage replaces it in the real driver chains
listed above. Those pure tests are not counted as readiness/power proofs.

No further author source edits are pending. Independent review must cover the
whole exact BASE..HEAD, including new files and adapted tests; no acceptance
claim is made by this report.

# Correction batch after independent review — 2026-11-15

Correction BASE `6857a839d4a093300106a9133ee980edda73b2ac`; original review unit
BASE remains `32301989bb10fecb2c4fd1bded2bc4c8d186c570`. This section supersedes
prior implementation/version claims where changed; it preserves the earlier
raw evidence and limitations. I1/I2/M1 are submitted as corrected for independent
review. No author acceptance claim, c3 release or whole-feature acceptance.

## I1 cause, authoritative correction and exact source boundary

The review's first-plan substitutions were reproduced with complete valid XML:
root->disk.eph0, root->disk.swap and root->disk.config all sealed under the real
startup OVO/DB owner before correction. The ephemeral variant used the real
ConductorAPI/ConductorWire with compute SQL disabled. These tests capture the
first candidate before any plan has been saved, change name/slot and every
resource/frontend source consistently, then invoke the actual first seal.
They are not merely a different-second-plan refusal or malformed-path test.

The original source ordering issue was confirmed at concrete producers:
`db.main.api.block_device_mapping_get_all_by_instance` uses `.all()` without
ORDER BY; `virt.driver.get_block_device_info` and convert_ephemerals preserve
that list; `blockinfo._get_disk_mapping` enumerates it as disk.ephN. UUID/ID/target
sorting cannot establish the historical file association. Root explicitly
approved the bounded source-capture extension rather than inventing such a rule.

New disk descriptor field `local_disk_slot` is None or one finite symbolic
slot: disk, disk.local, disk.swap, disk.config, disk.ephN. It is outside `_shape`
and does not store a backend handle or path. Actual NativeAdapter preflight and
adoption_inventory pass explicit source_context to lun_topology.plan/adopt:
`{instance_uuid, instances_path, rbd_pool}` from the source compute. Both live
and inactive XML snapshots independently derive the association; their equality
and existing-descriptor checks include it. Standard file source must be exactly
`<instances_path>/<uuid>/<slot>` with file-only source attrs; standard RBD source
must have protocol/name attrs and `<pool>/<uuid>_<slot>`. Unknown/nonlocal sources
produce no witness. Existing `_ready_snapshots` uses that same source context.

Signature changes:

- `_snapshot(xml, source_context=None)` never consults local CONF itself.
- `plan(..., source_context=None)` and `adopt(..., boot_origin=None,
  source_context=None)` consume explicit context only at real source producers.
- `_local_slot` derives symbolic source association; `_retain_slots` preserves a
  previously captured field across a frontend-only refresh without minting one.
- `_same_device` compares captured association when both observations contain it;
  context-free frontend/synthetic observations continue to compare frontend only.
- `saved_frontend`/restore_xml default do not synthesize source evidence. A focused
  RBD control changes conductor-local root/pool after source capture and confirms
  synthetic XML gains no local_disk_slot witness. No conductor filesystem path
  decides the saved association. Existing topology-only copying preserves the
  boot policy anchor; selected anchor/publication controls pass.

`guest_plan.local_inventory(inputs, topology)` derives local roles from protected
BDMs, instance fields, flavor and source witnesses. An image/local root binds
boot_index0, image identity, instance root target and exact BDM UUID. Blank/local
swap is separate from blank/local ephemeral. Multiple ephemerals require unique,
contiguous source-captured disk.ephN indices and target/BDM mapping; no list order
or caller role list grants that association. A single historical ephemeral may
be unambiguously disk.eph0. Historical root/swap/implicit roles use their protected
known target or a sole remaining unambiguous frontend; ambiguous reconstruction
refuses. An unavailable old witness does not prevent existing-domain observation.

Implicit root/ephemeral/swap/config-drive inventory uses the protected instance /
flavor roles and actual captured target associations; captured extra resources
cannot silently add an unowned slot. Local disk plan entries now include exact
bdm_uuid, None only for the finite implicit resources. DB seal compares every
slot's role, UUID, target, bus/type and full inventory against protected inputs,
then retains the existing exact resource-path validation and full frontend checks.

`normalize_local_bdi` independently checks operation image/ephemeral/swap entries'
UUID, device target/bus/type/format, size, image/boot identity and encryption
boundary. It canonicalizes only the private ephemeral list according to captured
indices. PreparedGuest first checks supplied disk_info equals normal Nova
blockinfo output for the supplied copied BDI, then rebuilds that small mapping
from the validated canonical BDI. This is not a second guest assembly. The actual
full guest is still assembled once. Caller BDI inputs remain private until the
existing finite output rule; no generic writer or authority was added.

A related protected-input red showed an encrypted local DB row could be hidden
by a stale unencrypted operation BDI until constructor entry. `encrypted` is now
included in the fixed protected guest BDM capture; unsupported encrypted local
roles refuse before effects even when the operation copy claims otherwise.
This is the local image/ephemeral qualification boundary, not a ban on existing
ordinary encrypted volume siblings. Those existing volume code paths were not
changed by this fix.

The existing constructor-free backend projection, actual constructor comparison,
WWID/provenance gates, NativeControl accounting and UNKNOWN/no-replay semantics
remain. All three syntactically valid first-plan role substitutions now refuse
without plan publication, constructor/allocator/VIF/share/connect effects.

## Exact positive producer/persistence proof and its limits

`test_guest_plan_explicit_roles_keep_captured_ephemeral_order` constructs original
ordinary source XML using the real libvirt builder and actual driver BDM conversion,
with two explicit ephemeral BDMs whose creation order differs from UUID order.
The fake existing domain supplies that XML to **actual NativeAdapter.preflight**;
its plan captures disk.eph0->vdb and disk.eph1->vdc independently from live/config.
The test then persists the captured machine/controllers/preserved_devices using
an explicit fixture SQLAlchemy update of models.InstanceLunTopology under
`db.get_context_manager(...).writer.using(...)`. This fixture SQL update is NOT
claimed to be a full API attach/adoption transaction or a journal publication.

After simulated domain absence, operation BDI is reversed and real startup's
protected DB input query sorts BDM UUIDs in the opposite order. Actual
lun_startup.driver_resume runs real admission, prepare, seal, materialization
and scoped resume with one full assembly; final XML preserves the original
source filename->target mapping and confirms succeeded startup. Assertions bind
explicit eph0 to its actual BDM UUID. The analogous implicit root/disk.local/
swap/config-drive positive also reaches actual scoped resume. Config-drive here
uses vfat; separate ordinary config-drive controls preserve normal builder paths.

Separate NativeAdapter tests exercise actual preflight capture, actual adoption
inventory capture with an existing LUN, live/config contradiction and RBD source
context. Selected existing actual API adoption/detach, local-root boot publication,
existing-domain startup and DB publication/anchor controls were in the cover.
These separate checks are not conflated into an unrun end-to-end multi-ephemeral
API attach/adoption qualification. Filesystem/libvirt/Cinder peers remain fake or
isolated temporary-directory fixtures as previously disclosed.

## I2 and M1

PTY qemu/kvm and s390x console branches now pass preparation into `_create_pty_device`
only when actually managed. PreparedGuest.add_pty selects the saved finite PTY
class/target/model/address, requires complete target_model identity (including
explicit absence), and preserves the normal log path. The private character node
supports PTY as well as TCP; only TCP nodes enter serial reservation slots.
No guessed target/model, port allocation or relaxed historical identity is used.
Unmanaged calls retain the old signature behavior and ordinary PTY body.

Actual missing-domain PTY startup with serial_console false passed with one full
assembly, zero acquire_port calls, saved isa-serial target/model/address, log path,
empty serial plan and real scoped resume consumption. TCP startup and historical
observation-only negative controls remain passing.

M1 negatives now use actual admitted Session/DB fixtures and independently mutate
missing NIC, incompatible saved disk and absent saved WWID before preparation.
Each refuses before backend/allocator/connect and leaves phases/guest_plan empty.
The missing-session authority negative was accurately renamed. No production
owner check was weakened. The fixture USES_DB declarations were corrected after
an initial focused run properly rejected undeclared DB use.

## Current versions and verification

Current mutation OVO/min `1.16`, fingerprint9b70557f0f610e08881857be9230b68f;
topology OVO/min `1.4`, fingerprintb987d898d9a7514712d7a47337a68d86.
Guest plan/result-intent grammar VERSION2; global/guest service gate79.
Guest input receipt retains version1 with its now stricter fields behind OVO1.16.
Compute RPC remains6.12, scheduler4.6, local-power contract service77 unchanged.
Tests refuse service78, mutation1.15 and topology1.3; version fingerprints pass.

All new unit argv/env/cwd/exit records are contemporaneous from the FIRST new
run in `validation/task-5e1c2-fixes/commands.jsonl`. The runner records exit before
printing a tail and retains full stdout/stderr. No reconstructed command record
was needed for this correction batch. Earlier first-eight recording limitation
still stands for the original implementation. New raw logs remain local and
ignored by repository log rules; manifests/helper/result table are committed.

ONE affected cover:246 tests /21.348s,244 passed and2 fixture/control errors.
Only the two failing tests were corrected and rerun:2/2 passed /0.523s. No repeat
of the246 cover, predecessor whole suites, stop suite or full Nova was performed.
Final changed-path E/F/W using existing profile:exit0; in-memory compile17 paths
including runner:exit0; full original BASE-to-working-tree diffcheck:exit0.
Final manifests are changed-python-paths.txt and source-sha256.txt in the fixes
evidence directory. Final committed BASE..HEAD check is recorded below.

Important actual failed socket boundary: the cover selected pre-existing
`test_get_guest_config_serial_console_through_flavor`, which did not fake its
external `_verify_port` probe. It attempted10,000 loopback binds on
127.0.0.1:10000..19999; every recorded bind warning was sandbox EPERM, followed by
SocketPortRangeExhaustedException. The raw log and socket-attempt-boundary.json
retain the exact count/first/last warnings. Thus the test DID attempt native socket
operations; it is not described as having made none. All probes failed before
reservation, and no successful bind/listener resulted in this run. No real bind
was retried. The scoped correction fakes `_verify_port` and isolates ALLOCATED_PORTS
while retaining the actual ordinary allocator and builder. The rerun is unit-peer
coverage, not host networking qualification. No other native/cloud/power/security
operation, install, network fetch, c3 source, child agent, push/merge/deploy occurred.

The other cover error was the existing adopted-source read-only observation test's
obsolete SimpleNamespace lacking topology/context/bindings. Its fixture now exposes
those actual required read-only attributes; it still calls real validate_existing
and connected-source validation, with no fabricated power grant.

Other retained red/correction details: I2 red was the actual full frontend restore
exception; I1 red3/3 accepted bad roles; initial capture correction lacked a CONF
import; an adoption control initially omitted its required actual LUN; original
source XML fixture initially omitted libvirt-assigned USB input address; encrypted
row red initially reached an unusable mocked backend serialization, then the
corrected red explicitly proved constructor entry; RBD logical-control fixture
initially retained a not-yet-installed planned allocation. Each raw failure is
retained with its focused correction. Existing policy/pbr/SQLAlchemy/Eventlet
warnings, synchronous tpool/no scheduling proof, macOS shim and unavailable
storage_client/VSBD restrictions remain. This is not a pristine warning-free run.

c3 actual file-based UEFI provider/qualification, d/e real power authority and
terminal publication, complete target lifecycles and mandatory5e4 deletion/hang
gaps remain unchanged. Root must review the entire original3230198..newHEAD.

### Correction raw result inventory

| Raw log stem | Count/time | Result |
| --- | --- | --- |
| `affected-cover` | Ran 246 tests in 21.348s | FAILED (errors=2) |
| `capture-green` | Ran 2 tests in 0.358s | FAILED (errors=2) |
| `capture-red` | Ran 2 tests in 0.372s | FAILED (errors=1) |
| `cover-fixture-corrections` | Ran 2 tests in 0.523s | OK |
| `focused-final` | Ran 6 tests in 0.785s | OK |
| `i1-green-initial` | Ran 5 tests in 1.020s | FAILED (errors=1) |
| `i1-red` | Ran 3 tests in 0.876s | FAILED (failures=3) |
| `i2-green` | Ran 3 tests in 0.731s | OK |
| `i2-red` | Ran 1 test in 0.570s | FAILED (errors=1) |
| `inventory-fixture-correction` | Ran 2 tests in 0.748s | OK |
| `inventory-positives` | Ran 5 tests in 0.910s | FAILED (errors=2) |
| `m1-db-fixture-correction` | Ran 8 tests in 0.741s | OK |
| `protected-role-green` | Ran 4 tests in 1.199s | OK |
| `protected-role-red-correction` | Ran 2 tests in 0.601s | FAILED (failures=1) |
| `protected-role-red` | Ran 2 tests in 0.605s | FAILED (errors=2) |
| `related-negatives` | Ran 6 tests in 0.760s | FAILED (errors=3) |

### Correction source SHA256

```text
fc5d94e6dd9b5fa08d8b9c946a64fdd8f1aa35a1a649e5c216e69abe1a67a19e  nova/compute/guest_plan.py
50e8558383f167248684a1b359196b7407d5293ad080daade574efa932c10f23  nova/db/main/startup.py
bce849169969fc079a95627ef7522a3f95cd09b7b924efc900d215a814758a51  nova/objects/device_mutation.py
01d878d18ac2863d3e03357cbcc6b2e7bb2595e4d4f9eedce79339c3e488f5a8  nova/objects/lun_hotplug.py
017f2b7f3b53695e0e08abe6b92f2f62bfdc0b52e9e3c4da8a3eaa6126bbf3fe  nova/objects/service.py
b853da3db91423fef2575961abf902e458a9d87622145885e200feaec3263993  nova/tests/unit/compute/test_lun_adoption.py
82d8edec3d319b9a94b17ca5089888c0d36276cee8ec75f2c9f39b7964c9fa26  nova/tests/unit/compute/test_lun_guest.py
6d8778c1cc779dc08ce37fcbfa3177300d3249147ca7a5b725f76d90cd956aad  nova/tests/unit/compute/test_lun_local_power.py
c868ee6915b106e5b9126d17c9bf122c4aaf501bc645299ca15c03c9ab37b020  nova/tests/unit/compute/test_lun_target.py
8add17a28e27c18b625a8c6c800a80f5e98a475a93bc144eced0d017e24cd71f  nova/tests/unit/objects/test_objects.py
d25edd8d4dd78dd0e348b8e19b4ea95b09d5528fc3778a0a9114843187e43c40  nova/tests/unit/virt/libvirt/test_driver.py
fc12c5cca17c40a26790d71d66c2a062e512771801e8c786b125ce15e93b12a8  nova/tests/unit/virt/libvirt/test_lun_hotplug.py
8f570ba00235a2f5964fc936473b58629498082e615957d9a0b25c3dfc5be5e7  nova/virt/libvirt/driver.py
699de0f7ffdf49078deacc5158db8e5c06b8e51e179417cec36f150c7012cf59  nova/virt/libvirt/lun_guest.py
73bcd3a7537eb851f439faa84b7642613a6080de2023733590c035a272f98532  nova/virt/libvirt/lun_hotplug.py
53366bccc8bcfdfdfd5029ca14f18c3fad72d5f24644c6da797a87ae7f3680ee  nova/virt/libvirt/lun_topology.py
b7237e8a536c25ace0d58cf25089c07ca1eeb7d1e64b652748f3b7b4816ca295  validation/task-5e1c2-fixes/run.py
```


### Correction commit and final audit

Correction commit: `38a0c7359228b0dad686930fd0b917ed3b345b24`.
Source parent: `6857a839d4a093300106a9133ee980edda73b2ac`.
Fresh independent review must cover original
`32301989bb10fecb2c4fd1bded2bc4c8d186c570..38a0c7359228b0dad686930fd0b917ed3b345b24`.

Final exact commands, same cwd/no extra env:

```text
git diff --cached --check
# exit0, empty output
git commit -m "Bind prepared local disks to captured roles and restore PTY consoles"
# exit0:38a0c73;23 files,925 insertions,95 deletions
git rev-parse HEAD
# exit0:38a0c7359228b0dad686930fd0b917ed3b345b24
git status --short
# exit0, empty output
git diff 32301989bb10fecb2c4fd1bded2bc4c8d186c570..HEAD --check
# exit0, empty output
```

Tracked tree clean at handoff; raw ignored logs and this ignored report retained
locally. Author source work stops here for root/full-unit independent review.
No self-acceptance, no push and no c3 work.


## I3 correction: existing-domain source association consumption (2026-11-15)

Source released by root from `38a0c7359228b0dad686930fd0b917ed3b345b24` after
full-unit independent re-review. Original unit BASE remains
`32301989bb10fecb2c4fd1bded2bc4c8d186c570`. Read complete rereview and I3 brief;
I1/I2/M1 were independently closed. This correction is bounded to I3, with no c3
source or initial-attach/whole-c boot-gate change and no author acceptance.

### Cause, exact interface and production body change

`nova.compute.lun_startup._existing_guest(driver, instance, session)` already
constructs a real `NativeAdapter`. Previously its actual live/config snapshots
had no source context, so `_same_device` intentionally ignored the absent slot
witness. Each actual XML compared equal to its own logical restore and the two
scopes could agree while both contradicted the saved ephemeral source mapping.
The existing-domain path does not prepare a new guest, so missing-domain local
inventory validation could not catch this.

The actual snapshot now calls
`lun_topology._snapshot(xml, adapter._local_source_context())`. Before allowing
any startup effect, it explicitly iterates `topology['preserved_devices']` and
compares each saved identity against the actual source-aware descriptor using
`lun_topology._same_device`. A mismatch raises `LunHotplugConflict`. Both actual
scopes also retain the existing mutual comparison, now with their observed
slots. Logical `restored` XML remains `_snapshot(restored)` without context:
frontend-only XML does not manufacture an observed-source witness.

No signature, object/wire version, DB schema, publication or authority change.
The source context is the actual source compute's NativeAdapter context, not
conductor-local CONF. `validate_existing` retains protected boot-binding reads
before native dispatch. `_existing_guest` performs no owner/conductor/DB call;
its adapter context is local configuration only. Historical descriptors missing
local_disk_slot retain the existing `_same_device` observation-only semantics;
this does not grant ambiguous missing-domain reconstruction. Observation neither
refreshes nor publishes source witnesses or boot anchors.

| Body/interface | Change or retained behavior |
| --- | --- |
| `_existing_guest` | Source-aware actual snapshot and explicit saved-descriptor comparison in each XML scope |
| `validate_existing` | Unchanged; protected current bindings validated before observer/native effects |
| `driver_resume` and retained-domain resume body | Unchanged; same observer used before VIF and inside the real admitted resume invocation |
| logical `restore_xml` / `_snapshot(restored)` | Unchanged context-free frontend compatibility contract |
| `_same_device` | Unchanged; exact comparison when both slot fields exist, historical observation when saved field absent |
| NativeAdapter source capture / persistence | Unchanged actual producer; test fixture reuses it, see precise boundary below |

Guest plan2, service79, mutation OVO/min1.16, topology OVO/min1.4 and compute
RPC6.12 remain unchanged. No new grants or lifecycle authority.

### Regression producer/consumer and exact fixture boundary

Five new test methods in `LibvirtConnTestCase` call the existing
`_guest_plan_role_inventory(True, existing=...)` fixture, then the new
`_guest_plan_existing_source_consumer` helper. Ordinary original domain XML is
built through real driver BDM conversion/guest construction. Real
`NativeAdapter.preflight` independently captures both fake-domain XML scopes.
The fixture persists the result via
`self.context.session.query(models.InstanceLunTopology).filter_by(...).update(...)`
inside `db.get_context_manager(self.context).writer.using(self.context)`, as in
the earlier missing-domain
multi-ephemeral fixture. This is actual adapter capture plus fixture SQL
persistence, not a complete API attach/adoption transaction. No managed target
allocation was installed; the fixture correctly removes the merely planned new
controller, retaining the actually observed ordinary controller descriptors.
A complete schema2 machine.boot descriptor is fixture-persisted; this is not
a boot_policy_anchor publication. The later first-attach boot gate is not
thereby closed.

The consumer calls real `lun_startup.driver_resume` with a retained stopped
fake libvirt domain. It uses real Session admission and the real resume
invocation; the external domain `createWithFlags` double asserts that invocation
and updates observed power state. VIF completion is a typed fake external result,
not a fabricated ready session. Full assembler, backend constructor, allocator,
share mount and volume connect are spies and must remain unused.

- `test_guest_plan_existing_sources_match_saved_slots`: unchanged captured
  multi-ephemeral sources succeed; one admitted createWithFlags(0), one observer
  call inside unsettled resume invocation, no new assembly/materialization.
- `test_guest_plan_existing_both_sources_swapped_refuses`: both live and config
  swap disk.eph0/disk.eph1 sources while targets/frontend stay fixed. Actual
  driver_resume must raise before VIF/share/connect/power; no phases dispatched.
- `test_guest_plan_existing_live_source_swapped_refuses`: only live source
  association swaps; same before-effect refusal. Persistent-only variation is
  not separately tested; the production loop checks both XML scopes.
- `test_guest_plan_existing_historical_source_observation`: removing saved
  local_disk_slot witnesses still permits unchanged retained-domain observation
  and resume, with no full assembly and unchanged session descriptors.
- `test_guest_plan_existing_conductor_has_no_native_rpc`: same retained-domain
  positive through real ConductorAPI + ConductorWire with compute SQL disabled.
  The wire hook fails if any conductor call happens while a startup invocation
  is unsettled. The actual observer is called once inside that native resume.

The positive tests also compare the session's final preserved descriptors with
the original fixture topology. Existing ManagedStartupTest controls cover
running/no-reconnect, user-stopped/paused and resume-disabled behavior, frontend
and confirmed volume-source drift, uncertainty and mixed ordinary volumes.
Selected existing-source adoption, historical serial and actual adapter capture
controls are separate evidence, not a combined full API multi-eph transaction.

### Exact execution evidence and raw results

All new test invocations were recorded contemporaneously from the first run by
`validation/task-5e1c2-i3/run.py`. Exact ordered argv, environment delta, cwd and
exit codes are in `validation/task-5e1c2-i3/commands.jsonl`; raw combined output
is in `<name>.log` in that directory. Return code was recorded before printing
any output tail. Unit commands use cached `.venv/bin/python validation/run-unit.py`
with only `NOVA_UNIT_SYNC_TPOOL=1` as explicit environment override and cwd
`/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`. Static checks have no explicit
environment override. All 17 covering selectors are listed in
`cover-selectors.txt`, expanded into 50 tests by the unittest runner.

| Run | Tests/time | Result/exit |
| --- | --- | --- |
| red | 5 / 1.066s | 5 errors / 1; fixture VIF Mock was not typed completed output |
| red-fixture-correction | 5 / 1.084s | 2 expected failures, 3 pass / 1; both bad source cases returned True |
| green | 5 / 1.055s | 5 pass / 0 |
| lint-first | changed Python paths | 2 E501 errors / 1; wrapped test patch context lines |
| cover | 50 / 12.213s | 50 pass / 0; one observer-focused covering selection |
| lint-final | 3 changed Python paths, existing E/F/W profile | pass / 0 |
| compile-final | 3 paths, in-memory compile | pass / 0 |
| diffcheck-final | original BASE through working tree | pass / 0 |


The initial red run's five errors were fixture output-contract errors: a plain
Mock VIF return reached real `startup.confirm` and was correctly rejected as
DeviceMutationConflict. Correcting only the fixture to return
`{'completed': True}` exposed the actual I3 red: both swapped-source cases
returned True through real driver_resume, while all three positive controls
passed. Only then was the production observer changed. The first lint run found
two long context-manager lines in the new test; only line wrapping changed.
The one covering selection passed50/50; no broad suite or repeated246 was run.
Final changed-path E/F/W uses the existing profile; in-memory compile wrote no
bytecode. Original BASE through current working tree diffcheck passed.

This is scoped unit evidence with fake libvirt/native/storage peers, cached
Python3.11, macOS capability syscall shim, synchronous tpool and unavailable
storage_client/VSBD. pbr/SQLAlchemy/Eventlet warnings and existing policy warnings
remain in raw logs; not a pristine warning-free run. No real socket/native-host
operation was attempted in this I3 batch. This does NOT erase prior correction
history: its 10000 loopback bind attempts all failed EPERM, no successful
bind/listener, and the original exact boundary remains in
`validation/task-5e1c2-fixes/socket-attempt-boundary.json`. Original238/239 plus
focused2/2 and correction244/246 plus focused2/2 remain separate, non-aggregate
historical results. The original first-eight command-recording gap also remains.

No installs, dependency/network fetch, children, native/cloud/power/security
actions, push, merge, deploy or c3 edits. Runtime/Linux/QEMU/SAN, native crash or
multiprocess scheduling, actual RPC, firmware DAC and HA acceptance remain
unproven. c3 actual file UEFI provider, later initial-attach complete boot capture,
d/e power authority/terminal publication, complete target/lifecycle work and
mandatory5e4 deletion/nested-lock cleanup failures remain unchanged.

### I3 source manifest

Only two source/test files changed in this batch. Evidence directory contains
six tracked helper/manifest/result files; raw logs remain local and ignored.
`changed-python-paths.txt` contains the two changed Python source/test paths and
the recorder. SHA256 at final validation:

```text
16725ce10c697e8c4a0258d5ea541fbd8f3f26dc08b27ee00049e658c98cbdb5  nova/compute/lun_startup.py
94909d691b6b42b0bf6b5bcc9cc517bea9e8062d80908c53216c9da9e6ddb04e  nova/tests/unit/virt/libvirt/test_driver.py
b7237e8a536c25ace0d58cf25089c07ca1eeb7d1e64b652748f3b7b4816ca295  validation/task-5e1c2-i3/run.py
```

Local commit and final clean-tree audit follow below. Root must review the full
original3230198..finalHEAD range; this is author handoff, not self-acceptance.


### I3 commit and final clean-tree audit

Local correction commit: `0344133394b3096985c511b830b2ca34db2693ef`.
Parent: `38a0c7359228b0dad686930fd0b917ed3b345b24`.
Full independent review range:
`32301989bb10fecb2c4fd1bded2bc4c8d186c570..0344133394b3096985c511b830b2ca34db2693ef`.

Exact final commands, same cwd and no environment overrides:

```text
git add nova/compute/lun_startup.py nova/tests/unit/virt/libvirt/test_driver.py validation/task-5e1c2-i3/run.py validation/task-5e1c2-i3/commands.jsonl validation/task-5e1c2-i3/cover-selectors.txt validation/task-5e1c2-i3/changed-python-paths.txt validation/task-5e1c2-i3/source-sha256.txt validation/task-5e1c2-i3/results-table.md
# exit0, empty output
git diff --cached --check
# exit0, empty output
git commit -m "Validate retained guest sources against captured local disk slots"
# exit0: [feature/lun-hotplug 0344133] Validate retained guest sources against captured local disk slots
# 8 files changed, 202 insertions(+), 2 deletions(-)
# create mode100644 for each of the six listed evidence files
git rev-parse HEAD
# exit0:0344133394b3096985c511b830b2ca34db2693ef
git status --short
# exit0, empty output
git diff 32301989bb10fecb2c4fd1bded2bc4c8d186c570..HEAD --check
# exit0, empty output
```

Tracked working tree clean. Ignored report/checkpoint and raw logs retained
locally. Author source work stops for root's full report/raw read and independent
full-original-range re-review. No self-acceptance or c3 release.

Root editorial clarification (2026-11-15): inspected the fixture SQL update and clarified the I3 phrase "boot anchor" to machine.boot descriptor. Only machine/controllers/preserved_devices are written there; no consumed-policy anchor publication is claimed. Source/test bytes unchanged.
