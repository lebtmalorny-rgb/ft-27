# Task5a2p review — 4302e7a..769cd86

## Spec Compliance

**❌ Issues found.** The implementation covers the requested boot, share,
mount-child and trusted-event routes, but its NFS reference filter rejects a
required ordinary positive allow case (I1), and its unconditional PVS/event
exclusion contradicts the approved independent-device concurrency rule before
LUN topology exists (I2). **Task quality: Needs fixes**, also because the
established changed-file style check has 340 introduced failures (I3).

This is the task-scoped gate for base
`4302e7a7ed7472605ede0d3691e01fa6c0ae3fc1` and head
`769cd860f6e927acf1e25fca2d8e72baf9dba0da`, not whole-branch or deployment
acceptance. The complete current brief and root clarifications govern older
preparation wording.

## Strengths

- Boot writes have an actual DB barrier, exact attached-resource recheck and
  atomic replacement/receipt, without changing current domain topology:
  `nova/db/main/api.py:4918`, `nova/db/main/pvs_mutation.py:58`,
  `nova/db/main/device_mutation.py:610`. The tests exercise real API/OVO/DB
  exclusion, reset, rollback and lost committed reply rather than mocked
  admission (`nova/tests/unit/compute/test_pvs_mutation.py:82`, `:117`,
  `:1104`, `:1116`, `:1139`).
- Share controller writes move behind admission; exact mapping completion
  commits with the receipt (`nova/api/openstack/compute/server_shares.py:180`,
  `nova/db/main/pvs_mutation.py:103`). The owned SDK request seam disables
  mutation replay and pins the returned rule ID; acknowledged 202 is followed
  by exact-ID disappearance for qualified deny, while positive allow waits
  for active (`nova/share/mutation.py:44`, `:91`, `:142`). Actual HTTP peers
  exercise allow/reuse, qualified deny, pending 202, returned-ID replacement,
  lost create ID and committed-receipt loss
  (`nova/tests/unit/compute/test_pvs_mutation.py:295`, `:350`, `:364`,
  `:992`, `:1013`, `:1034`).
- WAITING has no owner or phase authority, coalesces only equivalent open
  requests and is distinct from active mutation exclusion
  (`nova/db/main/pvs_events.py:52`, `:84`,
  `nova/db/main/device_mutation.py:98`). Active LUN completion after enqueue,
  host ABA, successor size generations, direct-worker enqueue ahead of action
  decorators and periodic non-replay have concrete tests
  (`nova/tests/unit/compute/test_pvs_mutation.py:428`, `:560`, `:588`,
  `:610`, `:628`, `:1278`, `:1297`, `:1309`).
- Scoped mounts retain the shared singleton/refcounts and quarantine uncertain
  removal for both scoped and legacy new users. Startup pending and confirmed
  reference reconstruction have concrete interfaces, rather than pretending
  an empty singleton proves settlement (`nova/virt/libvirt/volume/mount.py:106`,
  `:130`, `:466`, `:494`). The actual manager/driver/filesystem chain and late
  remote umount tests are in
  `nova/tests/unit/virt/libvirt/volume/test_owned_share_mount.py:109`, `:203`.
- Extension uses fixed BDM/source/target intent, retains size until an atomic
  receipt, checks effective encrypted capacity, and refuses managed LUN
  extension before native work (`nova/compute/pvs_resize.py:56`, `:154`,
  `nova/db/main/pvs_events.py:152`). The tests include installed FC/iSCSI bodies,
  one-shot multipath timeout, NFS/RBD, stopped/native-LUKS/external-LUKS2,
  invalid capacity, skip and managed ordinary-disk success
  (`nova/tests/unit/compute/test_pvs_mutation.py:699`, `:758`, `:767`,
  `:831`, `:834`, `:837`, `:844`, `:857`, `:927`, `:930`, `:948`).
- The explicit deleted-port branch retains native removal proof before
  cache/VIF/PCI/Placement cleanup; it does not invent a Neutron delete/unbind
  acknowledgment (`nova/compute/network_mutation.py:456`, `:674`,
  `nova/tests/unit/compute/test_network_mutation.py:2072`).

## Issues

### Critical

None established in this task review.

### Important

**I1 — Last-rule reference uncertainty incorrectly disables safe multi-host
NFS allow.** `nova/db/main/pvs_mutation.py:143` includes all mappings for a
share and at `:155` marks every other-host NFS mapping unsettled, even when it
is INACTIVE and has no pending effect. `nova/compute/pvs_mutation.py:135`
applies that veto to both `share_allow` and `share_deny`. Consequently, after
one VM uses an NFS share on host B, an ordinary stopped VM on host A cannot
create/reuse its own configured-IP rule. The failure occurs after the new
mapping was written ATTACHING. This is broader than the authorized held
final-deny boundary and violates required positive ordinary allow/reuse.

