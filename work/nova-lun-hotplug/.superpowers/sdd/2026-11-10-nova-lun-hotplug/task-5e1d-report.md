# Task5e1d1 implementation report — managed stopped start/HARD

Status: author implementation checkpoint, pending independent original-range
review. This is bounded d1 under task-5e1d1-brief.md and the root decisions in
parent task-5e1d-brief.md, not whole-d or feature acceptance. Original immutable
BASE is dd627dafe4ce5a95b1f0db7a2f5c56847021f6b8 on feature/lun-hotplug.
Local source/tests/evidence only; no push, merge, deployment, dependency install,
real socket, native hypervisor, host power or security change was performed.

## Dependencies and exact contracts

The supplied c1 pure BootTransition/boot-input/policy provenance contract, c2
PreparedGuest/typed materialization, c3 actual firmware provider and c4 initial
management source/readiness handoffs are the interfaces consumed here. c4's final
versions supersede historical c1/c2/c3/b version statements. Actual stop remains
the accepted b body with c4 snapshot2/readiness2 corrections. The resource-cleanup
handoff was examined only for reached old hard/start helpers; d1 deliberately
uses retained-resource managed reconstruction and does not invoke cleanup or
undefine. Remaining cleanup/recovery/delete regressions were not replaced or
claimed fixed.

| Contract | This checkpoint |
| --- | --- |
| InstanceDeviceMutation VERSION / MIN | 1.19 / 1.19 |
| OVO fingerprint | 1.19-b992f5ea0da11cf664a55678f68dd8a4 |
| Service and guest-plan/target/offloaded/local-power/attach/adoption floor | 81 |
| Compute RPC | 6.13; new exact start/HARD token and handoff generation |
| Start readiness | exact integer 1, actual LibvirtDriver only |
| Stop readiness / stop RPC | unchanged exact integer 2 / 6.12 |
| Local-power snapshot / boot inputs | unchanged 2 / 1 |
| Guest plan / topology object | unchanged 2 / 1.4 |
| VolumeHotplugOperation / scheduler / PVS API | unchanged 1.2 / 4.6 / 2.108 |
| Firmware wire | version1, fixed added local_power purpose; no caller paths |

Nearest previous Service80, OVO1.18 and incompatible compute wire cannot be used
for new protected admission/effects. Shared floors move with the global MIN;
no Service-only upgrade assumption. Machine.boot remains exact c1 version1,
no schema migration or default capability enablement.

## Actual route and protected preparation

API.start / API.reboot(HARD) -> API._hard_reboot -> selected actual producer ->
computeRPC.require_local_start -> atomic local_power_admit -> action record ->
CAS handoff -> start_instance/reboot_instance token delivery -> per-instance lock
and fixed compute claim -> own LocalPowerSession -> current guest inputs, actual
network/BDI/share reads -> local_power.Start.prepare -> actual LibvirtDriver
power_on/reboot -> finite Start.execute -> fixed OVO/DB terminal writer.

The API branches precede legacy task saves. The manager branches precede legacy
mount/reboot bodies. Direct selected _power_on/_reboot_instance, driver public
untracked calls and the accepted private _hard_reboot boundary refuse before
legacy helpers. No entire old power_on/_hard_reboot body is hidden in one phase.
Legacy power_on delegates _hard_reboot; that body destroys, cleans resources,
undefines, may repair images/mdevs and constructs/effects XML. Managed d1 instead
retains qualified current resources and accounts the actually reached necessary
helpers below. Feature-OFF unmanaged public delegation remains unchanged.

Preparation binds the immutable admitted source host/node/vm/task/power/image,
BDMs/current connection infos, full boot input snapshot/policy rows/anchor,
flavor/NUMA/default-device/vCPU metadata, NIC rows, share mappings, topology and
cell/InstanceMapping/current serving engine. Current mapping validation happens
outside SQL followed by an exact same-record/engine writer; native calls never
run inside the writer. Every later writer repeats the appropriate current inputs,
owner generation/revision and topology checks.

Present original domains are captured as an actual retained Guest/connection,
UUID/run id/raw state/active bit and distinct live/config XML hashes. Layout,
controller occupancy, preserved siblings, boot/BDM/NIC association and current
same-source XML are checked before destructive HARD. An already-off original
uses that source, not fabricated absence. A truly absent domain is accepted only
for a complete accepted schema2 topology and explicit local-power mode; schema1
plus missing domain refuses. This mode does not create startup authority.

