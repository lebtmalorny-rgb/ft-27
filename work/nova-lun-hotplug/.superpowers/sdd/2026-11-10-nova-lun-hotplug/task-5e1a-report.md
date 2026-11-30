# Task5e1a — finite local-power admission and shared read accessors

Source BASE: `1fe710bb5484e12afa41972f48d04e196bdafcef`.
Branch: `feature/lun-hotplug`. Sole source writer; no children or concurrent
source changes. Local commit: `edb87093b54c99fc3b0ff5fe6124f48c74433b91`
(`Add finite local power admission and shared lifecycle accessors`).

This report covers only the narrowed task-5e1a-brief.md. The original incomplete
5e1 report and raw logs remain unchanged. The confidence escalation led to a
bounded foundation slice; this does not constitute actual stop/start/reboot
support or acceptance of 5e1. Root and an independent reviewer retain acceptance.

## Implemented contract

Private OVO method:

```python
InstanceDeviceMutation.local_power_admit(
    context, token_id, instance_uuid, project_id, host,
    initial_owner, action, arguments)
```

`initial_owner` is the existing exact `{role:'api', id, host, generation:0}`
shape. Its API host is explicit and distinct from the admitted compute host.
No API/RPC power producer, receiver/native scope, flag or deployment change is
introduced. The method returns the protected internal journal snapshot through
existing conductor object-class transport. The generic `begin` is shared and
cannot bypass the new qualification/snapshot rules for these kinds.

| action / arguments | persisted kind and request | initial VM states | admitted task |
| --- | --- | --- | --- |
| stop / clean_shutdown:bool | lifecycle_stop, version2 + clean_shutdown | active, error | powering-off |
| start / empty | lifecycle_start, version2 | stopped | powering-on |
| reboot / reboot_type:SOFT | lifecycle_reboot_soft, version2 + reboot_type | active | rebooting |
| reboot / reboot_type:HARD | lifecycle_reboot_hard, version2 + reboot_type | active, stopped, paused, suspended, error | rebooting_hard |

Every new admission requires original task=None. A permissive ordinary hard
reboot task list is not evidence that an older executor/effect settled; admitting
an unowned old task needs an explicit later proof and is not implemented here.
Caller version/source/topology/policy evidence and extra arguments are refused.
New start/reboot kinds reject legacy version1 requests. Original version1
lifecycle_stop remains supported as its old foundation contract, corrected from
`stopping` to actual `powering-off`; it does not become an actual power API.

The Service75 publication/version anchor precedes instance and journal work.
It selects the exact nondeleted nova-compute host and requires version>=75;
report_count and updated_at are unchanged. Disabled/forced_down flags do not
change admission eligibility, and do not prove readiness, exclusion or fencing.
A version74 service refuses before task/counter mutation. Existing accepted
service/instance ordering is preserved; no external I/O occurs inside admission.

`instance_barrier(..., local_power_before=True)` is one fixed internal capture
option, not a callback or generic mutation engine. It captures the authoritative
before-image before its counter CAS and before any own task change. Its original
counter participates in the existing CAS; failure rolls the transaction back.
Other callers retain the old return value and behavior. The local caller gets
`(instance, before_image)`. No arbitrary values/state writer was added.

`action_receipts.local_power` has the following fixed protected shape:

* version=1;
* source={host,node,vm_state,task_state,power_state,image_ref,generation}, where
  generation is the original admission counter, not a native domain generation;
* full validated topology (including machine/current boot, controllers, preserved
  devices, allocations and saved WWIDs), or None for an unmanaged instance;
* current volume BDM bindings, including current attachment and protected CI;
* actual current policy_rows, policy=None or the actual succeeded policy receipt;
* initial_owner, preserved independently of later handoff/current ownership.

