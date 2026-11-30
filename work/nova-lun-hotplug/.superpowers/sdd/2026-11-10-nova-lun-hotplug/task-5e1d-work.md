# Task5e1d source checkpoint

Original BASE dd627dafe4ce5a95b1f0db7a2f5c56847021f6b8; feature/lun-hotplug.
Sole source writer. No implementation edits or tests run yet. Source status clean
at entry. Accepted c1/c2/c3/c4 and b handoffs read; latest c4 versions govern.
TDD and verification instructions read. Native/backend qualification remains UNRUN.

## Proposed concrete sequence (architecture decisions pending)

1. API.start / API explicit HARD reboot probes a new exact body readiness reply
before local_power_admit, then hands off the immutable v2 action. Existing RPC
start_instance / reboot_instance carries token/generation; actual manager claims
once under UUID exclusion. LocalPowerSession retains its actual local_power
snapshot; no startup-shaped request or startup owner is created. Stop remains
its existing fixed consumer. Contract/service/OVO versions advance together.
2. Purpose-specific local_power_guest_inputs captures the same finite clone
inputs as startup under the local-power barrier, plus actual serving-cell
identity. A concrete original-domain observation binds UUID, active runtime id,
connection identity, inactive/live XML digests and saved source/layout. Stopped
start requires OFF or missing; explicit HARD captures permitted current state.
All subsequent original-domain operations retain that object and run binding.
3. Extend PreparedGuest with an explicit local-power preparation mode. Existing
startup absence semantics remain exact. Local-power mode validates a captured
active/inactive original source before assembly. Full one-assembly frontend,
local backend inventory, ordinary volume/CDROM associations, managed WWID,
serial/controller identity, firmware, network/share plans are sealed before the
first effect. Derive the exact c1 frontend/generated-default map from that
assembly, call BootTransition with protected snapshot and apply its desired
boot to the same prepared guest. No separate executable XML fabrication.
4. Add a finite local-power firmware purpose, with protected local_power input
lookup. Before destruction the provider accepts the exact original active or
inactive source bound to its current run; after confirmed stop it verifies that
same persistent source OFF. Fresh nonce/operation revision and stable resource
identity are both checked. No NVRAM overwrite or permissions repair.
5. Execute a finite ordered plan. First explicit acknowledged destroy or qualified
already-OFF no-send; no startup absence check substituted for preflight. After
settlement only, release original TCP serial allocations and apply typed CPU
power-down results. Account VIF unplug/plug and share mount using fixed phases.
Use c2 typed local disk/serial construction and existing qualified volume
connect/provenance/CI writer under local-power grants. Each connect must confirm
current whole-device WWID before any create. Each phase requires confirmed
predecessors. UNKNOWN retains resources/ownership, without retry or cleanup.
6. Domain definition and launch, CPU power-up and any event wait/resume require
separate finite typed results, not one opaque legacy _hard_reboot or
_create_guest_with_network closure. The real driver.power_on/HARD entry delegates
to this local-power path under its winning invocation. No legacy bad-volume
callback may remove a managed LUN. No fallback or retry on uncertain creation.
7. After known launch, obtain two genuinely distinct live and inactive native
observations on the resulting run. Bind full layout/associations, current owner,
revision and boot; consume c1 schema1 promotion only from these reads. A fixed
local_power_finish_start/hard writer atomically validates all typed receipts,
persists confirmed finite clone outputs (vCPU/default devices/machine type),
boot/schema/topology/anchor/publication, ACTIVE/RUNNING/taskNone/progress0 and
terminal succeeded. Preserve prior accepted boot/anchor on any mismatch.

## Concrete ordering/representation choices for root

A. Legacy _hard_reboot -> destroy(destroy_disks=False,destroy_secrets=False)
reaches cleanup: PMEM clearing, VIF unplug, force volume disconnect, optional RBD
instance-directory removal, then undefine. It subsequently ensure_tree, builds
XML, may recreate missing backing images, allocates missing mdevs, creates guest
and retries particular mdev errors. These are not covered by accepted stop or
c2 materialization. Proposed local-power branch retains attachments and existing
local image/NVRAM files, does not invoke generic cleanup/undefine, and defines the
replacement persistent config only after original destroy settles. It uses typed
reconnect and explicit VIF phases. Known unsupported repair branches (missing
backing image/mdev/PMEM/local encrypted image) fail preflight. Does preserving
requested power semantics authorize this finite retained-resource implementation,
or must d reproduce every legacy repair side effect (requiring new individual
storage-disconnect/file/image/mdev/undefine contracts)?

