# Task5a2n — complete implementation, awaiting independent review

Source release base: `5f39d993aa560f8894eca7ee9eed28760ec0694a`.
Final implementation HEAD: `4302e7a7ed7472605ede0d3691e01fa6c0ae3fc1`.
Initial full-package review HEAD: `80a1f2122998fa861490a4c28eaf59e8089a8d4d`.
Commits: `0b6573d78499284f816de3592b16745663b0673a` (initial consumers/adapters),
`80a1f2122998fa861490a4c28eaf59e8089a8d4d` (complete PCI/native/concurrency package),
`7d5e9099a8019b0e2effe20a0fc4a7badbd2b672` (combined independent-review fix batch),
`4302e7a7ed7472605ede0d3691e01fa6c0ae3fc1` (saved-rule comparison correction).
Status: saved-rule normalization correction complete; narrow re-review pending.
The old style follow-up and initial HEAD below are historical; see current
status and final combined-batch evidence at the end.
Sole writer lun_network_executor; no children, dependency/site-package edits,
native/cloud/hardware work or public selector/service/RPC activation.
This report is ignored and is not committed. No package acceptance claimed.

## Current saved-rule correction status

The subsequent targeted review closed the prior fixes except R1/I3 saved-rule
spelling. That correction is now implemented on base
`7d5e9099a8019b0e2effe20a0fc4a7badbd2b672`; final narrow covering is **31/31,
0.612s**, plus changed-path style/AST/diff checks. Narrow re-review pending.
The earlier 111-case result below belongs to its recorded prior HEAD and was
not repeated for this bounded correction. See the final appended section.

## Current package status (combined review fix supersedes history below)

The combined review batch for `task-5a2n-fix-brief.md` is implemented and ready
for targeted re-review. Base of this batch: `80a1f2122998fa861490a4c28eaf59e8089a8d4d`.
Final covering selection: **111/111 passed, 10.163s**; selected existing legacy
regressions **7/7 passed, 0.410s**. Cached E/F/W over all29 package Python paths
passes with the established exclusions; AST29 and full package diff-check pass.
The earlier176 style findings are all fixed. No package acceptance claimed.

Filtered installed LinuxBridge gateway=True is supported alongside False/None,
using exact installed gateway/egress rules, DROP/REJECT, bounded forward interface
configuration, IPv4 or IPv4+IPv6 and no custom top/bottom regex. Unknown owned
kernel filter state fails before either family is restored. The fixed remote
bridge operation carries caller configuration/namespace explicitly and holds
nova-lock_bridge across bridge and dependent filter work, even after caller
failure. VLAN keeps VLAN helper before bridge→iptables locking. No configured
manager is assumed in the privileged daemon.

Managed direct-physical standalone hostdev refusal remains intentional; managed
HW_VEB and unmanaged physical positives remain covered. Runtime privsep daemon,
kernel/hardware, arbitrary deployed plugins, public transport/service activation
and all-writer drain remain outside this package. No unresolved review decision.

## Current interfaces and decisions

Network request version1 uses four explicit kinds/compute phases, independent
of existing storage flow versions/support levels1/2/3. OVO1.5/MIN1.5 and new
require_network_contract(1) refuse older conductors/receivers before admission.
Actual API producers retain their eligibility decorators and validation, then
admit/handoff once through a private unselected transport. Attach waits for the
ordinary VIF result; detach/add-IP/remove-IP stay asynchronous. No fake BDM.

Ruling: use the prepared network-specific contract/receiver with narrow common
scope reuse; retain storage target_v1/disk_target_v1 proof behavior unchanged.
The completed producer slice is not an effect-complete network implementation.

## Evidence log

Every run uses `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python` to supervise
`subprocess.run([...], timeout=60)` and writes literal COMMAND to the named log.
Runner: `.venv/bin/python validation/run-unit.py`; no synchronous tpool shim.

* red1: three tests errored because the fixture lacked initial network cache;
  this was not meaningful product RED. Added real empty DB info cache.
* red1b: three tests failed as expected: actual API bypassed admission/contract
  negotiation and losing first-LUN admission still reached ordinary RPC.
* green1: two passed; first test used the ordinary conflict exception for the
  LUN losing side. Corrected assertion to existing LunHotplugConflict, no
  production relaxation.

Selectors so far: `nova.tests.unit.compute.test_network_mutation`.
Local shim/deprecation/policy baseline warnings are preserved in raw logs;
no clean-output or deployed-plugin qualification claim.

Remaining: actual receiver/retained scopes, typed local writers/atomic finish,
Neutron/Placement/PCI/cache and libvirt/os-vif owned adapters, complete normal
and uncertainty acceptance, storage+NIC cross-producer concurrency, selected
regressions, style/OVO fingerprint, self-review and scoped local commits.

## Actual fixed-IP and first NIC milestone

* green1b:3/3 passed,0.403s. green2b:5/5 passed,0.661s; actual fixed-IP
  manager/network helper, retained UNKNOWN on update loss, no cache mutation.
* red3:2 tests showed absent owned Neutron adapter; green3b:7/7 passed,0.703s.
  Initial replacement script stopped before writing because API has no base
  class; corrected exact declaration and reran the changed wiring. green3 was
  adapter-only integration with old client factory and is not final wiring proof.
* IP atomic run:10passed/1 fixture error (wrong topology constructor fields);
  corrected fixture and ip-managed:1/1 passed,0.292s. Includes actual remove,
  no swallowed timeout, definite rejection candidate search, cache transaction
  rollback and exact conductor wire replay, managed unchanged revision7.
* red4 reproduced stale remote candidate accepted; green4:14/14 passed,1.235s.
  Receiver seals canonical candidate port projections before dispatch. Existing
  barrier atomically excludes overlapping port sets at seal; candidate search
  stays within one helper. Actual update compares the fresh candidate to that
  sealed projection before sending. New-port attach still resolves its UUID
  from the acknowledged Neutron result, never before creation.