Schema1 present XML supplies a private complete source-derived schema2 boot view,
bound to original schema1 topology, protected inputs, owner/cell and source
hashes. No schema/anchor DB promotion happens in preparation. PreparedGuest keeps
one actual assembled configuration with exact local-power mode, frontend map,
BootTransition and finite clone outputs. It calls c1 prepare_boot_overlay using
fresh/default/consumed/legacy rules, then applies the desired OS and per-device
boot to the same assembly. Ordinary startup does not consume pending policy.

Before first effect preparation validates current firmware, complete existing
local backing (bounded QCOW chain, no missing-backing repair), local inventory,
all Cinder attachment/connector/provenance and crypto intents, serial endpoints,
CPU plan, shares and concrete installed VIF/plugin/helper paths. Known VGPU/PMEM
and unsupported concrete VIF restore paths reject initial management through
shared local_inventory and NativeAdapter.initial_source consumed by attach and
adoption. Empty network cache means no VIFs. No OVS connection or native scope is
created during plugin qualification. Installed empty bridge filter regex defaults
are normalized to None, preserving the existing strict no-regex grammar.
Concretely, os-vif 4.1.0's installed
vif_plug_linux_bridge/linux_bridge.py CONFIG_OPTS sets cfg.StrOpt
iptables_top_regex and iptables_bottom_regex defaults to the empty string and
passes them unchanged into IptablesManager. The installed
vif_plug_linux_bridge/iptables.py constructor defaults both parameters to None;
_modify_rules only applies each regex when its value is truthy. The invocation
capture in nova/privsep/network_mutation.py now stores
manager.iptables_top_regex or None and manager.iptables_bottom_regex or None.
Thus the two no-regex spellings share the existing finite None representation;
a nonempty regex still fails _filter_config before I/O. The actual bridge-NIC
run063 failed this readiness check and run065/frozen071 passed through the real
installed plugin after this correction. No installed package was modified.

## Effects, acknowledgement and settlement

All effects require their own persisted DISPATCHED grant. Fixed phase order
requires all predecessors CONFIRMED; no regrant/retry after DISPATCHED/UNKNOWN.
Existing invocation accounting propagates through concrete libvirt, storage,
crypto, serial, CPU, VIF and share helpers. Metadata RPC and authoritative
firmware observation happen outside live native workers. Conductor tests disable
compute SQL and assert no RPC while an owned native worker is active.

| Phase / reached body | Required result and failure behavior |
| --- | --- |
| start_stop / original Guest.poweroff | HARD active/paused sends one original destroy, then same-object OFF; stopped/absent sends none. Lost reply retains UNKNOWN; late owner reply cannot confirm. |
| start_save / original hasManagedSaveImage, managedSaveRemove(0) | After confirmed OFF, typed no-save or acknowledged removal followed by fresh same-object absence. Unknown blocks; NVRAM untouched. SUSPENDED HARD cannot restore memory. |
| stop_serial:N / release_port | Original recorded TCP endpoints, fixed release result. No config undefine. |
| start_cpu_down / real core helpers | Protected pinned CPU targets and accepted best-effort return plus actual readback. |
| start_unplug / start_plug | Actual driver VIF loop through owned concrete adapters; no swallowed unplug error or generic effect boolean from caller. |
| mount:N / actual mount_share | Fixed share mapping/source, existing shared mount manager and typed reference/native outcome; mapping rechecked every CAS. |
| guest_disk / guest_serial | Existing c2 owned Image constructor and serial reservation on the single prepared guest; no reconstruction through an unsealed second clone. |
| connect:BDM / real connect-volume/encryptor | All current intents preflighted and sealed early, then fresh provenance exactly compared before dispatch; typed current path/WWID result and atomic BDM CI update. Native LUKS1 secret and external LUKS2 helpers preserved. |
| start_cpu_up | Same protected targets, requested high governor/online state and actual readback. |
| start_define / actual Guest.create | One defineXML; exact UUID, persistent config XML/hash and inactive result, compared against approved assembly. |
| start_launch / actual Guest.launch | Confirmed definition hash/current OFF/UUID/no-save checked before createWithFlags(0); exact running UUID/live id/raw=1/active result. |
| start_observe | Two actual distinct live/config reads/read IDs, owner-generation/topology/run bindings; current connected sources and before/after run identity. Full boot/layout compare. |
| finish_start / finite terminal CAS | All expected phases/results complete, current source/inputs/owner/cell/topology; atomically publish below. No new native call. |

