# Task5a2p combined review fix report

Review-fix base: `769cd860f6e927acf1e25fca2d8e72baf9dba0da`.
Full package base: `4302e7a7ed7472605ede0d3691e01fa6c0ae3fc1`.
Checkout: `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`, branch
`feature/lun-hotplug`. One combined I1/I2/I3 source batch; independent targeted
re-review is still required. Final5a2z and public activation remain unreleased.

## Fixed behavior and exact boundaries

### I1 — positive share operations and last-rule reference proof

`nova/db/main/pvs_mutation.py:share_references` applies the current other-host
NFS uncertainty test only to `share_deny`. A stopped VM can create or reuse its
configured-IP NFS rule while a settled other-host mapping exists. The positive
operation does not remove another mapping's grant.

Pending/error/detaching mappings still exclude possibly same-rule work. Every
unclosed same-share DISPATCHED/UNKNOWN effect remains in the reference result,
regardless of the originating VM's current placement. The new historical test
creates a real lost-create-ID UNKNOWN, simulates later host movement and stale
local status repair, and verifies that the immutable pending effect remains
unsettled. No current cell host/IP observation proves global exclusivity.

Final deny remains conservative: this fix does not exclude an other-host NFS
mapping as a proven different principal. The existing administrator-controlled
`[manila] share_access_nfs_scope=exclusive-host` construction, authoritative
cell/compute identity and configured storage IP remain prerequisites for the
qualified no-other-user positive final deny. Declaration does not waive exact
ACK/absence or durable pending-effect exclusion. Known same-principal retained
users, exact reference recheck at deny completion, unqualified default and
shared CephX `nova` final-deny refusal remain intact. No resource-lock scheme,
global reference table, invented credential or retained-ACL policy was added.
Normal NFS/CephFS positive access and scoped mount/unmount remain supported.

### I2 — resource claims and actual completion

`nova/db/main/device_mutation.py:pvs_resource_conflict(kind, request, other)` is
used by ordinary begin and trusted event admit, under the same instance row
barrier. Before persisted LUN topology:

* Volume operations compare `volume_id` and `new_volume_id`, including the two
  sides of a swap; extension claims its fixed volume.
* Share access compares `mapping.share_id`.
* Deleted VIF and ordinary network operations compare fixed port IDs. A sealed
  fixed-IP operation claims **every** candidate in its `ports` intent. An
  unresolved or empty network candidate scope cannot prove disjointness and
  conflicts conservatively with a network event. Existing ordinary/ordinary
  network requests still arbitrate through accepted `claim_ports` at seal.
* Boot replacement and lifecycle stop remain instance-wide. Boot replacement
  validates the attached-device set and atomically replaces the whole policy.
* Persisted/active LUN topology retains exclusive ordinary admission. WAITING
  itself grants no authority, blocks a new first LUN, and cannot invalidate an
  already active LUN. Event admission ignores zero-authority WAITING rows but
  excludes conflicting admitted/UNKNOWN rows.

`pvs_resize.execute` and `network_mutation.execute_deleted_event` take the
instance native lock only when persisted topology exists. Admission already
prevents creating the first LUN while either admitted row remains open. Their
unmanaged observations reuse accepted `target_v1` domain-and-selected-target
proofs; deleted NIC continues targeted metadata/cache/VIF/PCI/Placement writers.
Managed full-topology proof and locking remain unchanged. No fabricated BDM,
new native authority, owner-thread RPC exception or replay path was introduced.

Four tests run real controller/DB/OVO/conductor/manager/driver helpers and typed
receipt completion against deterministic I/O peers. They share one VM XML and
interleave on the creator thread after the outer helper returns but before its
final observation/receipt, while both rows remain admitted:

* extension completes before ordinary NIC receipt;
* ordinary NIC completes before extension receipt;
* extension completes before deleted-VIF receipt;
* deleted VIF completes before extension receipt.