* red5:2 missing NIC descriptor helpers plus1 real managed no-change weakness;
  green5:3/3 passed,0.160s. Explicit target native identity/source checks allow
  unrelated unmanaged disk changes. Managed fixed-IP no-change now checks
  strict whole-domain hash as well as descriptor equality.
* red6 first exposed missing old/new flavor fixture fields; red6b then reached
  actual unsupported NIC receiver. green6 exposed OVO automatic hydration of
  raw primitive arguments: metadata writer now uses explicit canonical JSON,
  as storage does. green6b/c corrected native peer address assignment and
  libvirt hexadecimal address spelling, keeping real metadata builder.
* green6d:1/1 passed,0.320s. Actual API admission/conductor/receiver/manager
  `_attach_interface`, real Neutron create/update/allocation helper, typed
  VIF/cache writers, owned real LibvirtDriver.attach_interface and real
  `_build_device_metadata`, typed target metadata merge, native verification
  and finish. Ordinary synchronous API returns VIF; no BDM. Native Guest/XML
  and VIF plug/get_config are deterministic I/O peers. Installed os-vif/OVS,
  PCI/Placement qualification and detach remain unfinished; this is not a
  native/backend qualification claim.
* network-current:19/19 passed,1.569s, exact command in raw log. Covers current
  network consumer/adapter/descriptor modules plus the common original-native-
  thread wrong-owner RPC rejection test. No synchronous tpool mode.

New finite same-grant checkpoints currently consumed: `vif_created` →
`cache_updated` → `metadata_updated` for NIC attach, `cache_updated` for IP.
VIF/cache are committed before actual metadata construction. Cache writer
merges exact target port; metadata writer merges exact MAC into latest stored
metadata, preserving unrelated disk/NIC entries. No arbitrary ORM-values API.
Common local OwnedHelper/OwnedHost accounting was extracted unchanged to
`virt/libvirt/mutation_native.py`, with storage alias imports preserving its
interfaces; targeted owned-storage helper regression still required.

Ruling: resolve all fixed-IP candidate identities read-only before the one
compute seal, then arbitrate overlaps under the existing instance barrier.
This retains definite-rejection candidate search without a new per-candidate
workflow or effects before authority. Cost if wrong: a previously unresolved
port target could permit same-port overlap, so direct race tests remain required.

Additional warning observed in installed-client fixture: keystoneauth adapter
warns about mock session type as an old keystoneclient session. No real shared
session defaults changed. Previous deprecation/shim warning provenance remains.

Pending next slices: cleanup suppression at all named Neutron/manager seams,
managed/preexisting/stopped attach, strict native detach plus typed release,
PCI/Placement and os-vif/OVS/fallback ownership, actual NIC/storage concurrency,
per-checkpoint rollback/replay/stale negatives, final scoped regressions/style.

## Internal checkpoint 1: actual NIC/IP basic consumers (not package acceptance)

* Shared OwnedHost/OwnedHelper extraction regression: owned-storage-regression
  2/2 passed, 0.656s (actual libvirt attach/detach protected helper selectors).
* RED7: actual NIC detach unsupported, 2 errors. GREEN7: 2/2 passed, 0.551s.
  Actual manager/libvirt native send/event/strict live+config absence precedes
  unplug, guest metadata, Neutron release, typed VIF/metadata/cache removal.
  Lost native reply leaves VIF/cache resources held and first-LUN excluded.
* RED8: binding-failed create erroneously deleted its port; detach DELETE404
  incorrectly committed local release. GREEN8: all current 22/22 network
  tests passed, 1.987s. Token routes now stop legacy create/unbind/delete/DNS
  cleanup/suppression; PCI mapping cleanup escape is closed as well.
* Exact commands and warnings retained in matching raw logs. No hardware,
  external network, public wire or synchronous-tpool evidence claimed.

Detach's finite local chain is `vif_deleted` → `cache_updated`; the first
writer atomically removes the exact VIF and its MAC metadata, retaining siblings.
Typed removal proof validation and replay negatives will be strengthened in
subsequent slices before package acceptance. Network OVO extension is 1.5 with
explicit network support level 1, independent of storage support 1/2/3.

Still pending: managed/preexisting/stopped positives; full typed resource/PCI
writers and actual tracker consumers; installed os-vif/native+vsctl OVS and
legacy adapters; independent real NIC/storage concurrency; complete checkpoint
rollback/replay and uncertainty coverage; affected regressions and object hash.
Public production selector remains unset. This checkpoint is partial and is
not qualified for deployment or independent package acceptance.

## Internal checkpoint 2 progress: owned network dependencies

RED9 (3 missing seams) / GREEN9 3/3, 0.179s: strict vsctl command defaults,
installed native post_commit swallow reproduced then closed, TRY_AGAIN never
resubmitted. RED10 missing owned plugin; GREEN10b 4/4, 0.188s after fixture Scope
received native_call. Actual installed OVS plugin success/error uses its original
commands and an invocation-owned backend, without changing the cached plugin.
RED11 reproduced Midonet suppression; GREEN11 6/6, 0.385s also exercises actual
NIC receiver with queued native OVS timeout. Local worker remains registered
until an original-native-thread consumer settles; late send is rejected; VIF
and admission stay held. No synchronous tpool override.

Concrete additional installed seams: OvsVsctlTransaction.post_commit suppresses
its do_post_commit failure; PyRoute2._ip_link suppresses listed errors and both
lookup_interface and exists can turn an I/O error into absence. Controller
approved fixed invocation-local helper-body/global rebinding on 2026-11-12,
including strict iptables restore attempts, without library source copies or
shared monkeypatch. Nova fixed privsep network_helper requalifies versions,
signatures and original wrapper identities inside the privileged boundary.
Known locks nova-lock_vlan, nova-lock_bridge and nova-iptables are re-applied
with exact original external semantics; no blanket decorator stripping.