Desired policy has token_id, admission generation, request_hash, order,
immutable historical binding and separately authoritative current_binding.
It does not rewrite current XML, update accepted boot, or grant native authority.
An explicit clear has a real policy receipt with order=[] and differs from
policy=None. Current rows must equal that receipt's output. Stable selected boot
identities must match the historical policy; only BDM attachment_id is excluded
from this one historical-to-current comparison. UUID, volume_id, device name/
type, source/destination, image/snapshot, VIF identity and root image identity
remain exact. Both bindings are retained. Current attachment/CI authority comes
from the current volume snapshot, never a historical policy receipt. Existing
PVS policy-write/check_completion equality is unchanged. Actual connector/WWID
and native resource readiness still belong to later consumers.

## Ownership, refusal and revocation

Exact token replay compares instance, project, kind, canonical request, admitted
host and canonical initial_owner. Boolean generation substitution is rejected.
Replay returns the existing record without a counter/task write or a new owner.
Generic API→compute handoff is allowed only to the admitted host with next_step
exactly equal to the local-power kind and no phases. Claim keeps existing strict
revision/owner-generation/host/step checks. Source host/node/vm/image/task checks
bind subsequent ownership actions. Instance host/task writes cannot create an
ABA bypass while the reservation is open. Ordinary independent unmanaged device
operations retain their prior concurrency; the explicit lifecycle reservation
itself remains whole-instance exclusive, including against the first LUN.

Generic seal/apply_local/dispatch and grant consumers cannot turn version2 local
admission into the old stop power_off grant. Generic finish rejects every outcome,
and reconcile rejects these finite kinds explicitly instead of interpreting an
empty flow or finishing old stop. No native grant is created by this unit.

Admin no-effect revoke requires exact current owner/revision and current source
state. It restores only this invocation's task from its original snapshot,
rotates/disposes ownership and retains replayable history. Claimed but never
sent work can be revoked by its current owner expectation; stale API owner/revision
cannot revoke it. Any phases or phase_results on the new kind refuse revocation,
including DISPATCHED/UNKNOWN/CONFIRMED defensive-history fixtures. Those fixtures
are persisted negative controls, not executable fake power receipts.

## Shared accessor and version matrix

| accessor/callsite | retained data/behavior |
| --- | --- |
| Session.topology | original request.topology |
| Session.source_binding | original request.binding |
| Session.bindings | original request.bindings |
| TargetSession.bindings | existing destination receipt bindings override |
| Session.check_binding / TargetSession.check_binding | exact host/node and selected bindings; existing type/owner checks retained |
| startup metadata, validate_existing, connect_volume, restore_connections, prepare_resume, driver_resume, validate_connected_sources, driver_boundary | use the explicit read accessors; no new startup admissibility or power authority |
| libvirt _get_guest_config and _pre_live_migration | same topology/revision equality, qualified session type, complete layout and connection consumers through accessor |

No LocalPowerSession is constructed in this slice, and no startup-shaped
lifecycle request is fabricated. Future lifecycle consumers must implement their
own actions and winning scope while overriding these fixed read accessors.

InstanceDeviceMutation VERSION/MIN_VERSION = 1.12; fingerprint
`526795798d2a3f73b3984c1fccecb235`. Global service and new local admission floor75.
Service history75 retains computeRPC6.10: no compute wire changed. Scheduler4.6,
conductor object-class RPC3.0 and Topology1.1 remain unchanged. Existing target
floor74 still describes its prior contract; the new local admission floor is75.
Actual version tests reject object1.11 serialization and an old1.11 conductor
registry before task write. No silent data stripping/backport was added.

## Final evidence

Cached Python3.11, `validation/run-unit.py`; no installs/network/native/cloud/
power commands. Final affected selection (205/205, exit0, 34.676s):