B. Schema1 has no complete machine.boot; current PreparedGuest firmware path
refuses it. Proposed pre-effect source observations produce a private complete
current-boot preparation view bound to source + owner without writing/promoting
topology. Only distinct post-native observations and terminal writer promote it.
Need approval of a finite protected local_power_source record for that private
view, since the accepted c2 plan currently requires exact saved boot/topology.

C. Stopped start may have an absent persistent domain after prior external loss.
Proposal supports the existing accepted topology for absent-domain startup;
source absence is an explicit local-power source mode, not a fabricated startup
request. HARD from missing domain likewise creates only after authoritative
missing witness, with no destructive send. Root to confirm this matches required
explicit power semantics and original-run absence handling.

## Evidence policy

Before first test run record exact cwd/argv/environment to unique recorder
manifests, then raw exit/output. Use cached Python3.11 validation/run-unit.py,
NOVA_UNIT_SYNC_TPOOL=1 and existing E/F/W ignore profile. Focused RED/GREEN then
one frozen affected selection; no whole-Nova/predecessor reruns. Raw logs remain
local ignored. No source edits during frozen validation. Full report pending.

## Checkpoint after source-mode focused tests

Root A/B/C appendix read in full; all named choices resolved. Retained-resource
path includes separate managed-save disposition after OFF and before define.
No remaining approval request. Shared MIN/floor compatibility reminder received.

Implemented so far (uncommitted, NOT the required complete d result):
- LocalPowerSession's actual OVO inputs method and fixed DB capture for start/HARD;
  stop cannot use it. Full clone inputs revalidated on current-owner check.
- Fresh authoritative serving-cell checks outside local-start writer transaction,
  stable actual writer engine checked inside, captured cell rechecked thereafter.
- Original StartSource retains Guest/connection, records distinct live/config
  hashes, original run and a separate preparation view. Present OFF is distinct
  from absent. Schema1 original remains unchanged; only private view has boot.
- Complete-schema2 explicit missing-source mode; no native grants/effects yet.

Focused evidence, recorded before execution via validation/task-5e1d/run.py:
001 import-order error; 002 intended input RED4; 003 input GREEN4.
004 missing-cell KeyError; 005 corrected assertion RED1; 006 input/cell GREEN7.
007 import-order error; 008 inherited stop fixture Service77 error; fixed that
fixture to current objects.service.SERVICE_VERSION. 009 intended source RED3;
010 source GREEN3. 011 source modes: schema1 pass, missing-source error;
012 source modes GREEN2. 013 actual API stopped-start RED1 (missing readiness/body).
These runs overlap and are not a combined distinct-test count. Known warnings,
macOS Linux-capability/VSBD shim and sync-tpool limitations retained in raw logs.

Pending: actual API/RPC/manager/libvirt start/HARD routes; complete PreparedGuest
local-power plan and desired BootTransition; active/off/missing firmware purpose;
all finite destroy/save/serial/CPU/VIF/share/materialize/define/launch/read phases;
CI and finite clone-output publication; terminal schema/boot/anchor writer;
UEFI/ordinary disk/CDROM/crypto and error/race controls; versions/floors; final
frozen affected selection/static checks/report/commit. No native acceptance.

## Checkpoint after actual policy/conductor paths

Actual routes and finite retained-resource execution are implemented, uncommitted.
Actual stopped start and HARD with local root + ordinary FC disk + managed LUN
pass BIOS and same-host UEFI. Suspended UEFI HARD removes managed save after
confirmed OFF and retains mutable NVRAM. Actual terminal writer now publishes
clear/replacement policy and subsequent HARD consumes it, including conductor
with compute SQL disabled and attach flags off. The conductor test caught owner
RPCs inside the unsettled helper; d now performs authority/firmware checks before
dispatch and native-only same-object checks inside the invocation. Stop's existing
contract is unchanged. Original/off/confirmed-defined firmware views are distinct.

Evidence 014 NameError; 015 fake libvirt-secret fixture error; 016 BIOS start1
pass; 017 UEFI-purpose RED; 018 actual UEFI1 pass. 019 stale BDI fixture errors;
020 corrected actual BDI HARD3 pass. 021 saved_frontend fixture argument errors;
022 ordinary BIOS/UEFI2 pass. 023 four policy/conductor errors (classmethod
fixture restoration, integer boot-order, nested vCPU OVO wire rehydration).
024 one policy pass, two mixed OS/per-device boot errors and one unsettled
conductor failure. 025 indentation error retained. 026 three pass, clear's
string descriptor formatting error; 027 clear1 pass. Counts overlap; no combined
distinct-test claim. Recorder commands.jsonl/raw outputs remain authoritative.