RED13 import initially hit os-vif's deliberate external-first-import guard;
using the actual selected plugin import before inspecting its private class
resolves this without changing the library. RED13b missing adapter; GREEN13b
2/2, 0.172s (route-output fixture corrected after initial GREEN13). Actual
installed set/add/delete bodies reject swallowed NetlinkError; exists returns
False only for successful empty lookup. Strict route helper stops after one
failed mutating command, with attempts=1/check_exit_code=True.
RED14 exposed escape into installed privsep; GREEN14 6/6, 0.190s: actual
LinuxBridge plugin goes through the fixed Nova privileged helper, keeps the
external bridge lock and preserves its deprecation wrapper. Fake syscall peers
prove normal add/set and exact stop on failed lookup. This is local boundary
execution, not a real root daemon or kernel/bridge qualification.

Selected installed dependency versions now explicitly qualified:
python-neutronclient11.4.1, keystoneauth1 5.10.0, openstacksdk4.4.1, os-vif4.1.0,
ovs3.5.0, ovsdbapp2.11.0, oslo.concurrency7.1.0, oslo.privsep3.6.0, pyroute2 0.8.1,
debtcollector3.0.0 and wrapt2.4.0. Signatures/wrapper checks are literal allowlists
in the owned adapter and fixed privileged helper modules. No deployed-plugin
or other-version qualification is implied.

RED12 missing Placement adapter; GREEN12d 1/1, 0.141s after SDK peer configuration
fixes (project id, service_type and cache-key set). Real reportclient GET/arithmetic/
PUT and installed SDK Proxy retain definite 409 generation retries, force a
single transport attempt after lost PUT and preserve shared client retries.
This adapter is not yet wired into the actual network receiver/manager; typed
resource/PCI result integration remains required.

Checkpoint verification command is in task-5a2n-checkpoint12.log: 32 network
cases passed; expected OVO fingerprint mismatch was the sole failure (33 cases,
2.102s). Updated 1.5 fingerprint, then checkpoint12-regression: 3/3 passed,
0.655s (fingerprint and the two affected real protected storage helper cases).
git diff --check passed. New deprecation warnings include installed LinuxBridge
and SDK service_type removal; the KSA mock-session warning remains documented.

Remaining checkpoint2 acceptance: native positive worker/callback evidence,
privileged timeout versus remote settlement, nested veth/filter payload/isolation,
explicit signature mismatch preflight, and selected fallback positives. Remaining
whole package: actual Placement/PCI typed consumers, full managed/preexisting/
paused/stopped coverage, independent real NIC/storage concurrency, wrong-proof/
rollback/replay negatives, direct escape closure and final scoped regressions.
No DONE/package acceptance, public selector, RPC/service or first-LUN activation.

## PCI/Placement and real cross-producer integration in progress

Internal source checkpoint `0b6573d` contains the first two slices; it is not
package acceptance. Additional source is uncommitted while this slice proceeds.

* RED15e reproduced actual preexisting QoS attach bypassing the owned Placement
  client (default retry options survived). GREEN15b: 2/2, 0.708s; actual API
  eligibility, Neutron resource request mapping, manager/report-client/SDK PUT,
  binding, native and finish now bind exact provider/resource arithmetic.
  Lost PUT has one attempt, zero binding/native and retained grant.
* RED16 lacked typed PCI claim receipt. GREEN16: 1/1, 0.586s. Actual SR-IOV VF
  claim, Neutron binding profile, real HW_VEB config, native attach and final
  allocation now use conductor writers under the original RT semaphore.
  `pci-detach`: 1/1, 0.636s; actual detach frees exact device/request after
  native removal and preexisting-port unbind.
* RED17 reproduced final completion accepting changed PCI request identity.
  GREEN17: 3/3, 0.947s (attach/detach positives plus finish drift refusal).
  `pci-parent`: 1/1, 0.588s proves actual parent/VF state transitions and that
  unrelated dirty label/extra_info remain dirty in tracker and unsaved in DB.
* `cross-producer-e`: 2/2, 0.877s. Independently admitted real storage and NIC
  API producers, receivers, conductor and typed cache/metadata writers finish
  in both interleaving orders. First LUN loses while both open and after inner
  completion; only after both finish can it admit. Native XML peers and storage
  connector boundary are deterministic I/O peers, not hardware qualification.
  Both tagged disk and NIC metadata survive stale whole-instance objects.
  Earlier cross-producer a–d logs are fixture corrections (syntax, keyword,
  root device prefix, libvirt hexadecimal PCI spelling), not product RED.

PCI writer carries exact hardware/request identity, derives transitions using
existing PciDevice methods on detached DB objects, writes only changed status,
instance_uuid and request_id, and merges one request into latest InstanceExtra.
Finite chains add pci_claimed before vif_created and pci_allocated after
metadata_updated; detach adds pci_freed after cache_updated. No generic tracker
save or arbitrary values writer. Finish rechecks selected state and request;
parent state can legitimately change under an independent sibling operation.

## Additional contract closure and positives

* RED18 sent a forged fixed-IP payload before refusing. GREEN18 4/4, 0.657s:
  candidate/subnet/payload validation now precedes remote update, preserving
  normal add/remove and definite-rejection candidate selection.
* Managed roundtrips: running/paused passed in red19; stopped fixture initially
  retained active DB state and was correctly refused. Corrected stopped fixture
  passed 1/1, 0.608s. All native scopes and two topology revision increments
  are asserted. No product relaxation for fixture inconsistency.
* RED20 untracked managed `_attach_interface` completed effects. GREEN20 current
  consumer module 31/31, 3.973s after manager/Neutron/libvirt entry guards.
  Explicit scope checks bind kind/request/instance/host/project and reject
  off-owner use before lazy OVO access; untracked unmanaged legacy behavior
  retains the accepted storage rollout guard semantics.
* RED21 accepted a forged removal config hash and deleted VIF. GREEN21 4/4,
  1.187s: full native selected target/scopes/config/delta validation precedes
  local release and is reused at completion, with managed/unmanaged positives.
* Two independently admitted PCI NICs: 1/1, 0.642s; real manager/Neutron/RT
  interleave while outer PCI claim is held. Both VFs, requests, cache entries,
  metadata and tracker allocations survive; no global unmanaged UUID lock.