```sh
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_local_power nova.tests.unit.db.main.test_device_mutation nova.tests.unit.compute.test_device_mutation_conductor nova.tests.unit.compute.test_lun_startup nova.tests.unit.compute.test_lun_target nova.tests.unit.objects.test_device_mutation nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions nova.tests.unit.objects.test_service.TestServiceVersion nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_adopted_current_boot_overrides_generated_default nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_adopted_uefi_same_host_restore nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_owned_local_boot_bdm_restores_and_rejects_rebind nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_defers_volume_until_full_validation nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_replaces_volume_placeholder nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_owned_startup_receipt nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_owned_config_uses_same_live_scope nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_owned_wrong_wwid_retains_without_backend > validation/task-5e1a-cover.log 2>&1
```

The only subsequent behavior change removed scheduling flags from the version
anchor, after two new positive RED cases. Covering that change, all local tests
passed (28/28, exit0, 2.140s):

```sh
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_local_power > validation/task-5e1a-final-local-cover.log 2>&1
```

Real DB/OVO/conductor tests forbid compute SQL and check that reply/observer
boundaries have no active transaction. Completed managed topology is created
through the real coordinator with fake native peers, then captured through real
conductor with both feature flags false and zero additional native events.
Shared consumers retain mixed ordinary/nativeLUKS1/externalLUKS2/CDROM/multiattach/
legacy paths, exact WWID, current boot/local BDM and UEFI assertions from the
selected existing startup/target/builder tests. Those tests preserve earlier
qualification boundaries; they are not new physical device or power proof.

Final full 13-source-path style/compile/diff check:

```sh
.venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5e1a-checks.py
```

Exit0: `compile13: OK`; `style/diff exit codes: [0, 0]`.
Exact paths, flake8 command/profile and raw output are in the adjacent
`task-5e1a-final-checks.json`. The helper uses in-memory compile, E/F/W with the
existing ignored-code profile and `git diff --check`. It was initially executed
as `validation/task-5e1a-checks.py`, then both helper/result were moved into this
ignored evidence directory and rerun there; no additional source artifact is
included in the commit.

## Complete iteration/failure record

Historical 5e1 RED1/GREEN1 and67pass, admissionRED4/GREEN4 and accessorRED1 remain
in task-5e1-report.md and their original logs; they were not claimed as current
covering evidence. All following logs are under `validation/`.

For the command table, `U` expands exactly to
`.venv/bin/python validation/run-unit.py`; `M` to
`nova.tests.unit.compute.test_lun_local_power`; `A` to
`nova.tests.unit.compute.test_lun_local_power.LocalPowerAdmissionTest`.
Each invocation redirects `> validation/<log> 2>&1` as listed.

| command after U | log | raw result / correction |
| --- | --- | --- |
| M | task-5e1a-red-foundation.log | 12 in0.852s; failures4/errors3: wrong task restore, accepted generic finish, empty reconcile IndexError, missing accessors, snapshot after counter, paused refusal; old-service fixture also hit ServiceTooOld before the intended assertion |
| A.test_old_compute_service_refuses_before_task_or_generation | task-5e1a-red-service-corrected.log | 1 in0.317s; failures1; corrected old-version fixture uses DB version update, then demonstrated actual missing floor |
| M | task-5e1a-green-foundation.log | 12 in0.811s; OK |
| M | task-5e1a-red-boundaries.log | 20 in1.377s; failures5: old versions, accepted legacy request, boolean owner replay, old conductor admitted; one test incorrectly compared raw-dict timestamp strings with OVO DateTime normalization |
| M nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions | task-5e1a-green-boundaries-hash-check.log | 21 in1.393s; failures1, expected fingerprint update; all20 boundaries passed. Timestamp assertion corrected to all non-timestamp fields; protected payload equality retained |
| A.test_changed_boot_device_identity_refuses_before_admission | task-5e1a-red-policy-binding.log | 1 in0.327s; failures1, accepted changed boot identity |
| A.test_boot_policy_tracks_current_replacement_attachment | task-5e1a-red-current-policy-binding.log | 1 in0.318s; failures1, missing current_binding |
| M | task-5e1a-green-policy.log | 24 in1.634s; OK; historical/current identity rule approved by root, changed BDM/volume/device rollback and replacement attachment positive |
| NOVA_UNIT_SYNC_TPOOL=1 U M.ManagedLocalPowerConductorTest nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions | task-5e1a-managed-hash.log | 2 in0.909s; failures1/errors1; signature changed to explicit initial_owner, so fingerprint needed update; managed fixture had not published service75 |
| same managed/hash command | task-5e1a-managed-hash-corrected.log | 2 in0.958s; OK after exact fingerprint and explicit fixture version |
| A.test_admission_rejects_caller_version_or_snapshot_evidence | task-5e1a-red-extra-arguments.log | 1 in0.262s; failures1; caller version was overwritten instead of refused |
| same extra-arguments command | task-5e1a-green-extra-arguments.log | 1 in0.232s; OK after exact argument-key validation |
| A.test_scheduling_disabled_service_still_allows_local_admission A.test_forced_down_flag_is_not_native_authority_or_admission_version | task-5e1a-red-disabled-service.log | 2 in0.305s; errors2, both positive cases raised DeviceMutationConflict at copied destination schedulability filters |
| final commands above | task-5e1a-cover.log / task-5e1a-final-local-cover.log | 205pass then28pass, no unresolved failure |

