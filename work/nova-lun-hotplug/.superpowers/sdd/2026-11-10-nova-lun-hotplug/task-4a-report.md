# Task4a — public API and admission

Status: DONE_WITH_CONCERNS, ready for independent review. All scoped source
and local verification work is complete. Commit and final verification are
recorded below. Base: `830d2c7e0119ea909b267cb7e5a644eafa137f79`, branch
`feature/lun-hotplug`. Task4b packaged client remains a separate required unit;
Task4 and the full feature are not complete merely because this server API is
available. No child agents, dependency installation or remote cloud actions.

## Public contract for Task4b

PVS maximum microversion is2.108. Exact prescribed spelling is retained:

- `POST /servers/{server_id}/os-volume_attachments`, status200.
- `DELETE /servers/{server_id}/os-volume_attachments/{volume_id}`, status202,
  empty body, including managed detach invoked with old microversions.
- Both managed responses carry `OpenStack-Volume-Hotplug-Operation-ID`,
  `Location` pointing to
  `/servers/{server_id}/os-volume_hotplug_operations/{operation_id}`, and
  `Idempotency-Key` containing the normalized/generated UUID.
- `GET` of that operation resource requires2.108 and returns
  `{"volumeHotplugOperation": {...}}`. Its explicit fields are `id`,
  `volume_id`, `kind`, `status`, `phase`, `reason_code`, `revision`,
  `created_at` and `updated_at`. Timestamps are ISO strings or null.
- Attachment GET/list add `disk_bus` and `latest_operation` at2.108;
  `latest_operation` is this same safe projection or null. Existing2.107
  `device_type` behavior is preserved. One scoped repository call supplies all
  latest operations for a list, not one call per BDM.

LUN POST requires `device_type=lun`; omitted/scsi bus only; absent/false
delete-on-termination; absent/null tag only; device absent/null or exact
`/dev/sd[a-z]+`. Standard boolean strings normalize explicitly, so the string
false cannot become true by Python truthiness. The complete internal attach
request is exactly version1/device_type lun/disk_bus scsi/
delete_on_termination false/device/tag. Detach is exactly `{"version":1}`;
identities never come from DELETE body data. The POST attachment body retains
device (possibly null), IDs, tag null, device_type lun, disk_bus scsi and
delete_on_termination false. The separate2.108 schema branch leaves ordinary
disk/CD-ROM field semantics intact and does not add disk_bus or null-tag
semantics to them.

Safe public reason codes are attach_rejected, detach_rejected,
attach_uncertain and detach_uncertain. Unknown internal codes project to null.
No request, native_intents, observations, connection_info, XML, host, paths,
OVO primitives or raw native exception text enter status/attachment/replay
responses. Fixed errors distinguish malformed UUID key, forbidden owner,
compute disk limit, unsupported request/configuration and durable conflict.

The version history and `doc/source/user/lun-hotplug.rst` document the exact
HTTP/client contract and fork status. CLI must preserve one key, poll the
operation rather than volume status, handle failed/needs_reconciliation/timeout
as non-success, and refuse unsupported2.108 without a disk fallback. No client
implementation is claimed in4a.

## Authorization, replay and admission

Instance lookup and attachment policy precede journal lookup. Supplied UUID
keys normalize through UUID parsing; absent keys are generated once. The
scoped read-only replay lookup precedes mutable volume status, lock, task state,
feature enablement and owning-compute preflight. Canonical omitted defaults
and explicit scsi/false are equivalent. Exact terminal replay remains usable
after BDM removal. Conflicting payload/kind/volume on the same project/instance
key returns409. A supplied existing LUN key cannot switch into ordinary disk
attach by changing/omitting device_type, even with an older microversion.

Fresh operations preserve ordinary server lock behavior: non-admin callers
cannot attach/detach a locked instance; exact authorized replay precedes that
mutable check. ACTIVE, no task state and an owning host are required. Actual
Cinder metadata uses get_lun_volume (real type UUID3.63), verifies project,
available status for attach, empty attached references, non-encrypted,
non-multiattach, explicit allowed type UUID, and all reserved/attaching
attachment records via attachment_get_all. Existing Nova BDM ownership is
checked too. Owning compute capability/readiness/capacity and API policy run
before journal creation. Repository admit retains its atomic instance/host/
project/task/topology checks and scoped replay recheck; no validation bypass
or optional guard was added to mutable admission.