* Approved concrete frontend limitation: managed direct-physical (including
  Neutron unbound) refuses before dispatch/PCI/Placement/Neutron mutation.
  RED22 reached PCI claim instead. GREEN22 2/2, 0.733s including managed HW_VEB
  positive. Unmanaged direct-physical hostdev/tag positive 1/1, 0.580s, uses
  actual config/metadata builder plus deterministic sysfs MAC read peer.
* RED23 cache writer accepted created-to-preexisting provenance forgery.
  GREEN23 relevant 3/4 passed; QoS peer had previously fabricated binding host
  and needed actual `_populate_neutron_extension_values` restored. GREEN23b
  QoS 1/1, 0.574s. Cache now checks VNIC/profile/provenance as well as MAC/net/IP.
* RED24 wrong delete target sent and missing remote release deleted local VIF.
  GREEN24 4/4, 1.067s. Exact selected port/provenance and one acknowledged release
  latch precede local VIF removal; unbind validates fresh full port, exact
  cleared binding/profile payload and acknowledged response, then DNS completion.
* Actual QoS detach: 1/1, 0.601s; native removal, unbind then exact Placement
  subtraction, with no created-port deletion.
* Native settlement/qualification: installed veth/filter helper positive/error,
  fixed remote version/wrapper mismatch, native original-thread OVS callback
  order and actual attach, and late privsep remote completion evidence. Initial
  fixture corrections: mock IDL constructor was installed before qualification
  (correctly rejected), UNKNOWN status is needs_reconciliation, promiscuity
  includes get syscall, and unscoped suppression only covers allowed errno2.
  native-qualification-b passed6/7; veth-qualified corrected final case1/1,0.192s.
  Privsep test proves zero local worker count can coexist with remote helper
  still active, then late add/set cannot clear UNKNOWN or permit outer native
  attach/cleanup/first LUN. No local counter is claimed as remote settlement.
* Checkpoint atomicity run: eight attach/detach rollback cases passed; exact
  all-checkpoint replay exposed revision handling after the first checkpoint.
  Replay fix uses the matching durable receipt's original before_revision;
  new writes require current revision. No broad relaxed stale revision check.


## Final acceptance additions after the PCI slice

* `checkpoint-replay-green`: exact attach five-checkpoint replay 1/1, 0.592s.
  Replay accepts only the matching receipt's before_revision, with exact output
  and current target verification. New writes require current revision.
* `regressions1`: 74 selected existing REST/RPC/manager/Neutron/libvirt cases;
  initial 62 passed, 5 failures/7 errors. Preserved omitted admin argument in
  ordinary Neutron calls, updated OVO1.5 fingerprint for typed PCI writer, and
  supplied existing NoDB legacy tests' unmanaged-topology read fixtures.
  `regressions1-fixed-b`: all 12 affected plus overlap/replay positives 14/14,
  1.387s. No behavior relaxation for a failing fixture.
* RED25: two pending explicit-port requests excluded each other. Only sealed
  resolved ports reserve the target under the admission barrier; first seal
  wins, later duplicate attach rejects the existing cache target. Included in
  the 14-case corrected run above.
* `cross-target-drift`: 1/1, 0.630s. Actual NIC completion cannot hide storage
  target drift; independent additions and metadata merges already pass in both
  completion orders through actual separately admitted producers/receivers.
* `lost-replies`: 4/4, 0.835s. Lost create ID never replays; committed cache lost
  reply retains durable receipt/no native continuation; lost finish closes once
  and duplicate returns saved state; revoked pending sender has zero effects.
  A lost local reply may leave DISPATCHED rather than UNKNOWN when the caller's
  revision is stale; the retained grant still blocks first LUN and replay.
* RED26: forged unrelated Instance save fields were accepted. Narrow local
  save guard now accepts only info_cache/pci_requests/pci_devices/device_metadata.
  Fresh authoritative NIC receiver loads flavor and resets serialized nested
  dirty flags before effects (embedded flavor carried pre-existing changes).
  `green26-fresh-read`: 5/5, 1.118s, including actual PCI/independent NIC/native
  positives and fixed-IP. Wrong owner/revision/PCI identity/requester all refuse.
* RED27: installed OVS native callback ran after late commit poisoned the scope.
  At that historical checkpoint, checks followed commit_block and the entire
  installed callback loop; they did not guard between callbacks. The combined
  review fix below adds the per-callback boundary and proves it explicitly.
  Covered by current full module run and filter-green1 (15/15, 0.389s), also
  corrected legacy MidoNet success TAP arguments and concurrent unscoped helper.
* `release-uncertainty`: 5/5, 1.184s. Lost DELETE/unbind/DNS/Placement release and
  guest metadata failure stop subsequent release/cleanup; exact single mutating
  send, held local resources/grant and first-LUN exclusion are asserted.
* `regressions2`: 21/22 passed, 0.331s, selected RT/PCI/report allocation/cache/
  common descriptor cases. The old power_off contract fixture omitted kind,
  already required by accepted storage dispatch; corrected fixture only.
  Its corrected case passes in `filter-green29` below.

## Owned LinuxBridge filtering completion

RED28 (`task-5a2n-red28.log`) used actual installed rewrite code and demonstrated
that the second independently owned manager erased the first bridge's rules.
The fixed `nova.privsep.network_mutation.bridge_filter` accepts only bounded
configuration plus bridge/gateway and holds existing external `nova-iptables`
lock through read, recognized-state merge, installed rewrite and one-attempt
restore. No pickled manager, generic command/code entrypoint, global dependency
mutation or publication back into the cached plugin manager. Every reused body,
method signature, wrapper and installed version is qualified inside the boundary.
Caller `binary_name` is explicitly bound into local installed manager/table/rule
bodies, since the privsep daemon's process stack may otherwise select a different
prefix. Existing namespace bridge order is preserved, target changes replace
that pair once, unrelated kernel rules remain. Unrecognized lines that the
installed rewrite would delete are rejected before restoring either family.

RED29 demonstrated IPv6 unknown state discovered after IPv4 restore. The helper
now reads both families and uses the actual installed `_apply`/`_modify_rules`
to stage exact payloads under the same lock, then performs strict restores in
IPv4→IPv6 order only after both qualify. Read order is IPv4→IPv6 before writes;
this intentional preflight prevents partial writes for unknown saved rules.