One focused in-memory probe using the existing real controller/DB/OVO/conductor
fixture confirmed HTTP409, a retained ATTACHING mapping and **zero Manila POST
attempts** for an existing other-host INACTIVE mapping. The probe passed its
failure-condition assertions, 1 test in 0.324s; no source/test files were added.
The current other-host test (`nova/tests/unit/compute/test_pvs_mutation.py:739`)
only checks deny and therefore does not catch the allow regression.

Separate exact principal/reference decisions by operation: retain unresolved
same-rule effect exclusion, but do not turn inability to prove last-user deny
into refusal of a safe positive allow. Add positive multi-host NFS allow/reuse
tests and retain the unqualified-final-deny safety tests. If excluding a
different-host principal for qualified deny, bind that distinction to the
administrator's exclusive-host contract rather than inferring IP uniqueness
from a cell query.

**I2 — PVS/event operations introduce unconditional instance-wide serialization
on unmanaged VMs.** `nova/db/main/device_mutation.py:354` rejects admission if
either the new or any existing row is any PVS/event kind, independently of
topology or resource overlap. The reverse order is equally broad:
`nova/db/main/pvs_events.py:107` refuses every event when any non-WAITING row is
open. For example, a volume-A extension excludes an unrelated volume-B attach
or NIC mutation on a VM that has never had LUN topology, and the reverse order
also blocks. This is a deliberate new predicate, not a necessary consequence
of the accepted first-LUN barrier.

The binding concurrency requirement permits independent ordinary operations
on different devices before LUN topology; the WAITING clarification requires
respecting admitted **conflicts**, not making every admitted device a conflict.
Use exact device/resource claims for unmanaged operations and retain exclusive
instance mode for persisted/started LUN topology and operations whose actual
scope requires it. Do not weaken queued-row exclusion of a NEW first LUN,
active-LUN completion, or UNKNOWN exclusion. Test both admission orders for
unrelated devices as well as same-resource conflicts. Review the unconditional
instance locks in `nova/compute/network_mutation.py:681` and
`nova/compute/pvs_resize.py:160` when making the corresponding native-path
change; ordinary unrelated work must also preserve target-specific proofs.

**I3 — Established changed-file E/F/W check fails with 340 introduced findings.**
Root supplied the read-only cached-toolchain result in
`task-5a2p-style-classification.log`: 346 total, 340 introduced, comprising
332 E501, 2 E711, 1 E301, 3 E303 and 2 E306. Examples include
`nova/compute/pvs_events.py:160`, `nova/compute/pvs_resize.py:66`,
`nova/db/main/pvs_events.py:181`, and the new 1,323-line test module
`nova/tests/unit/compute/test_pvs_mutation.py` (172 introduced findings).
This misses the established quality gate; limited indentation/whitespace
checks are insufficient. Fix the introduced findings and rerun that same
bounded changed-file check, without broad dependency or backend changes.

The six F824 findings in `nova/privsep/fs.py:271`, `:280`, `:299`, `:300`,
`:362`, `:363` are exact unchanged baseline, not regressions. The author's
standalone-venv Parent F811 observation is a separate-toolchain result; the
cached established checker did not emit it. Neither is counted among the340.

### Minor

**M1 — Test output is not pristine: known dependency deprecations remain.**
`task-5a2p-final-package.log:5` reports pbr/distutils deprecation; `:7` and
`:11` report the two existing migration Inspector.from_engine deprecations;
`:9` starts 62 Eventlet-support deprecation occurrences. The supplied focused,
core and legacy logs have the same categories (respectively 133,345,1
Eventlet occurrences). No ERROR/Traceback category was found in these four
completed logs. These are dependency/baseline noise, not proof of native
failure or a new PVS correctness bug. Keep them explicitly classified and use
targeted expected-warning fixtures when appropriate; do not hide all warnings
or change dependencies in this task merely to suppress them.

## Checks and scope limits

- Read the full 323272-byte,36-file supplied diff in bounded sequential chunks.
  The first combined tool output truncated the beginning; reread only the
  affected opening material and later checked the 500–590 segment to ensure
  the contract routing was not lost. No git diff/status/branch/index command
  was run. A final narrow symbol/predicate lookup located citation lines;
  it was not a second changed-file review.