Both real helper paths run; observations delegate to the original function.
Assertions require exactly one resize/removal, both closed successful records,
BDM size 2 only after completion, removed VIF and `target_v1` extension proof.
Two independent SQLite-WAL sessions also exercise each admission winner order,
then fresh-session retry succeeds for the independent resource. Same-target,
UNKNOWN, sealed multi-candidate and unresolved-candidate refusals are covered.

### I3 — full established style policy

All 340 introduced review findings are resolved. Both SQLAlchemy E711 sites use
`.is_(None)` in SQL expressions (pending-event query and historical share-effect
query); they remain exercised by the pending observer and UNKNOWN-share tests.
The final full35-path E/F/W check uses precisely the accepted cached flake8
policy, with no additional ignores. Raw exit1 is exactly the six unchanged
`nova/privsep/fs.py` F824 warnings at271,280,299,300,362,363. The verification
script maps their current lines back to unchanged base lines and rejects any
other finding. This is **zero introduced findings**, not a claim of raw exit0.
The unrelated standalone-toolchain `test_objects.Parent` F811 is not emitted by
this checker and is not used to relax policy.

Cached autopep82.3.2 and Ruff0.12.0 were used locally without installation,
dependency changes or repository configuration changes. Formatting passes
compared ASTs before every write. Final AST/compile comparison covers all35
package Python paths against the pre-format semantic snapshot. Explicit
non-behavioral exceptions: three overlong test method names shortened and one
mount handoff docstring changed from “must call this” to “calls this”. All other
formatting ASTs match. The initial attempted final AST comparison used system
Python's different AST representation and stopped at an unchanged file; the
correct established `.venv` Python3.11 comparison passes35/35.

Renamed test selectors (old raw logs retain their original names):

* `test_nonterminal_and_untagged_events_have_inspectable_no_effect_outcome`
  → `test_nonterminal_untagged_events_have_no_effect_outcome`;
* `test_direct_extension_without_action_enqueues_then_executes_original_event`
  → `test_direct_extension_creates_action_then_executes_original_event`;
* `test_direct_extension_under_active_lun_is_durable_without_action_or_native_work`
  → `test_direct_extension_under_active_lun_defers_action_and_native`.

## Exact RED/GREEN commands and outputs

All commands ran from the checkout. Test log paths below are relative to this
report directory. Every test command used `.venv/bin/python validation/run-unit.py`
without `NOVA_UNIT_SYNC_TPOOL`. Logs include fully qualified executed selectors.

I1 RED command:

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_multi_host_nfs_allow_ignores_settled_other_host_mapping nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_multi_host_nfs_reuse_ignores_settled_other_host_mapping nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_share_allow_still_excludes_pending_same_rule_mapping
```

`task-5a2p-fix-i1-red.log`:3 in0.393s, FAILED(errors=2). Both positive multi-host
requests incorrectly returned HTTP409; pending same-rule negative passed.

I1 GREEN command uses the same three selectors followed by:

```text
nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_other_host_nfs_user_cannot_qualify_retained_principal
nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_qualified_nfs_deny_waits_for_exact_rule_absence
nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_ceph_shared_nova_final_deny_stays_unqualified
```

`task-5a2p-fix-i1-green.log`:6/6 in0.996s, OK.

I2 admission RED/GREEN exact command:

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_extension_admits_with_independent_existing_volume_operation nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_independent_volume_admits_after_extension_admission nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_extension_and_ordinary_volume_keep_same_resource_exclusion
```

`task-5a2p-fix-i2-admission-red.log`:3 in0.381s, FAILED(failures=1,errors=1): both
independent orders fail; same-resource exclusion passes.
`task-5a2p-fix-i2-admission-green.log`:3/3 in0.352s, OK.