* `filter-green1`: 15/15, 0.389s (native/plugin/helper modules).
* `filter-green29`: 11/11, 0.320s; empty/current state, sequential snapshots,
  explicit daemon-different namespace, both families, unrelated counters/rules,
  exact DROP→REJECT target replacement, unknown config/state refusal, and old
  corrected contract fixture.
* `filter-remote-lifetime`: 1/1, 0.182s. A deterministic remote-boundary peer
  pauses the first actual helper inside restore, times out its caller, then
  starts a second helper. The real installed lock prevents its read/restore
  until the first helper exits. Both bridges survive and shared manager stays
  untouched. This is a local green-thread remote peer, not a running privsep
  daemon. The separate original-native-thread remote test establishes local
  zero workers != remote settlement and retained UNKNOWN/grant after late work.

## Last focused acceptance and remaining validation

`task-5a2n-package-current.log`: all four new module selectors, 86/86, 8.746s:
`nova.tests.unit.compute.test_network_mutation`,
`nova.tests.unit.network.test_mutation_adapters`,
`nova.tests.unit.privsep.test_network_mutation`,
`nova.tests.unit.virt.libvirt.test_network_adapters`.
This run used a bounded 90-second supervisor, all others 60 seconds unless
otherwise recorded in the literal COMMAND/header. No synchronous tpool setting.

`red30` was fixture-only (missing owned Neutron peer injection); `red30b` 2/2,
0.469s. `red30c` strengthens unchanged cache assertion, 1/1, 0.402s. Existing
common Instance node-write guard refuses the dispatched node change before
cache write; no new product fix was needed. First matching port removal changes
one selected port only when two ports contain the same IP.

`detach-wait-replay`: 1/1, 0.649s: actual native detach wait excludes first LUN,
no-effect revoke and handoff; duplicate receiver sends nothing; all three detach
checkpoints replay exactly through conductor; final success releases admission.
`unmanaged-power`: 2/2, 0.794s: paused and stopped config-only attach/detach;
actual native flags/scopes match, no unmanaged topology is created.

The final verification below supersedes these historical remaining items.
Independent package review is still required. Exact raw commands and baseline warnings are retained
in the named ignored logs; no runtime/cloud/installed deployed-host claim.


## Final PCI release uncertainty and verification

Self-review RED31 exposed both rollback and lost PCI-free receipt returning the
VF to the in-memory available pool before durable acknowledgement. The receiver
now plans the existing pure PciDevice.free transition on detached objects, sends
the exact typed checkpoint, and only after its acknowledged receipt invokes the
existing tracker.free_device under the same RT lock. No synthetic remote action,
rollback or workflow; no available-pool publication after a lost receipt. VF and
parent PF allocation/pools stay held even when the DB free committed but its
reply was lost. Existing unrelated tracker changes remain untouched.

`task-5a2n-green31.log`: 5/5, 1.462s, rollback/lost reply with parent VF family,
normal actual SR-IOV detach, exact receipt replay/native wait, independent NICs.
`task-5a2n-final-package.log`: 99/99, 9.595s, bounded 90-second subprocess:

```text
.venv/bin/python validation/run-unit.py
 nova.tests.unit.compute.test_network_mutation
 nova.tests.unit.network.test_mutation_adapters
 nova.tests.unit.privsep.test_network_mutation
 nova.tests.unit.virt.libvirt.test_network_adapters
 nova.tests.unit.virt.libvirt.test_network_mutation
 nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions
 nova.tests.unit.compute.test_device_mutation_contract
```

Supervisor used `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python`, literal argv is
recorded on the log's first line. No synchronous tpool environment setting.
`git diff --check`: exit0, no output. `ast.parse` on `git diff BASE --name-only
-- nova`: 29 Python files parsed; existing return-in-finally SyntaxWarning noted
above. No broad unchanged foundation suite was repeated.

Final OVO fingerprint: `1.5-b4fd7a6c6be0f99874abfc11d7fa70b4`;
InstanceDeviceMutation VERSION/MIN_VERSION1.5, explicit network support1,
unchanged independent storage supports1/2/3. Finite network checkpoint chains:

* Attach: optional pci_claimed → vif_created → cache_updated → metadata_updated
  → optional pci_allocated.
* Detach: vif_deleted (includes exact selected metadata removal) → cache_updated
  → optional pci_freed.
* Fixed-IP add/remove: cache_updated; libvirt injection remains an actual no-op.

All exact receipts bind immutable grant/seal/owner generation, input/output hash,
before/committed revision; only matching receipt revision can replay. VIF/cache/
metadata/PCI use authoritative latest selected-target merges in conductor, with
compute SQL disabled. Finish rechecks target DB cache/VIF/metadata/PCI/request and
strict native descriptor proof; managed topology delta is atomic, fixed-IP no
change does not bump revision. Unmanaged storage/NIC receipts and XML proofs keep
independent device concurrency and first-LUN exclusion while either is open.

Self-review limitations carried to the independent reviewer: filtering support
is the explicit configuration above; managed direct-physical frontend refusal
is intentional; remote lifetime test is a deterministic local boundary peer,
not a live privsep daemon. Actual subprocess/netlink/libvirt/OVS/Neutron/Placement
I/O is replaced only by deterministic peers. Installed dependency identities and
helper bodies are exercised, never a claim for deployed arbitrary plugins or
runtime hardware. Public transport/service activation and old-work drain remain
final5a2z. No outstanding implementation decision is requested.


Final source commit created after the 99-case run and AST/diff checks:
`80a1f2122998fa861490a4c28eaf59e8089a8d4d`.
`git status --short` is empty; `git diff 5f39d993aa560f8894eca7ee9eed28760ec0694a..HEAD
--check` exits0 without output. Report/logs remain ignored and untracked. No push,
merge, service/public selector activation, dependency edit or hardware operation.
Review the complete two-commit range BASE..80a1f21; checkpoint alone is incomplete.