After successful admission the API casts only the existing operation ID and
instance to reviewed compute RPC6.6. It never waits for physical execution.
A messaging failure after admission leaves the operation/guard and returns
its durable ID. Exact replay does **not** redispatch, claim, resume or clean up.
Thus a pending operation whose first cast was lost remains visible and needs
explicit administrative handling; a transport timeout does not prove native
failure. This chooses the permitted no-redispatch behavior, not the optional
pending/unclaimed transport-redelivery behavior.

Every-version DELETE consults replay/history and durable topology before
Cinder/BDM legacy routing; a completed detach does not require a surviving BDM.
New managed detach rejects a root BDM before admission. An unadopted LUN BDM
fails409 rather than reaching legacy detach. New-attach feature flags and
capacity limits do not block managed detach. UPDATE cannot set LUN
delete-on-termination true. LUN replacement/swap is rejected before ordinary
update/save or Cinder/compute effects, both at controller and compute API entry.

## Read-only history

Live owning means a present instance with deleted=false and vm_state neither
SOFT_DELETED nor DELETED. Normal project reader/admin policy and exact
server/operation/project binding are required. These checks do not change
ordinary server visibility.

Missing/archived InstanceMapping and soft-deleted/deleted instance histories
require separate `os_compute_api:os-volume-hotplug:show_deleted` admin policy
before a read-only cell scatter. The callback catches only named operation
absence and verifies server_id. Final projection rechecks the relationship.
Unavailable/timed-out/error cells or duplicate ambiguous results return503;
complete empty results return404. A known owning cell failure during instance
lookup is also503 with fixed text. No native read, reconciliation or mutation
occurs in GET. Tests cover actual absent InstanceMapping with actual scoped
cell callback, tenant denial before scatter, and unavailable-cell sentinels.

## Internal OVO and preflight contract

Added matching read-only DB/OVO APIs:

```python
VolumeHotplugOperation.get_replay(
    context, instance_uuid, project_id, volume_id, kind, request,
    idempotency_key) -> operation_or_none
VolumeHotplugOperation.get_latest_by_instance(
    context, instance_uuid, project_id, volume_ids) -> list_of_operations
```

get_replay reuses private `_replay` and `_json`, including exact conflict
semantics. Latest performs one project/instance/volume-scoped cell query,
selecting newest created_at/id per volume; callers never query per BDM.
Both methods are remotable classmethods. Actual ConductorAPI/ConductorManager,
NovaObjectSerializer and JSON wire tests reconstruct the compound return,
preserve terminal protected intent internally, and verify cross-project,
cross-instance and other-volume isolation with direct compute DB access
disabled. The existing conductor facade and all writer semantics remain.

VolumeHotplugOperation stays at this branch's unreleased1.1 with minimum1.1;
its new fingerprint is `1.1-a36fb784535fe778ff7459d43a7e702a`. Topology remains
1.0. No1.0 backport or direct-DB fallback was introduced. Service70/RPC6.6
remain the unreleased contract; stale peers missing new methods/response
fields fail rather than silently falling back.

preflight_lun_hotplug retains arguments (context, instance) and response version1;
the response now additionally requires `max_disk_devices` (strict int>=-1)
and `attach_capacity` (strict bool). new_attach_enabled is strict bool and
allowed_volume_type_ids must be a list. Owning compute constructs an unsaved
LUN candidate and calls the same pure `_get_device_name_for_instance` used
again by the executor. TooManyDiskDevices becomes attach_capacity=false,
allowing detach/readiness to remain available. There is no generic API-local
letter-count approximation or name reservation. Executor calls its helper
again with fresh BDMs, tested by reducing capacity after admission and asserting
failed status, zero external effects, no BDM and released guard.

### Real libvirt naming integration correction

Self-review traced the real LibvirtDriver naming helper into
blockinfo.get_info_from_bdm, which reads guest_format from the candidate BDM.
The previous executor candidate omitted that non-lazy-loadable field; stateful
fixtures had stubbed the naming helper. Parent explicitly approved this narrow
integration fix after the source finding.