Pending: early complete volume crypto/provenance and local backing preflight;
current-source/post-connect OFF proof and strict finite clone-output validation;
actual schema1 promotion and remaining policy/error/race controls; exact version
floors and old-peer tests; final frozen affected selection/static/report/commit.
No native runtime or physical exclusion qualification has run.

## Root ordinary compatibility decision and proposed bounded split

Root requires topology-free ordinary start/HARD to keep own atomic admission and
exclusion while feature enabled. The authoritative branch discriminator must be
admitted snapshot.topology=None. A protected-only lookup followed by legacy
Instance.save is rejected: first attach can finish between those calls, and
uncertainty must retain task and owner. This requirement remains open.

Named source examination: manager._power_on performs network/BDI/accelerator and
share reads, mounts shares, calls driver.power_on, then activate_all. Manager
_reboot_instance deletes dangling BDMs, writes pending/started/power state,
mounts shares, and has generic bad-volume handling/error/final Instance.save.
Driver._hard_reboot calls destroy -> cleanup/undefine/serial/VIF/CPU/volume cleanup,
ensures instance_dir, may allocate missing mdevs after a Placement read, constructs
XML with Image/serial/volume effects, repairs backing images using Glance when
context.auth_token exists, runs create_guest_with_network with event waits and a
special mdev retry, polls running, then builds device_metadata through DB reads.
These are not compatible with the managed retained-resource restriction and may
not be wrapped into one invocation or hidden behind a generic metadata callback.

Proposal: separate required Task5e1d2 ordinary compatibility subunit after a
bounded managed Task5e1d1 checkpoint. d1 is NOT whole-d acceptance; retain explicit
pre-effect topology=None refusal until d2 is implemented. d2 keeps the same
admission/claim and has a fixed ordinary branch with:
1. Capture ordinary full guest, BDM, accelerator/mdev, shares and source run inputs
   under the own record; do network/Cinder/Placement/image reads outside SQL.
   Ordinary machine/backend eligibility remains existing ordinary semantics.
2. Decompose original-domain stop + managed-save/undefine disposition and reached
   resource cleanup into fixed phases using the named accepted cleanup handoff,
   never rediscover a replacement as the original; remove the ambiguous retry.
3. Seal and execute distinct instance-directory, Image/backing-repair, serial,
   volume/crypto, VIF/share, mdev and CPU phases. Pure assembly and native effects
   must be separated; existing PreparedGuest managed predicates are not relaxed.
4. Define/launch/observe under original owner, then a finite ordinary terminal
   writer persists vcpu/default-device/machine/device_metadata and share status,
   power/vm/task without unrestricted save or policy/schema/topology invention.
5. Cover ordinary feature-enabled actual start/HARD across repair/no-repair,
   missing mdev, current ordinary crypto/backend branches, unknown outcomes and
   both-order attach admission. Managed d1 evidence remains separate, followed
   by whole ORIGINAL BASE..final-HEAD review after d2 and managed gaps close.

This is a concrete split request to root, not an implemented ordinary branch or
scope waiver. Root may instead require continuing d2 in this executor; ordinary
compatibility remains mandatory before whole d can be accepted.

## Checkpoint after managed resource and uncertainty controls

Managed implementation now preflights every current Cinder attachment, connector
and crypto intent before destruction, seals those intents, and compares fresh
connection preparation before each grant. Schema1 uses accepted full source/
BDM/NIC association validation on its private view and publishes only after real
post-native reads. Confirmed OFF retains original layout/config proof without
requiring obsolete host paths after a same-WWID reconnect. Launch checks actual
confirmed definition/current OFF/no managed-save for BIOS as well as UEFI.
Finite terminal clone outputs are bound to generated CPU/default-device fields;
observed XML live IDs are bound to launch. Share mappings revalidate at each CAS.

Known VGPU/PMEM restore exclusion now propagates through guest_plan.local_inventory,
which both initial attach and adoption source capture consume; actual first attach
RED/GREEN confirms no acceptance/effect. Existing file QCOW backing chain is read
before any Image constructor; missing backing refuses instead of repair. Initial
attach/adoption already require complete explicit XML backing and backing-source
existence through their accepted _independent_backing gate.

Evidence 028 assertion-API fixture errors; 029 intended late attachment RED and
unsupported-crypto error; 030 early volume refusals + conductor GREEN3.
031 schema1 actual promotion pass, new-path failure; 032 new-path GREEN1.
033/034 uncertainty fixture expectations corrected; 035 uncertainty/definition5
GREEN. 036 wrong-WWID pass, post-comparison expected exception-class error;
037 finite output/conductor + post-comparison GREEN2. 038 backing RED1/positive1;
039 known flavor RED2; 040 backing GREEN2; 041 known flavor+schema1 GREEN3.
042 floors RED2; 043 TCP serial conductor + readonly CDROM GREEN2;
044 floors one pass/one expected exception-class mismatch; 045 native LUKS1,
external LUKS2, previous service refusal GREEN3. 046 conductor destroy-UNKNOWN
passes, share/CPU fixture errors; 047 still fixture errors; 048 CPU positive,
real generated share config mismatch; 049 share positive after correcting actual
virtiofs accessmode property. Raw failures and warnings remain recorded.