The table rows containing `NOVA_UNIT_SYNC_TPOOL=1 U` place that environment
assignment before the expanded U command, not inside its selector arguments.

Style first run: full13path flake8 existing E/F/W profile exited1 with19 line/
blank-line diagnostics, retained in task-5e1a-style-first.log. A subsequent run
passed before the two service tests; after their addition one overlong method
signature produced task-5e1a-style-final.log (exit1). Its line was wrapped without
changing the method name. Final checks JSON records clean full13path results.

A read-only diagnostic `pgrep -fl validation/run-unit.py` failed in this managed
macOS environment (`sysmon request failed... sysmond service not found`, cannot
get process list). No retry was attempted; the existing execution session and
raw completed test log provided the successful205 result. This was not a test
or native/power action, and is not used as validation evidence.

Warnings in successful covering runs: macOS capabilities shim (native syscalls
unavailable); storage_client import-only shim (no VSBD call); synchronous fake
TPOOL (no asynchronous scheduling proof); existing pbr/distutils, SQLAlchemy
Inspector.from_engine migration, and Eventlet deprecations. Failure logs also
contain pre-existing oslo_policy JSON/default-rule warnings. Output is not
warning-free; no new feature warning is hidden or reclassified as a success.

## Manifest and self-review

Changed source/test paths (13):

1. nova/compute/device_mutation_contract.py
2. nova/compute/local_power_contract.py (new)
3. nova/compute/lun_startup.py
4. nova/compute/lun_target.py
5. nova/db/main/device_mutation.py
6. nova/db/main/local_power.py (new)
7. nova/objects/device_mutation.py
8. nova/objects/service.py
9. nova/tests/unit/compute/test_lun_local_power.py (new)
10. nova/tests/unit/compute/test_lun_target.py
11. nova/tests/unit/db/main/test_device_mutation.py
12. nova/tests/unit/objects/test_objects.py
13. nova/virt/libvirt/driver.py

Self-review closed: original placeholder task mismatch; late snapshot counter;
new-kind legacy acceptance; generic old-stop completion and empty-flow reconcile;
start revoke leak; canonical owner replay; missing old service/object floor;
policy identity drift versus legitimate attachment replacement; caller version
extra-key overwrite; incorrectly copied scheduling restrictions. Existing large
journal/driver files were changed narrowly without restructuring their bodies.
No independent acceptance or full feature readiness is asserted.

## Mandatory downstream work and evidence limits