A real-helper test first needed complete serialized flavor/old_flavor/
new_flavor fixture metadata. Those first two diagnostic errors are retained,
not represented as product RED. With the real flavor persisted through OVO,
preflight passed but real execution returned failed instead of succeeded
(real-name-red3.log). Adding **only `guest_format=None`** to the executor
candidate made it pass (real-name-green.log). No phase/guard/identity/native
effect behavior changed. The HTTP→admit→queued RPC→executor→GET→terminal replay
roundtrip now also uses the real libvirt naming helper and real conductor
serialization, plus existing stateful Cinder/domain/transport peers. It covers
attach and old-version detach, disabled admission after attach, BDM removal,
and no repeated external effects on replay.

## Validation and retained evidence

All test commands used this checkout's existing environment and runner, with
no dependency/harness changes. Common command prefix:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py
```

Logs and separate per-command exit files are under
`.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-4a-validation/`.

| Log | Observed result |
| --- | --- |
| http-red | 13 errors, fixture MockPatchObject import issue; diagnostic only |
| contracts-red | 15 tests,13 failures/2 missing-contract errors, exit1;2.108 unavailable, safe old-version routing/new OVO/capacity absent |
| http-green1 | 16 tests,1 meaningful soft-deleted-history failure plus2 BDM fixture lookup errors, exit1 |
| http-edge-red | 18 tests,1 meaningful root-managed-detach admission failure, exit1 |
| compat-diagnostic | 584 tests,2 failures/86 errors, exit1; legacy NoDB fixtures lacked explicit absent journal state, preflight expected shape/object hash needed updates |
| compat-green1 | 586 tests,7 failures, exit1; early swap BDM call expectations and real-policy admin context fixture corrected |
| compat-green2 | 587/587, exit0; API/legacy policy/RPC/OVO and first HTTP/executor roundtrip |
| capacity-red | 1 missing-capacity-field error, exit1; replaced approximate count with actual pure naming helper result |
| key-path-red | 23 tests,1 meaningful legacy-mode key-reuse failure plus1 launched_at fixture error, exit1 |
| edge-green | 34/34, exit0, including direct compute swap and9 baseline compute swap cases |
| cell-red | 2 tests,1 meaningful500-vs503 cell failure plus1 cloned-BDM fixture error, exit1 |
| final-regression | 1055/1055, exit0,101.620s; full affected selection before the final guest_format correction |
| real-name-red / red2 | 1 error each, missing flavor/old_flavor fixture; diagnostics only |
| real-name-red3 | 1 meaningful failed-vs-succeeded execution failure, exit1 |
| real-name-green | 1/1, exit0,0.943s after guest_format=None |
| final-naming-regression | 301/301, exit0,87.713s after the final field fix and real-naming HTTP roundtrip |

Exact broad selection after the common prefix:

```sh
nova.tests.unit.api.openstack.compute.test_lun_hotplug nova.tests.unit.api.openstack.compute.test_volumes nova.tests.unit.policies.test_volumes nova.tests.unit.api.openstack.test_api_version_request nova.tests.unit.api.openstack.compute.test_microversions nova.tests.unit.api.openstack.compute.test_versions nova.tests.unit.compute.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_contract nova.tests.unit.compute.test_lun_hotplug_conductor nova.tests.unit.compute.test_rpcapi nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.objects.test_lun_hotplug nova.tests.unit.objects.test_objects.TestObjectVersions nova.tests.unit.objects.test_service $(cat .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-4a-validation/swap-selection.txt)
```

The final post-field-fix selection is exactly:

```sh
nova.tests.unit.api.openstack.compute.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_contract nova.tests.unit.compute.test_lun_hotplug_conductor
```

All earlier focused red/green module/method selections are visible in each
log's test headings; test names shortened only for line length are not new
behaviors. No full-project/tox or unrelated native suites were rerun.

Exact meaningful RED selections after the same prefix (names at execution):

```sh
# contracts-red.log
nova.tests.unit.api.openstack.compute.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_contract.LunPreflightContractTest.test_preflight_reports_owning_compute_capacity_without_reservation nova.tests.unit.compute.test_lun_hotplug_conductor.LunConductorBoundaryTest.test_scoped_replay_and_latest_reads_cross_conductor_serialization
# http-edge-red.log and key-path-red.log
nova.tests.unit.api.openstack.compute.test_lun_hotplug
# capacity-red.log
nova.tests.unit.compute.test_lun_hotplug_contract.LunPreflightContractTest.test_preflight_capacity_uses_same_pure_driver_helper_as_executor
# cell-red.log
nova.tests.unit.api.openstack.compute.test_lun_hotplug.LunHotplugHTTPTest.test_unavailable_known_instance_cell_is_503_without_history_mutation nova.tests.unit.api.openstack.compute.test_lun_hotplug.LunHotplugHTTPTest.test_list_uses_one_scoped_latest_lookup_for_multiple_bdms
# real-name-red3.log and real-name-green.log
nova.tests.unit.compute.test_lun_hotplug_conductor.LunConductorBoundaryTest.test_real_libvirt_naming_helper_from_preflight_to_executor
```

Style uses the existing cached flake8 installation, isolated E/F/W selection
and established ignore list, over every changed Python file. Initial style
diagnostics were corrected, including nearby pre-existing volume-controller
indent/spacing lines. Final style and diff-check results are appended below.
Tests retain disclosed macOS syscall/storage_client/synchronous-tpool harness
limits, policy JSON/deprecation, pbr/distutils, SQLAlchemy inspector and
oslo_concurrency eventlet warnings; the test output is **not warning-free**.

Final style command:

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 $(cat .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-4a-validation/style-files.txt)
```