Contracts are being finalized at Service81 / OVO VERSION=MIN1.19 / computeRPC6.13;
existing guest-plan, target/offloaded/local-power and attach/adoption floors moved
together. Stop readiness2/RPC6.12 and snapshot2/boot_inputs1 remain unchanged.
Final fingerprint/old-peer selection/static/frozen validation are pending.
Root ordinary compatibility decision is pending the concrete d1/d2 split proposal;
whole d is incomplete regardless of managed positives. Still pending managed
race/late callback and remaining policy lineage controls, report and local commit.

## Bounded d1 checkpoint (root partition accepted)

Root approved Task5e1d1 and saved task-5e1d1-brief.md; d2 ordinary owned bodies
are mandatory separate work and NOT released here. The interim feature-ON
snapshot.topology=None branch now holds with its compute owner/task and no
phases/effects, explicitly Unsupported. Feature-OFF ordinary delegation remains
unchanged. 053 had missing feature flag in its test, corrected 054 exposed the
unwanted managed preparation; 055 confirms both actual API start/HARD holds.

050 policy lineage GREEN3; 051 inner-boundary RED plus feature-off pass; 052
both green. 056 concrete VIF readiness missing-method RED; 057 concrete VIF
controls passed but first-attach empty-cache fixture errored; 059 handles the
accepted empty NetworkInfo case and GREEN3. The concrete plugin readiness now
runs before first managed start effect and in actual NativeAdapter.initial_source
for first attach/adoption. It constructs only qualified helper copies, without
an invocation or OVS connection, rejects unsupported converted plugins and backend
modes, and leaves actual phase ownership to existing adapters.

058 paused HARD and late original destroy callback GREEN2: original destroy is
acknowledged after a simulated owner-generation replacement, old confirmation is
rejected, DISPATCHED remains, replacement is untouched and original anchor stays.
060/061 retain existing-UEFI test fixture errors (missing emulator then SMM in
synthetic source) and adoption preview-vs-accept/status expectation corrections.
Missing-NVRAM HARD actually refuses pre-effect; proper finite Unavailable was
added to expected exception. OVO fingerprint 061 intentionally mismatched old
hash and now records observed 1.19-b992f5ea0da11cf664a55678f68dd8a4. Current
old-peer fixtures moved together; actual preceding 1.18 conductor is tested.

Still pending: current concrete NIC/source/adoption run, exact managed admission
interlocks, formatting/static checks then single frozen affected selection and
full d1 report/local commit. Existing managed CPU/share/serial/native-LUKS1/
external-LUKS2 controls remain green. Native readiness remains UNRUN.

## Final d1 frozen evidence

062 existing UEFI stopped source/adoption cancellation/fingerprint passed; new NIC
fixture lacked explicit source address. 063 exposed installed bridge empty-regex
capture mismatch; strict helper config now normalizes empty regex to None before
qualification (nonempty remains unsupported). 064 ordinary-owner/HARD interlock
passed, two LUN interlock tests used wrong module import; 065 actual bridge NIC
and both corrected managed admission directions GREEN3. 066 E/F/W formatting
findings retained; formatting changes preserved AST semantics, unused test imports
removed; 067 E/F/W passed. 068 exact bad readiness/old wire GREEN2. 069 frontend
fault used unmatched text; 070 actual parsed frontend target drift GREEN1.

Frozen file list/source SHA256 has 38 Python files. No Python source/test changes
were made during/after frozen selection. 071-frozen-affected: 87 exact selectors,
87 passed in 57.190s, no skips. 072 and 076 source hashes + compile passed before
and after selection. 073 frozen E/F/W passed using the unchanged tox.ini ignore
profile. 074 git diff --check original dd627da passed. 075 confirms cached Python
3.11.15. All exact commands/env/cwd and exits in commands.jsonl; results.json and
raw-sha256.txt identify every localignored raw log, including failures/warnings.
No summed distinct-test claim across overlapping focused runs.

Full task-5e1d-report.md describes actual route, phase/effect/settlement/error
matrix, terminal BootTransition policy/schema/anchor publisher, version contracts,
preparation readiness, interim ordinary hold and mandatory d2 obligations. Native
qualification remains UNRUN; pending independent full original-range review.