The same-WWID new-path case stops checking an obsolete original host pathname
only after a confirmed original OFF result. It still validates original object,
UUID/OFF/config/layout; the replacement current path comes exclusively from
confirmed connect results and strict current WWID observation. Wrong WWID blocks
before define. No destroy/disconnect/undefine cleanup runs on failure.

Firmware provider derives original/off/defined stage from actual protected phase
history. Original checks original XML hashes and actual original run; off requires
same original persistent config/OFF; defined requires confirmed definition hash
and desired boot with current inactive UUID. No caller stage/ready boolean or
fabricated post-native source is accepted. Original effect bindings are retained.
Startup/first-attach/adoption predicates are not weakened. No new provider-owned
module import was added outside its existing provenance inventory.

## Actual terminal publication and failure matrix

finish_start writes schema2 desired machine.boot and increments topology revision
only after successful actual post-native comparisons. It emits c1's exact
boot_publication, validates its owner-generation/revision/hash/policy lineage,
and publishes a matching anchor for the authoritative policy. With no policy,
NULL remains NULL and existing initialized history is preserved by c1 rules.
Consumed history is not reinterpreted as a fresh request after an intervening
accepted detach. Fresh clear, fresh replacement and protected legacy schema1
policy remain distinct. The same transaction writes finite validated vCPU JSON,
default ephemeral/swap device, selected machine metadata, share statuses and
vm_state=active/power_state=1/task_state=None/progress=0, then succeeds/closes the
actual local-power row. There is no unrestricted Instance.save or caller-driven
arbitrary final output map.

| Condition | Durable outcome |
| --- | --- |
| Bad readiness/old peer | Refuse before admission/task/action/native send. |
| Wrong host/cell/owner/revision/current inputs | Refuse current operation, no grant/effect/publication. |
| Known preparation/source/attachment/crypto/NVRAM/layout failure | No first native phase; admitted owner/task remain held. |
| Lost destroy/save/define/launch acknowledgement | UNKNOWN, needs_reconciliation, previous topology/anchor untouched, no cleanup/retry. |
| Definition changes after define | Launch phase cannot send; no second define. |
| Wrong connected WWID | No define/launch/publication; owner held. |
| Post-launch boot comparison fails | Previous topology/anchor intact; running native effect not falsely rolled back or replayed. |
| Owner-generation replaced during original destroy | Old confirm/unknown CAS refuses; DISPATCHED remains under newer owner, replacement guest untouched. |
| Duplicate delivery / stale handoff generation | Existing history returned read-only / conflict, respectively; no repeated native effects. |
| Feature-ON topology=None | Explicit Unsupported before guest input preparation/native phases; compute owner, open row and task retained. Required d2 owns completion. |

## Validation evidence

All commands execute from /Users/dmitry/Desktop/cinder/work/nova-lun-hotplug using
cached .venv Python3.11 and validation/run-unit.py, with NOVA_UNIT_SYNC_TPOOL=1
only for unit selectors. validation/task-5e1d/run.py writes exact argv/env/cwd
before each command and its exit afterward in commands.jsonl. Every raw log has a
unique localignored name and remains locally available. Tracked results.json and
raw-sha256.txt identify raw bytes without committing stdout. frozen-selectors.txt
contains exact individual method names; inherited LibvirtConnTestCase/StopTest
classes were never broadly selected. No whole-Nova run or unrelated predecessor
matrix. No aggregate claim sums overlapping focused invocations.

Focused RED/GREEN and fixture corrections are recorded in task-5e1d-work.md and
all command/result manifests, including every failure. Main transitions: missing
own input/source methods 002/003,004–006,009/010; actual API start 013–016; real
UEFI provider purpose 017/018; early attachment/crypto preflight 029/030; same-WWID
new path 031/032; definition readiness and uncertainty 033–037; existing backing
038/040; initial known flavor readiness 039/041; shared floors 042–045; ordinary
hold 053–055; concrete VIF readiness 056–059; installed empty-regex bridge issue
063/065. Other fixture mistakes are retained, not counted as product regressions
or silently removed: import order, obsolete service fixture, stale BDI, bool boot
order, nested OVO primitive transport, unittest assertRaises use, wrong expected
status, share source address/accessmode, CPU fake signature, synthetic emulator/
SMM, adoption preview-vs-accept and cancelled status, initial wrong LUN test import,
and frontend text replacement. 066 formatting findings were corrected; 067 passes.

Final frozen selection and static outcomes are recorded below after completion.

## Scope limits and mandatory next owners