## Read-only cached style follow-up during independent review

Root requested the missing cached-flake8 result at frozen HEAD
`80a1f2122998fa861490a4c28eaf59e8089a8d4d`. Prior final evidence contained AST and
diff checks but **not** a flake8 pass. No dependency installation, source/index/
HEAD mutation, test-suite run or fix was performed in this follow-up.

Command environment:
`PYTHONDONTWRITEBYTECODE=1`
`PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages`.
Command prefix: `.venv/bin/python -m flake8 --isolated --select=E,F,W
--ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731`.
Paths: exact 29 changed Python paths from `git diff
5f39d993aa560f8894eca7ee9eed28760ec0694a..HEAD --name-only`, appended as distinct
argv items. Full literal argv and every finding are recorded in
`task-5a2n-style-review.log`; subprocess timeout60s; **exit1**.

Classification against accepted BASE: reran the same cached prefix for all16
existing changed paths using `--stdin-display-name=<path> -`, with stdin exactly
`git show BASE:<path>`; the remaining13 paths are new. Each baseline invocation
was bounded30s; raw commands/results are in `task-5a2n-style-base.log`. Baseline
has **zero findings**. Exact unchanged-line mappings and code/message matches
therefore classify all **176 findings as introduced**, zero pre-existing;
`task-5a2n-style-classification.log` contains the complete classified list.

| Code | Count | Finding |
|---|---:|---|
| E501 | 169 | Lines longer than79 characters, predominantly new tests |
| W503 | 4 | Binary operator line breaks in network contract/receiver |
| E301 | 1 | Missing blank line in test mutation adapter |
| F401 | 1 | Unused functools import after shared storage helper extraction |
| E302 | 1 | Missing blank line after shared storage helper extraction |

Affected files/counts:

| File | Findings |
|---|---:|
| nova/compute/network_contract.py | 3 |
| nova/compute/network_mutation.py | 1 |
| nova/objects/device_mutation.py | 3 |
| nova/tests/unit/compute/test_network_mutation.py | 108 |
| nova/tests/unit/network/test_mutation_adapters.py | 8 |
| nova/tests/unit/privsep/test_network_mutation.py | 27 |
| nova/tests/unit/virt/libvirt/test_network_adapters.py | 10 |
| nova/tests/unit/virt/libvirt/test_network_mutation.py | 3 |
| nova/virt/libvirt/device_mutation.py | 11 |
| nova/virt/libvirt/storage_adapters.py | 2 |

Non-E501 exact locations: network_contract.py:142,407,417 W503;
network_mutation.py:405 W503; tests/unit/network/test_mutation_adapters.py:100
E301; virt/libvirt/storage_adapters.py:12 F401 and :40 E302. These findings are
reported for batching with the independent review; no fix or commit yet.


## Combined independent-review fix batch — I1/I2/I3 and M1/M2

Base `80a1f2122998fa861490a4c28eaf59e8089a8d4d`; sole source/test writer,
no dependencies, child agents, public activation, hardware/cloud/power, push or
merge. Used receiving-code-review skill, verified actual caller/helper seams,
and implemented the root's explicit gateway/bridge-lock/callback resolutions.

### I1 — tenant authorization then authoritative service-auth projection

Receiver preserves the existing tenant-visible port read/order, then explicitly
uses `network_api._get_client(context, admin=True)` with `_show_port` to seal the
admin resource/binding projection. Context elevation alone is never treated as
service authentication. Scoped unbind's fresh exact revalidation also uses its
admin port client; unscoped calls retain their existing tenant read. Effect-time
whole-projection checks remain strict.

Distinct user-token/member context tenant/admin Neutron views run actual API,
receiver, manager, conductor, Placement and local writers for attach/detach.
Tenant hides resource_request; admin supplies it. Tenant denial has zero admin
read, protected effect or admission record. Changed admin projection refuses
before Placement/native sends. The drift test exposed a fixture issue: assigning
restored methods bound to the original API object preserved that self when the
receiver copied it. Fixtures now remove the override, letting normal descriptors
bind to the actual owned API; duplicate redundant PCI fixture restoration was
removed. This did not require weakening product comparisons.

* `task-5a2n-fix-i1-red.log`: 3 tests, 2 errors reproducing actual attach/detach
  projection conflicts; denial passed.
* `task-5a2n-fix-i1-green.log`: 3/3, 0.811s.
* `task-5a2n-fix-i1-drift-green.log`: drift and tenant positives passed; one PCI
  fixture errored on redundant deletion, corrected as above. The final111 run
  covers all four plus complete existing PCI/cross-producer acceptance.

### I2 — strict actual Nova TAP/MidoNet helper graph

`nova.privsep.network_mutation.legacy_tap` is one finite typed entrypoint for
plug_tap/unplug_tap/plug_midonet/unplug_midonet. It validates device, UUID, MAC,
MTU and queue arguments before I/O; qualifies exact fixed Nova helper module,
name, signature and original privsep wrapper identity; reuses their bodies with
local strict process globals. Selected helpers are create_tap_dev,
_set_device_macaddr_inner, _set_device_enabled_inner, set_device_mtu,
delete_net_dev/delete_net_dev_escalated/device_exists, and libvirt MidoNet bind/
unbind. Original source files nova/privsep/linux_net.py and libvirt.py remain
unchanged. Existing locally installed concurrency/privsep dependency qualification
also runs inside the fixed entrypoint.

Each process execution uses check_exit_code=True, attempts1 and no retry delay.
A ProcessExecutionError becomes DeviceMutationConflict with the raw exception as
its cause, bypassing the original create_tap_dev ambiguous tunctl catch/fallback.
Timeouts likewise propagate. No fallback is authorized without proven no-send;
this selected boundary never infers that proof from an error. No later enable,
MAC/MTU, bind or delete follows an internally failed command. Successful command
payload/order remains original; unscoped code retains original tolerated statuses
and fallback behavior. No installed module/global/helper mutation or generic
command/code execution entrypoint.

* `task-5a2n-fix-i2-red.log`: actual process peer accepted exit2 and continued;
  focused test failed as expected.