I2 completion exact command, used for initial fixture attempt, corrected RED,
and GREEN:

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_network_mutation.NetworkMutationTest.test_extension_completes_before_ordinary_nic_receipt nova.tests.unit.compute.test_network_mutation.NetworkMutationTest.test_ordinary_nic_completes_before_extension_receipt nova.tests.unit.compute.test_network_mutation.NetworkMutationTest.test_extension_completes_before_deleted_nic_receipt nova.tests.unit.compute.test_network_mutation.NetworkMutationTest.test_deleted_nic_completes_before_extension_receipt
```

* `task-5a2p-fix-i2-completion-red.log`:4 in1.144s, errors=4. **Fixture-only**:
  wrong `baseline['ordinary']` key in first two assertions, and duplicate
  autospecced notification patch (`InvalidSpecError`) in the deleted-VIF cases.
  This is not product behavioral RED.
* `task-5a2p-fix-i2-completion-red2.log`: corrected fixture. The two ordinary-NIC
  completion orders pass; the third case reaches actual `pvs_resize.execute`
  while deleted-VIF holds the unconditional instance lock, then exits1 at the
  explicit `eventlet.timeout.Timeout: 3 seconds`. Stack shows lockutils.lock →
  semaphore acquire. There is no completed4-test summary for this aborted run.
  This is the actual behavioral deadlock RED. Final test uses an explicit
  RuntimeError timeout so a regression is reported as an ordinary test error.
* `task-5a2p-fix-i2-completion-green.log`:4/4 in1.259s, OK, after managed-only
  native locking. No mocked admission/receipt or synchronous-tpool mode.

First complete semantic selection:

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_pvs_mutation nova.tests.unit.compute.test_network_mutation nova.tests.unit.db.main.test_device_mutation_concurrency
```

`task-5a2p-fix-semantic-first.log`:166/166 in19.100s, OK, including historical
UNKNOWN, exact port/all-candidate claims, per-share and both session races.

Final covering command after style changes:

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_pvs_mutation nova.tests.unit.compute.test_network_mutation nova.tests.unit.db.main.test_device_mutation nova.tests.unit.db.main.test_device_mutation_concurrency nova.tests.unit.objects.test_objects.TestObjectVersions nova.tests.unit.virt.libvirt.volume.test_owned_share_mount
```

`task-5a2p-fix-final-tests.log` exact tail:

```text
Ran 213 tests in 20.733s

OK
```

Counts overlap; do not add them as unique cases. No unrelated suite or legacy
repeat was required for AST-identical legacy formatting.

## Established static command and output

The exact expanded checker command and all35 paths appear in
`task-5a2p-fix-final-static.log`; the retained ignored script invokes it directly:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a2p-fix-verify.py
```

Checker arguments are exactly:

```text
-m flake8 --isolated --select=E,F,W --ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731
```

It uses `git diff --name-only 4302e7a7ed7472605ede0d3691e01fa6c0ae3fc1` filtered
to `.py`, validates exact unchanged baseline findings, checks all AST/compile
results, then invokes `git diff --check`. Final output:

```text
RAW STYLE EXIT 1
STYLE CLASSIFICATION: 0 introduced, 6 exact unchanged baseline F824
AST/COMPILE: 35/35; only explicit three test names and one docstring normalization
GIT DIFF --CHECK: clean
VERIFICATION EXIT 0
```

Intermediate checker output is retained as `task-5a2p-fix-style-{first,second,
third,fourth,fifth,sixth}.log` (each contains literal expanded command). These
were formatting iterations, not passing gates. The formatting audit is
`task-5a2p-fix-format.log`; cached range/indent commands are retained in
`task-5a2p-fix-format-ranges.py` and `task-5a2p-fix-indent.py`. No added ignore or
suppressed error is hidden in the final classifier.

## Warnings, interface and qualification

M1 remains explicit. Final213 test log contains191 existing
`oslo_concurrency.lockutils` Eventlet-support deprecations,1 pbr/distutils
deprecation, and2 existing migration `Inspector.from_engine` deprecations.
These dependency/migration notices are not pristine-output claims or evidence
of native failure. No blanket warning filter or dependency update was added.
Existing targeted SDK expected-warning fixtures remain intact.