D1 does not implement feature-ON ordinary topology-free start/HARD. D2 must consume
snapshot.topology=None under the same actual local-power admission/claim and
retained exclusion, implement concrete ordinary helper/metadata/native boundaries,
legacy image/backing/mdev repair and ordinary crypto/backends, finite terminal
outputs and both-order first-LUN races. It must not treat a protected-only read
followed by legacy task save as safe or fabricate managed topology/startup scope.
Interim held ordinary operations are not successful lifecycle execution.

Soft reboot/e, rebuild/shelve/delete/migration/HA/recovery and original named
5e4 regressions remain separate mandatory owners. No claim of those passing is
made by replacement d1 tests. Whole d requires d2 plus independent full original
dd627da..final-d2HEAD review. D1 itself awaits root full-report read and fresh
independent dd627da..d1HEAD review; author does not accept own work.

Native readiness is UNRUN: fake native peers prove source control/data flow only.
macOS capabilities shim, unavailable VSBD stub and synchronous tpool mean no
Linux syscall, real libvirt/QEMU/OVMF/NVRAM boot, os-brick/FC/iSCSI, device encryption,
privsep worker scheduling, real OVS/netlink/iptables, shared mount, serial socket,
firmware DAC/LSM/NSS/file ownership, observer broker credentials/actual root helper
or host qualification evidence. Existing c3 task7 runtime/artifact provenance
requirements remain mandatory. Pbr/distutils, SQLAlchemy, Eventlet and policy
warnings are retained. Capability remains opt-in and no deployment is implied.

## Final frozen results

- 071-frozen-affected: **87/87 passed**, 57.190s, no skips; one exact affected
  selection. Includes managed BIOS/UEFI stopped existing/absent start and HARD,
  suspended/paused, concrete NIC/volume/CDROM/crypto/share/CPU/serial, policy and
  schema promotion, conductor, uncertainty/late owner, entry guards/ordinary hold,
  affected attach/adoption/stop/startup and exact old-peer/fingerprint checks.
- 072-frozen-source-compile and 076-post-selection-source-compile: **38/38 Python
  file SHA256 and compile checks passed**: 36 Nova source/test files and two
  validation scripts. The manifest was prepared before selection; 072 ran during
  the frozen run and 076 afterward. Check073 also ran before selection exited.
  No Python source/test edits during or
  after the frozen selection.
- 073-frozen-efw: exit0, E/F/W using unchanged tox.ini ignore profile
  `E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,H405,W504,E731,H238`.
- 074-original-range-diff-check: exit0 for `git diff --check
  dd627dafe4ce5a95b1f0db7a2f5c56847021f6b8`.
- 075-python-version: cached Python **3.11.15**.

These are local source/unit results, not native readiness. Exact argv/env/cwd,
all 76 invocation exits, raw hashes and individual results are tracked under
validation/task-5e1d; raw stdout remains localignored. Earlier focused failures,
fixture corrections and warnings are retained, not counted into 87.

## Packaging-only correction

Packaging commit `1d3955fe73a0173e41d9f0c7cc420550c6ea4fa9` removes only this
report and task-5e1d-work.md from the Git index, preserving both physical files.
Their hashes matched before/after `git rm --cached`; this appendix is the only
subsequent report change. Tracked validation evidence remains, with a short
validation/task-5e1d/README.md describing scope and the local report pointer.

After the packaging commit, Git status was clean and read-only SHA256 comparison
confirmed all 38 frozen Python files unchanged. No source, test or validation
script was edited; no suite or native action was rerun. Original independent
review range remains `dd627dafe4ce5a95b1f0db7a2f5c56847021f6b8..1d3955fe73a0173e41d9f0c7cc420550c6ea4fa9`,
not HEAD~1. Independent review/acceptance remains pending.

Provenance wording clarification: the frozen38 paths are 36 Nova source/test
files plus two validation scripts. The manifest was prepared before 071; checks
072 (hashes/compile) and 073 (E/F/W) ran while 071 was still running, and 076 ran
after 071 exited. Earlier work-note wording “before and after selection” describes
the unchanged manifest/source binding imprecisely; it must not be read as claiming
072 completed before 071 began. Exact ordering is retained in commands.jsonl.

Documentation-only follow-up `93c65ceaac3219aeb50f73fcd85bb6bff8150045` records
that count/timing clarification in the validation README. The final independent
review range therefore extends to
`dd627dafe4ce5a95b1f0db7a2f5c56847021f6b8..93c65ceaac3219aeb50f73fcd85bb6bff8150045`.
Git status remains clean; this follow-up changes only the README, so all frozen38
hashes remain unchanged from the explicit post-packaging comparison above.