* `task-5a2n-fix-i2-green.log`: 1/1, 0.139s; create/enable/MTU/delete stages assert
  exact send counts, sticky poison and no tunctl continuation.
* Final covering also includes actual strict MidoNet plug/unplug, TAP MAC/MTU/
  removal success, unchanged unscoped fallback and wrapper drift before I/O.

### I3 — real installed filtered LinuxBridge and remote critical sections

Gateway=True uses actual installed IptablesManager.get_gateway_rules(bridge),
then original long-form egress rule. Bounded immutable config now includes
forward_interfaces, supporting normal all and explicit interface-list rules.
Merge recognizes complete exact installed gateway/non-gateway rule groups for
DROP/REJECT, preserves non-target group order and replaces the selected group
once without stale reintroduction. Unknown state is rejected before restore,
with both address-family payloads preflighted as before. It does not publish
owned rule state back into the plugin's global manager.

`bridge_operation(config, kind, bridge, interface, ...)` is a fixed typed Nova
privileged boundary. Non-VLAN work invokes the qualified/rebound installed
ensure_bridge body and same external nova-lock_bridge inside the remote helper,
including its dependent filter operation. There is no duplicate caller-side
bridge lock. VLAN runs the original locked VLAN helper, then the bridge helper
and iptables critical section; tested order is VLAN then bridge→iptables.
The caller's explicit binary namespace/config is passed across the boundary;
remote helper construction uses that config even if daemon manager is None or
differs. Arbitrary net_attrs/custom regex remain unqualified; the actual selected
installed plugin supplies net_attrs=None. The old generic network_helper entry
rejects the bridge family, so it cannot bypass the complete remote lock scope.

* `task-5a2n-fix-i3-red.log`: actual installed plugin with
  has_traffic_filtering=False reached gateway=True refusal as expected.
* `task-5a2n-fix-i3-green.log`: 12/12, 0.350s; actual filtered plug plus filter
  qualification, exact namespace, both-family/current/unknown-state cases.
* `task-5a2n-fix-bridge-red.log`: second actual bridge body overtook the first
  after caller timeout; assertion failed with both bridges entered.
* `task-5a2n-fix-bridge-green.log`: 2/2, 0.174s. Paused actual remote bridge body
  with absent daemon manager; second gateway/non-gateway operation cannot enter
  until first bridge+filter returns; late completion cannot clear caller poison.
  Deterministic green-thread remote peer is explicitly not a live daemon test.
* Final covering includes named forward-interface gateway groups, selected
  gateway→non-gateway replacement, independent snapshots, IPv6 unknown-state
  refusal, and exact VLAN/bridge/iptables lock ordering.

### Per-callback retained-control guard

The prior code checked before and after the entire inherited callback loop.
It did not guard between callbacks. NativeTransaction.post_commit now checks
scope immediately before each callback, preserves their order, then checks before
the strict vswitchd acknowledgement. No physical defect through the selected
result-only callbacks was assumed; this closes the explicit control boundary.

`task-5a2n-fix-callback-red.log`: second callback ran after first poisoned scope.
`task-5a2n-fix-callback-green.log`: 2/2, 0.361s; later callback/ACK not entered,
plus original-native-thread actual attach success/callback-order proof retained.

### M1/M2 — source hygiene and classified warning fixtures

All176 introduced findings are fixed, without new ignores or installed formatter.
Bulk line wrapping checked AST equivalence; source-only formatting equivalence
was separately checked against80a1f21 for network_contract, OVO device_mutation,
and libvirt device_mutation. Two long test method names were shortened; historical
raw selectors stay recorded in their logs, final run selects complete modules.
Unused functools removed from storage_adapters, missing spacing corrected.
Initial fix style run found only2 leftovers (unused PCI fixture import and one
long assertion); corrected final style is clean over all29 package Python paths.

New SDK fixtures now use real keystoneauth1.session.Session with deterministic
request/project peers. Expected SDK RemovedInSDK60Warning is captured/asserted
only around the proxy's exact installed _extract_name boundary, accounting for
its existing LRU cache (cache hits emit no warning). Expected LinuxBridge
DeprecationWarning is captured/asserted at actual selected plugin calls. No global
warning filter or production behavior changed. First current adapter run passed
27/29; two failures came from assuming SDK cache hits warn; corrected fixture,
then drift test caught original-bound fixture self as described above.

Final covering log has zero RemovedInSDK60Warning output, zero deprecated
keystoneclient-session warnings and zero unclassified LinuxBridge warnings.
Inherited pbr/distutils, SQLAlchemy migration Inspector and Eventlet lock warnings
remain visible. macOS capability and import-only storage_client notices remain
explicit. Selected unchanged legacy regression setup emits inherited
VIFPortProfileOVSRepresentor PendingDeprecationWarning; recorded, not suppressed.

### Final covering commands and results

Every raw log records literal argv on its first line. Supervisor:
`PYTHONDONTWRITEBYTECODE=1 .venv/bin/python`, bounded subprocess90s for the covering
selection and60s for focused runs. No synchronous tpool setting.

`task-5a2n-fix-covering.log`: **111/111 passed, 10.163s**, command:

```text
.venv/bin/python validation/run-unit.py
 nova.tests.unit.compute.test_network_mutation
 nova.tests.unit.network.test_mutation_adapters
 nova.tests.unit.privsep.test_network_mutation
 nova.tests.unit.virt.libvirt.test_network_adapters
 nova.tests.unit.virt.libvirt.test_network_mutation
 nova.tests.unit.compute.test_device_mutation_contract
 nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions
```

`task-5a2n-fix-legacy-regression.log`: **7/7 passed, 0.410s**, same runner with
LibvirtVifTestCase selectors test_midonet_ethernet_vif_driver,
test_tap_ethernet_vif_driver, test_plug_tap_kvm_virtio,
test_plug_tap_mq_ignored_1vcpu, test_plug_tap_mq_ignored_virt_type,
test_plug_tap_mq_ignored_vif_model and test_unplug_tap.

