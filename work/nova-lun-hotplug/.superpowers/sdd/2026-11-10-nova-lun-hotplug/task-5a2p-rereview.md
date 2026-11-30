# Task5a2p combined correction re-review

## Spec compliance

**✅ Compliant for the targeted I1/I2/I3 correction scope.** All three
Important findings from the full PVS review are resolved. No new Critical or
Important regression was established in the supplied fix diff.

**Task quality: Approved**, with the retained nonblocking dependency-warning
finding below. This verdict covers
`769cd860f6e927acf1e25fca2d8e72baf9dba0da` →
`4a4736572f8a77619e748218c58cd3a89d29f2aa`, one commit,26 files. It does not
release public activation or replace the later whole-branch review.

## I1 disposition — resolved

`nova/db/main/pvs_mutation.py:156` now applies the other-host NFS uncertainty
veto only to share_deny. Positive allow/reuse can therefore coexist with a
settled mapping on another host. The same function retains non-active/inactive
mapping exclusion and scans unclosed DISPATCHED/UNKNOWN share effects without
filtering them through the originating VM's current host
(`nova/db/main/pvs_mutation.py:144`). This is operation-specific handling,
not deletion of all reference checks.

The new real-controller tests prove both creation and reuse, respectively one
and zero Manila POSTs (`nova/tests/unit/compute/test_pvs_mutation.py:1745`,
`:1756`). The pending same-rule negative remains explicit at `:1767`.
The historical UNKNOWN test at `:1851` creates a real lost-create-ID outcome,
then changes local status/host and confirms the durable effect still appears
unsettled. The direct status edit is a deliberate adversarial fixture, not a
production repair operation.

Final deny remains conservative: other-host mappings are not asserted to be
different principals, so no unsupported exclusion based on current placement
was introduced. The qualified exclusive-host no-other-user branch, exact
reference recheck, ACK/exact-rule disappearance and unqualified CephX boundary
remain intact (`nova/share/mutation.py:145`,
`nova/db/main/pvs_mutation.py:189`,
`doc/source/admin/pvs-device-mutation-contract.rst:97`). This meets the fix
brief without inventing cross-cell ownership proof.

## I2 disposition — resolved

The new finite comparison at `nova/db/main/device_mutation.py:284` is used by
both ordinary begin (`:395`) and event admission
(`nova/db/main/pvs_events.py:130`). It compares old/new volume IDs, share IDs
and exact network port claims, including every sealed fixed-IP candidate.
Unresolved/empty network scope remains conservative. Boot replacement and
lifecycle stop are instance-wide; persisted/active LUN topology retains the
existing exclusive mode. Non-WAITING conflicting UNKNOWN rows remain claims;
WAITING rows acquire no native authority and remain first-LUN blockers.

Both native consumers now take the instance lock only with persisted topology
(`nova/compute/network_mutation.py:684`, `nova/compute/pvs_resize.py:193`).
Removing the unmanaged lock does not retain an incompatible whole-domain
equality requirement: the existing capture/check interfaces genuinely use
domain identity plus selected-target hashes in target_v1 mode. Managed proofs
remain strict. The focused outside-diff check below confirmed this rather than
accepting the report's assertion alone.

Evidence includes both real admission orders and same-volume refusal
(`nova/tests/unit/compute/test_pvs_mutation.py:1812`, `:1820`, `:1828`,
`:1835`), UNKNOWN same-target exclusion while permitting an unrelated volume
(`:1841`), exact/symmetric port claims and all sealed fixed-IP candidates
(`nova/tests/unit/compute/test_network_mutation.py:2334`, `:2370`). Two actual
SQLite-WAL sessions test both winner orders with a fresh-session independent
admission after the serialization collision
(`nova/tests/unit/db/main/test_device_mutation_concurrency.py:188`, `:209`).

The four real helper/receipt interleavings at
`nova/tests/unit/compute/test_network_mutation.py:2303`, `:2306`, `:2309`,
`:2312` cover extension versus ordinary NIC and deleted NIC, in both completion
orders. Their shared helper at `:2223` interleaves on the creator thread after
the outer native helper returns and before its receipt, while both operations
remain admitted. Native calls, observations and local receipts are real code
against deterministic peers; assertions include one resize, one removal,
successful records, final BDM size, removed VIF and target_v1 proof. This is
meaningful overlap/receipt evidence, not a native parallel-thread, Linux or HA
acceptance claim. The root-verified corrected RED specifically reached the old
unconditional-lock deadlock; the earlier fixture-error run is not behavioral
RED and is not counted as such.

## I3 disposition — resolved

Inspected the supplied final static log: the established35-path E/F/W checker
has **zero introduced findings**. Raw exit1 remains exactly the six unchanged
F824 findings in `nova/privsep/fs.py:271`, `:280`, `:299`, `:300`, `:362`,
`:363`; the classifier and raw output agree
(`task-5a2p-fix-final-static.log:4–15`). No new ignore or dependency change
appears in the fix. This is not reported as a pristine raw exit0.