OVO VERSION/MIN_VERSION remain1.6; hash remains
`1.6-1c90d01d4dfd2da937eef1c84a258296`. Independent storage1/2/3, network1 and
PVS1 negotiations are unchanged. Owner-thread-only RPC, local-only
`check_native`, actual worker accounting, durable dispatch/UNKNOWN and safe
no-effect cancellation contracts remain unchanged. Administrative queued/stale/
UNKNOWN discovery remains VM/project-bound and history paging remains bounded.

The complete package requirements continue to be covered: future boot writes,
positive and qualified shares, actual lifecycle-child mount helper/uncertainty
exclusion, durable trusted events, deleted NIC and extension consumers.
Task5b/5e still construct and dispatch the real durable lifecycle owner; this
batch adds no power flow. Task5c must qualify the fixed exclusive-host NFS
scope, real backend semantics and runtime matrix. Shared CephX final deny
remains held unless stronger qualification exists.

Managed `device=lun` extension remains a **v1 qualification limitation**, held
pre-effect as `needs_reconciliation` / `pvs_event_unsupported`, with no
dispatched phase and safe existing owner/revision no-effect revoke disposition.
Ordinary disk extension on completed managed topology remains a distinct tested
positive. This does not claim every libvirt/QEMU version lacks LUN resize.

All execution evidence is source/unit evidence with deterministic peers. The
existing macOS runner exposes import-time Linux capability constants but fails
real capability syscalls closed, and uses import-only unavailable storage_client
stub. No cloud, Manila, Neutron, native host storage, Linux/libvirt, HA/fencing or
power action was performed. Missing supplied PVS Manila runtime/fork
qualification remains a limit, not invented backend proof.

Self-review compared semantic AST differences against769cd86: source behavior
changes are confined to `pvs_resource_conflict`/`begin`, event admit, the two
managed-only locks, share reference predicate and the two SQL null expressions.
Other source changes preserve AST except the documented mount docstring. No
scope/state/native authority abstraction was moved. Maintainer contract text
records the exact new resource and reference boundaries.

## Changed tracked files

```text
doc/source/admin/pvs-device-mutation-contract.rst
nova/compute/api.py
nova/compute/manager.py
nova/compute/network_contract.py
nova/compute/network_mutation.py
nova/compute/pvs_contract.py
nova/compute/pvs_events.py
nova/compute/pvs_mutation.py
nova/compute/pvs_resize.py
nova/db/main/device_mutation.py
nova/db/main/network_mutation.py
nova/db/main/pvs_events.py
nova/db/main/pvs_mutation.py
nova/objects/device_mutation.py
nova/share/mutation.py
nova/tests/unit/api/openstack/compute/test_server_shares.py
nova/tests/unit/compute/test_network_mutation.py
nova/tests/unit/compute/test_pvs_mutation.py
nova/tests/unit/db/main/test_device_mutation_concurrency.py
nova/tests/unit/virt/libvirt/test_lun_topology.py
nova/tests/unit/virt/libvirt/volume/test_owned_share_mount.py
nova/virt/libvirt/driver.py
nova/virt/libvirt/share_mount.py
nova/virt/libvirt/storage_adapters.py
nova/virt/libvirt/volume/fs.py
nova/virt/libvirt/volume/mount.py
```

All review evidence and this report are ignored; none are staged.

## Commit and final state

Combined scoped commit:
`4a4736572f8a77619e748218c58cd3a89d29f2aa`
(`Fix PVS share admission and independent device execution`).
Commit output:26 files changed,1887 insertions(+),556 deletions(-).
`git diff --cached --check` passed before commit; `git status --short` is empty
after commit. No push/merge. The report and all logs remain ignored.

**DONE for implementation/verification; awaiting independent targeted re-review.**
No unresolved implementation blocker. Existing deployment/native qualification
limits above remain binding, and final5a2z is not released by this report.