`task-5a2n-fix-positive-qualification.log`: **3/3, 0.404s**, actual legacy
success/isolation, VLAN lock/config, actual SR-IOV typed receipt positive.

`task-5a2n-fix-static-final.log`: cached flake8 **exit0**, AST29, full diff-check
**exit0**. Exact PYTHONPATH is the previously approved cache
`/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages`.
Command `.venv/bin/python -m flake8 --isolated --select=E,F,W
--ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731`
plus all29 Python paths changed since accepted storage5f39d99; full literal
argv is in the log. No installation or broad Nova/foundation run.

OVO1.5/MIN1.5 and fingerprint unchanged; explicit support negotiation unchanged.
Public selectors/RPC/services remain inactive; no first-LUN activation. Targeted
independent re-review remains required before package acceptance/source release.

### Combined fix commit and handoff

Committed the 14 reviewed source/test paths as
`7d5e9099a8019b0e2effe20a0fc4a7badbd2b672`
(`Close network mutation review gaps at owned effect boundaries`).
Post-commit `git rev-parse HEAD` returned that exact commit and
`git status --porcelain=v1` returned no output (exit 0).
No source changed after the recorded 111-test, seven-test and final static runs.
Report/logs remain ignored. Status: DONE for implementation, targeted independent
re-review pending; no public activation or package acceptance claimed.

## Saved-rule normalization correction — R1/I3

Source release base: `7d5e9099a8019b0e2effe20a0fc4a7badbd2b672`.
Read `task-5a2n-filter-fix-brief.md` and the complete targeted re-review before
editing. Only `nova/privsep/network_mutation.py` and its privsep unit-test module
changed. No shared dependency source, public activation or runtime operation.

The IPv4 filter comparison now canonicalizes the two interface option aliases
(`--in-interface`/`-i`, `--out-interface`/`-o`) and the exact trailing default
`-j REJECT --reject-with icmp-port-unreachable` to the implicit default spelling.
This is comparison-only: matching remains whole, ordered equality against the
finite installed gateway/non-gateway candidates. Accepted non-target groups are
rewritten using those original candidates; selected target replacement and
non-target group order are unchanged. No generic firewall parser, option reorder,
new target, protocol or dynamic IPv6 rule family was added. Baseline recognition
and the version/table refusal precede normalization. Both-family preflight,
caller configuration/namespace and remote bridge/iptables locks are unchanged.

All saved-state peers in the privsep module now serialize short interface options
and explicit IPv4 default REJECT instead of echoing restore input. Three separate
positive regressions distinguish short options only, default REJECT only, and
both together. Each covers gateway and non-gateway starts with DROP and REJECT,
named eth0/eth1 forward rules, four consecutive independently read operations,
other-bridge preservation, mode/action replacement and repeat without duplicate
rules. The existing paused remote restore and paused remote bridge tests also use
realistic saved output. They retain caller poison/remote lifetime assertions.
Negatives cover non-default REJECT, an extra comment match, malformed interface
group, default REJECT argument on DROP, and an owned dynamic IPv6 REJECT rule;
each records exactly the two saves and no restore, with kernel peer unchanged.
Existing unknown-state and actual filtered LinuxBridge plugin positives remain.

### Exact validation evidence

Each log below starts with literal command argv. Subprocesses used the established
`.venv/bin/python validation/run-unit.py`, `PYTHONDONTWRITEBYTECODE=1`, bounds of
60 seconds for focused runs and 90 seconds for the final covering selection.
No synchronous tpool override, native syscall or running daemon was used.

* `task-5a2n-filter-red.log`: 4 tests in 0.218s, exit 1, three expected
  `DeviceMutationUnsupported` errors from raw saved-rule comparison; negative
  unknown-rule test passed. Short-only, default-only and combined probes each
  reached a later invocation before reproducing the refusal.
* `task-5a2n-filter-green.log`: same four selectors, **4/4, 0.292s, exit 0**.
  Selectors under `nova.tests.unit.privsep.test_network_mutation.StrictNetworkHelperTest`:
  `test_saved_short_interfaces_roundtrip`,
  `test_saved_explicit_default_reject_roundtrip`,
  `test_saved_short_interfaces_and_default_reject_roundtrip`,
  `test_saved_unknown_rules_refuse_before_either_restore`.
* `task-5a2n-filter-covering.log`: **31/31, 0.612s, exit 0**, exact command:

```text
.venv/bin/python validation/run-unit.py nova.tests.unit.privsep.test_network_mutation nova.tests.unit.virt.libvirt.test_network_adapters
```

* `task-5a2n-filter-static.log`: initial changed-path check found two E501
  lines of 80 characters; only comment/line wrapping changed afterwards and
  AST equivalence was asserted for both changed files. No suite rerun needed.
* `task-5a2n-filter-static-final.log`: **STYLE EXIT 0**, **AST parsed 2**,
  **DIFF EXIT 0**. Exact cached style command below, with
  `PYTHONDONTWRITEBYTECODE=1` and
  `PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages`:

```text
.venv/bin/python -m flake8 --isolated --select=E,F,W --ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/privsep/network_mutation.py nova/tests/unit/privsep/test_network_mutation.py
git diff 7d5e909 --check
```

The existing pbr/distutils warning remains visible in the covering output.
macOS capability/import-only storage-client notices remain explicit. No 111-case
suite or unrelated legacy rerun. These are actual installed helper/rewrite calls
with deterministic save/restore peers; no deployed iptables, privsep daemon,
kernel, hardware or arbitrary plugin qualification is claimed. Public activation,
all-writer routing/drain and runtime acceptance stay at their existing gates.
No unresolved implementation decision; narrow independent re-review remains.

Final correction commit: `4302e7a7ed7472605ede0d3691e01fa6c0ae3fc1`
(`Normalize supported saved bridge filter rule spellings`).
Post-commit `git rev-parse HEAD` confirmed that exact commit;
`git status --porcelain=v1` returned no output (exit 0). Only the two named
source/test paths are committed; report and raw logs remain ignored.
Implementation DONE; narrow re-review pending, no package acceptance claimed.