The two SQL null comparisons use SQLAlchemy `.is_(None)` rather than Python
identity comparisons (`nova/db/main/pvs_events.py:233`,
`nova/db/main/pvs_mutation.py:172`). Existing pending observation and the new
historical UNKNOWN-share tests cover the query behavior. The remainder of the
source formatting is consistent with the root-verified35-file AST comparison;
the documented test-name/docstring normalizations do not change production
control flow. No additional semantic behavior hidden in the formatting was
identified during the full fix-diff read. The standalone-toolchain Parent F811
observation remains distinct from this established check.

## Strengths

- I1 fixes positive behavior without weakening pending-effect accounting or
  inventing principal exclusivity (`nova/db/main/pvs_mutation.py:156`).
- I2 uses one bounded resource predicate at both admission seams and keeps
  uncertain network scope conservative (`nova/db/main/device_mutation.py:284`).
- Completion tests exercise actual helper/observation/receipt paths in both
  orders, catching the native lock problem that admission-only tests miss
  (`nova/tests/unit/compute/test_network_mutation.py:2223`).
- Maintainer documentation explicitly records both resource boundaries and
  historical share-effect handling
  (`doc/source/admin/pvs-device-mutation-contract.rst:35`, `:94`).

## Issues

### Critical

None established.

### Important

None remaining from I1/I2/I3; no new blocker established in this correction.

### Minor

**M1 retained — dependency warnings, not pristine test output.** Inspected
`task-5a2p-fix-final-tests.log`: one pbr/distutils deprecation at `:4`, two
existing migration Inspector.from_engine deprecations beginning at `:6`, and
191 oslo_concurrency Eventlet-support deprecations beginning at `:8`. No
ERROR/Traceback category appeared in this completed log. These are the known
dependency/migration categories from the original review, not introduced PVS
failures. Keep their explicit classification; do not blanket-suppress warnings
or change dependencies merely to hide this noise.

## Checks performed

- Read the re-review brief, fix brief and complete fix report; retained the
  original complete brief/root clarifications and I1/I2/I3 review already read
  in this same review session. Read all260579 bytes of the provided fix diff
  once in bounded sequential chunks. No output truncation or changed-file
  function reread was needed. A narrow symbol lookup located report citations.
- Named risk: exact volume conflict checks might miss request kinds whose
  identity exists only inside a binding. Focused unchanged contract check of
  `nova/compute/storage_update_contract.py:13–42`,
  `nova/compute/storage_snapshot_contract.py:50–67`, and
  `nova/compute/storage_contract.py:49–86` confirmed top-level volume_id is
  required and bound to the BDM identity; swap also binds new_volume_id.
  Thus the new comparison does not omit those existing storage targets.
- Named risk: removing unmanaged instance locks could leave whole-domain
  proofs rejecting valid independent completion. Focused unchanged interface
  check of `nova/virt/libvirt/device_mutation.py:178–205`, `:363–418`,
  `:535–551`, `:647–683`, `:706–788` confirmed target_v1 capture, selected disk
  hashes, domain-only guard and unmanaged NIC target/removal validation.
  The initial bounded excerpts cut two function bodies; adjacent excerpts
  completed those bodies only. No broad helper/dependency audit was performed.
- Inspected final test warning categories/tail and final static raw findings/
  classifier. Accepted root-verified213/213 in20.733s, AST35 and full-range
  diffcheck/clean-HEAD evidence. No test, style, AST, git state/diff command or
  additional probe was run by this reviewer. No source/index/HEAD/branch,
  dependency, native/cloud/power mutation; this ignored report is the only
  intentional write.

## Remaining ⚠ integration and qualification limits

- ⚠ Final5a2z still owns real selector/RPC/service activation, receiver
  coverage, rollout drains, administrative routing and the core LUN connector
  consumer. The private PVS selector remains an internal interface; this
  correction is not permission to advertise support.
- ⚠ Task5b/5e still construct the real durable lifecycle parent, persist child
  intent before dispatch, restore pending/current mount references before use,
  and commit mapping status with the parent receipt. The fixed child helper
  interface is preserved (`nova/virt/libvirt/share_mount.py:5`,
  `nova/virt/libvirt/volume/mount.py:106`); actual lifecycle ownership remains
  unverified by this fix diff.
- ⚠ Task5c/7 and rollout must qualify exclusive-host NFS principal ownership,
  every relevant writer, exact server/backend terminal semantics and real
  Linux/libvirt/privsep/SAN/guest/HA behavior. General cross-cell cephx nova
  final deny remains held; the NFS declaration is not remote settlement proof.
- ⚠ Managed device=lun capacity extension remains an explicit pre-effect
  qualification limitation, with no dispatched phase and safe no-effect
  disposition (`nova/compute/pvs_resize.py:220`). Ordinary device=disk on
  completed topology remains separate supported source-test scope. Keep this
  distinction in the final acceptance and rollout material.

## Assessment

**Spec compliance: Approved for this correction gate. Task quality: Approved.**
I1/I2/I3 are closed by the code and targeted behavioral/static evidence. The
retained warnings and later lifecycle/public/deployment handoffs remain visible
and do not become completed work through this approval.