`style-final2.log`: exit0, empty, all changed Python files including the final
executor field correction. Earlier style-green.log retained one long test line;
it was wrapped and both later style runs passed. No blanket E501 exemption.

## Self-review and remaining scope

Reviewed schema partition/version gates, UUID/boolean normalization, headers,
same-key mode changes, authorization before replay, terminal-history ordering,
lock/quota/volume eligibility before admission, unchanged atomic guard/writers,
safe projections of actual nested native_intents, old-version detach/DOT/swap,
deleted/soft-deleted/missing-mapping history, read-only cell failures and bulk
lookup scoping. Existing disk/CD-ROM tests remain; their NoDB fixtures explicitly
model absent topology/replay and complete disk-type BDMs rather than introducing
a production read bypass. One baseline multiattach test stubs only the new LUN
swap guard because its subject is legacy attachment-count handling; real
controller and direct compute LUN swap rejection have separate DB tests.

No automatic recovery, claim takeover, native replay, new native driver effect,
container deployment, VM lifecycle operation, source-archive change or remote
mutation was added. Remaining gates are independent4a review, required4b
packaged client, later lifecycle/adoption/recovery tasks and native/SAN/HA
qualification. Public API acceptance and stateful local test success do not
establish hardware readiness. The feature remains disabled by default.

## Commit and handoff

Commit: **`0a72f8f` — Expose durable LUN hotplug API and safe operation history**.
26 scoped source/test/documentation files,1335 insertions/14 deletions.
After commit `git status --short` is empty. Both unstaged and staged
`git diff --check` passed with no output; the retained diff-check log has exit0.
Report and validation logs remain in the existing ignored SDD directory.

The last source/test run is final-naming-regression:301/301, exit0. The earlier
1055/1055 broad run is evidence for all other unchanged API/policy/RPC/DB/OVO/
service/version and legacy-swap portions, not a claim of repeating1055 after
the one-field integration correction. Final style includes that correction.
No known scoped4a correctness blocker remains; independent review,4b and the
later feature/native qualification gates remain as above.

## Review fix round 1 — I1 and M1 (2026-11-12)

Base: `0a72f8fca250c7a3368e95f6096e8c03188a0109`. The independent review
identified a real bypass through attachment projections and a missing live
journal availability handler. This section supersedes the earlier statement
that no known scoped correctness blocker remained at the initial handoff.

### Public behavior and implementation

- Operation GET and attachment detail/list now use the same
  `authorize_history(context, instance, fatal=True)` rule. A live instance is
  present, has `deleted == false`, and has neither SOFT_DELETED nor DELETED VM
  state. Live history checks `os_compute_api:os-volume-hotplug:show` with the
  instance project target. All other history checks use `show_deleted` with an
  empty target, retaining its shipped admin-only policy.
- Attachment reads retain their ordinary lookup and attachment authorization.
  At 2.108, denied history produces `latest_operation: null`, without querying
  the journal. The ordinary attachment response remains 200 when otherwise
  permitted. This also honors a custom live history policy that denies even
  admin history while permitting ordinary attachment reads. Before 2.108 the
  new fields and this history lookup remain absent.
- Authorized attachment history still uses one bulk read with the exact
  instance UUID, owning project and selected volume IDs. No change to journal
  repository/OVO signatures, hashes, versions, writes or safe field projection.