- Named risk: WAITING changes could invalidate current owners or accidentally
  authorize execution. The `_locked` body was cut out of the supplied hunks;
  checked only `nova/db/main/device_mutation.py:220–248`. It finds non-WAITING
  active rows and checks owner/revision/state/LUN ownership rather than an
  enqueue-mutated instance generation. The active-LUN completion test supplies
  the direct task evidence; no independent native/HA conclusion follows.
- Named risk: helpers might perform OVO/RPC under a native state lock or from
  a worker thread. Focused unchanged-interface check of
  `nova/compute/device_mutation.py:128–180` and its adjacent receipt methods:
  `run_helper` releases locks before invoking the helper; registered workers
  do not supply new RPC authority. New share/extension receipt writers release
  state locks before their repository calls. Later lifecycle owner construction
  remains a separate verification obligation.
- Named risk: encrypted extension might silently reuse a skip or resize a
  stopped guest. The encrypted-resize function was split by diff hunks;
  checked its missing middle only at
  `nova/virt/libvirt/driver.py:3093–3170`, confirming the provider branches and
  the `resize=False` seam. The diff's explicit effective-size tests support
  this local result, not real encrypted device qualification.
- Named risk: ordinary share deny might have a pre-existing host-mount guard
  omitted by the new branch. Its full body was split by the diff; checked
  `nova/compute/manager.py:4820–4950`. It uses share mappings and access rules,
  not a hidden mount-settlement proof. No unreviewed existing guard was assumed
  to cure I1 or the later lifecycle boundary.
- Ran only the I1 focused in-memory probe described above. Inspected
  `validation/run-unit.py:1–65` solely to reuse its existing import-only macOS
  runner safely; no dependency/native/cloud changes and no suite reruns.
  Source/index/HEAD/branch remained read-only; this ignored report is the only
  intentional review artifact.
- Accepted root's exact-run evidence: final74/74 in5.657s after the direct
  extension correction; prior365/365 in32.829s and212/212 in16.178s; selected
  legacy35/35 in1.004s using synchronous fake-I/O tpool. Counts overlap.
  Inspected warning categories and supplied style classification instead of
  rerunning those validations. The legacy harness proves no native scheduling.

## Remaining ⚠ handoffs and unverified requirements

- ⚠ `doc/source/admin/pvs-device-mutation-contract.rst:9` leaves the private
  selector unset. Actual selectors/RPC/service receiver coverage, rollout
  drains, administrative routing and core LUN connector consumer remain5a2z.
  This diff cannot establish their future activation or flag-disable recovery
  coverage; root must verify those at final integration.
- ⚠ `nova/virt/libvirt/share_mount.py:5` and
  `nova/db/main/pvs_mutation.py:185` deliberately expose child intent/result
  and a transactional subwriter, not a durable lifecycle owner. Task5b must
  reconstruct pending/current refs before mount use;5e must persist the child
  intent before dispatch and commit status with its parent receipt. The current
  fake child proves helper behavior only, not real owner/thread/RPC lifecycle
  integration. This is the brief's explicit boundary, not missing power work
  to add here.
- ⚠ Exclusive-host NFS construction exists and is default unqualified
  (`nova/conf/manila.py:26`, `nova/share/mutation.py:119`), but actual IP/principal
  exclusivity, all-writer serialization and Manila/backend terminal semantics
  require5c/rollout qualification. The operator declaration is not settlement
  evidence. General cross-cell cephx `nova` final deny remains held; positive
  CephFS allow/mount support is present. This matches the explicit root ruling
  and does not waive I1's separate positive NFS regression.
- ⚠ Managed `device='lun'` extension is explicitly held before native work
  with phases empty (`nova/compute/pvs_resize.py:166`,
  `nova/tests/unit/compute/test_pvs_mutation.py:857`). The brief permits this
  qualification disposition; it is not supported managed-LUN resize and must
  remain visible in5c/7 and final rollout documentation. Ordinary managed-disk
  extension is independently exercised at `:948`.
- ⚠ Actual Linux mountinfo/privsep settlement, SAN/QEMU/guest encryption,
  multi-host/cell deployment and HA acceptance cannot be proven by this diff
  or deterministic peers. Reuse of accepted native-scope implementations does
  not replace integration of real lifecycle owners or external qualification.

## Assessment

**Task quality: Needs fixes.** Durable effect/receipt separation and the scoped
native adapters are substantially implemented and tested. Positive NFS behavior
and unmanaged concurrency must be corrected, and the introduced established
style failures removed, before this task can be accepted.