5e1b stop/force-stop/already-off; 5e1c effect-free config compatibility, serial
allocation seam, actual same-host loader/NVRAM readiness and explicit current→
desired boot overlay; 5e1d actual start/hard helper graph, source/run identity,
connect/create and uncertain cleanup; 5e1e soft/settled pre-send fallback and
complete API/RPC/boot-publication matrix remain mandatory and unimplemented here.
Actual task/metadata/share writers, domain effect settlement, delayed callbacks,
wrong-WWID retained-resource outcomes and lifecycle finish are still later work.
Rebuild/rescue/shelve/delete and5f/g/h/6/7 remain mandatory too.

SQLite real DB tests are not backend row-lock/Galera routing proof. Fake native
peers and synchronous TPOOL are not broker/SAN/guest/domain/runtime acceptance.
Current snapshot power_state/counter and service status do not prove a native
run generation or fencing. Default flags remain false in source; no deployment,
activation, push or merge was performed. Ready only for independent full-BASE
review of this bounded foundation.


## Local commit and handoff

`edb87093b54c99fc3b0ff5fe6124f48c74433b91`: 13 source/test paths,
766 insertions /42 deletions, full BASE retained above. Staged diff check passed
before commit; final `git status --short` was empty and
`git diff 1fe710bb5484e12afa41972f48d04e196bdafcef..HEAD --check` exited0.
Evidence artifacts remain in the ignored report directory / validation logs;
no unrelated files were staged. Ready for independent review, not selfaccepted.

## I1 correction — Instance lock before snapshot/topology locks

Fix BASE: `edb87093b54c99fc3b0ff5fe6124f48c74433b91`; full task BASE remains
`1fe710bb5484e12afa41972f48d04e196bdafcef`. Read the complete I1 brief and independent
review first. The source confirms the Important finding: local_power_before
previously called the topology FOR UPDATE reader before the Instance counter
CAS, while protected instance updates obtain the Instance lock first. Rollback
was atomic but did not correct that inverse lock acquisition order.

The five-line production fix conditionally adds `query.with_for_update()` to
`instance_barrier` before `query.first()` only for local_power_before. This keeps
the existing populate_existing authoritative read and obtains the Instance row
lock before any topology/snapshot query. Capture still precedes the original
counter/task mutation; exact predicates, original-counter CAS and rollback are
unchanged. The ordinary branch keeps its original CAS-first behavior. No blanket
retry, new callback engine, changed contract/version, or external I/O was added.
Actual local lock order is Service publication update → Instance FOR UPDATE →
topology FOR UPDATE/snapshot reads → original Instance counter CAS/task write →
journal publication. A preliminary nonlocking existing-token read still provides
read-only replay, as before; it is not new execution authority.

### Focused proof and limits

Added a scoped SQLAlchemy `before_execute` listener on the real selected writer
engine. The test observes statements that actually execute; it does not replace
Query, the repository, a row lock, or the DB with a mock. For the completed managed
LUN fixture, it checks that the first Instance SELECT carries FOR UPDATE, compiles
that exact SELECT with installed MySQL/PostgreSQL dialects, and checks Service →
Instance-lock → topology-lock → Instance-write ordering. It also checks the
original snapshot counter/task, exactly one admission increment, requested task,
transaction boundaries and absence of additional fake native events. The second
test is a real ordinary-volume admission control: no newly introduced initial
Instance FOR UPDATE and its counter write still precedes topology locking.

SQLite ignores row locks. Executed-statement observation and backend-dialect
compilation demonstrate the intended source/ORM ordering, not real concurrent
row scheduling or production deadlock elimination. MySQL/MariaDB/PostgreSQL/
Galera concurrency/routing qualification remains mandatory Task7 work. No DB
backend, service, dependency or network was installed or started. M1's existing
shim/deprecation/synchronous-TPOOL limitations remain visible.

### Exact I1 validation sequence

1. Test-first RED before production edit:

```sh
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_local_power.ManagedLocalPowerConductorTest.test_capture_locks_instance_before_topology_and_counter_change nova.tests.unit.compute.test_lun_local_power.LocalPowerAdmissionTest.test_generic_admission_keeps_cas_before_topology_lock > validation/task-5e1a-i1-red.log 2>&1
```

Exit1: `Ran 2 tests in 0.779s`; `FAILED (failures=1)`.
Actual managed first Instance SELECT had `locked=False` and lacked compiled
FOR UPDATE; the full executed-statement trace is retained in the raw log.
The ordinary control passed. This was the expected missing lock-intent failure,
not an import/fixture error.

2. Same focused command after the five-line fix, output redirected to
`validation/task-5e1a-i1-green.log`.
Exit0: `Ran 2 tests in 0.847s`; `OK`.

3. Fix-path style first run:

```sh
.venv/bin/python -m flake8 --isolated --select=E,F,W --ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/db/main/device_mutation.py nova/tests/unit/compute/test_lun_local_power.py > validation/task-5e1a-i1-style-first.log 2>&1
```

Exit1: two E501 diagnostics at test lines36/44 (80 characters). Wrapped those
lines; no test semantics changed. This raw failure is retained.

4. Exactly the three requested covering modules, no repeated205 selection:

```sh
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_local_power nova.tests.unit.db.main.test_device_mutation nova.tests.unit.compute.test_device_mutation_conductor > validation/task-5e1a-i1-cover.log 2>&1
```

Exit0: `Ran 97 tests in 5.608s`; `OK`.

5. Full task's13source-path E/F/W/in-memory compile and both fix/full-task diffs:

```sh
.venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5e1a-i1-checks.py
```

Exit0: `compile13: OK`; `style/diff exit codes: [0, 0, 0, 0]`.
Adjacent `task-5e1a-i1-final-checks.json` retains exact full-path flake8 arguments,
outputs and exit codes, plus compile manifest. The three diff checks are ordinary
working-tree, fix-BASE edb8709 and full-BASE1fe710b checks. Original initial-unit
helper/result files were preserved; I1 uses separate evidence files.

A read-only locator search for existing SQL event/lock compilation tests returned
no matching helpers (rg exit1), after which the focused listener was written.
This was not a failed test. No other unsuccessful I1 command/test is omitted.

Successful runs still report macOS capabilities/import-only storage_client and
synchronous TPOOL shims; pbr/distutils, SQLAlchemy Inspector.from_engine and
Eventlet deprecations. RED failure capture also includes existing policy warnings.
No new warning was silenced, and these tests are not native/asynchronous proof.

### Fix manifest, self-review and handoff

Only two source/test paths changed from fix BASE:

* `nova/db/main/device_mutation.py`: five-line conditional row-lock acquisition.
* `nova/tests/unit/compute/test_lun_local_power.py`: real statement trace helper,
  managed lock-order/before-image proof and unchanged generic-order control.

Self-review verified that capture is not moved after increment, no topology lock
precedes the new Instance lock in this path, the existing CAS/predicates remain
intact, and the generic branch has no new row-lock query. Shared accessor/builder,
OVO/service/RPC versions, defaults and actual power routes are unchanged. No5e1b
implementation or acceptance was attempted. The independent reviewer/root must
re-evaluate I1 before source acceptance; local tests do not selfaccept the unit.


I1 local fix commit: `294ff14ec84b56dedd286ebf203aaf5d45b34603`
(`Lock instance before local power snapshot capture`), parent exactly
`edb87093b54c99fc3b0ff5fe6124f48c74433b91`; two source/test paths,106 insertions.
Staged diff check passed before commit. After commit worktree was clean;
`git diff edb87093b54c99fc3b0ff5fe6124f48c74433b91..HEAD --check` and
`git diff 1fe710bb5484e12afa41972f48d04e196bdafcef..HEAD --check` exited0.
Ready for independent I1 re-review; no acceptance claim.