- Operation GET applies the same fixed 503 translation to instance lookup and
  live journal read for NovaException code500, oslo_db DBConnectionError and
  oslo_messaging MessagingException (including transport timeouts). It returns
  only `LUN history cell is unavailable.`; no native exception text is exposed.
  Policy enforcement remains outside the availability wrapper. Named journal
  absence and relationship mismatch remain404; Forbidden/non500 Nova errors
  are re-raised rather than relabeled503. Deleted/missing-instance admin
  scatter retains its existing incomplete/ambiguous503 behavior.

### RED/GREEN and final affected verification

All commands ran in `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`, using
the existing local environment and runner. Logs and matching `.exit` files are
in `task-4a-validation/` next to this report.

Initial focused RED selected five new tests with the usual
`NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py`
prefix and fully qualified `nova.tests.unit.api.openstack.compute.test_lun_hotplug.LunHotplugHTTPTest.`
names: `test_deleted_attachment_history_requires_admin`,
`test_row_deleted_attachment_suppresses_tenant_history`,
`test_custom_live_history_policy_preserves_attachment_visibility`,
`test_live_journal_availability_errors_are_safe_503` (subsequently split into
three independently executed exception tests), and
`test_live_journal_notfound_and_forbidden_are_not_availability`.
`review-fix-red.log`: 5 tests, 4 expected failures and one test construction
error (LunHotplugNotFound required resource_id), exit1. Fixed that fixture
argument before any production edit and split the availability cases so all
three concrete failures were independently observed.

The corrected RED and focused GREEN used exactly:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.api.openstack.compute.test_lun_hotplug
```

- `review-fix-red2.log`: 32 tests, 6 failures, no errors, 4.206s, exit1.
  Failures were deleted-state history exposure, row.deleted exposure, custom
  live history denial bypass, and each of NovaException/DBConnectionError/RPC
  timeout yielding500 instead of503. The new preserved403/404 test passed.
- `review-fix-green.log`: 32/32, 4.805s, exit0 after the scoped fix.

The final affected selection included both external reviewer repros unchanged:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp .venv/bin/python validation/run-unit.py nova.tests.unit.api.openstack.compute.test_lun_hotplug nova.tests.unit.api.openstack.compute.test_volumes nova.tests.unit.policies.test_volumes nova_task4a_review_probe.Task4aReviewProbe.test_soft_deleted_attachment_history_is_admin_only nova_task4a_review_probe.Task4aReviewProbe.test_live_operation_cell_failure_is_503
```

`review-fix-final.log`: **480/480, 11.106s, exit0**. Includes real HTTP and
policy, persisted soft-delete/deleted tenant/admin detail/list, independent
history-policy customization, no unauthorized journal reads, scoped bulk
lookup, safe failure bodies, unchanged journal revision, ordinary legacy
attachment/policy regressions and the exact external review probes.

Final style command:

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/api/openstack/compute/volume_hotplug.py nova/api/openstack/compute/volumes.py nova/tests/unit/api/openstack/compute/test_lun_hotplug.py
```

`review-fix-style.log`: empty, exit0. `git diff --check`: empty, exit0.
These remain warning-bearing local unit results: macOS capability shim,
unavailable storage_client and synchronous tpool limits; pbr/distutils,
SQLAlchemy inspector and Eventlet deprecation warnings remain (M2). No
dependency changes, native qualification, or unrelated1055/301 reruns.

### Self-review and handoff

Reviewed both consumers of the shared authorization/state rule, authorization
before journal read, retained ordinary attachment404/403 behavior, admin access
to deleted history without widening ordinary instance visibility, real stored
soft-delete/deleted states versus the explicit deleted-row guard fixture,
unchanged per-instance/project/volume repository scoping, strict safe view,
and exception classification without a catch-all. The test construction error
and all RED/GREEN outcomes are retained above. Four scoped files changed:
two API modules, HTTP regression tests and public documentation. Compute,
executor, conductor, naming helpers, policy definitions and DB/OVO are untouched.
I1/M1 have focused passing evidence; independent re-review remains required.
Task4b stays read-only until its source release; all later/native gates remain.

Fix commit: **`64a5151644bb31ba661baf81e8c8678c8d821d34` — Enforce history
policy on attachment projections and handle read outages**. Four files,
149 insertions/15 deletions. Staged `git diff --cached --check` passed;
post-commit `git status --short` is empty. This ignored report and retained
validation logs accompany the source commit for re-review.
