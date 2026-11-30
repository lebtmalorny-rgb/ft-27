# Task5a2p implementation report

Status: implementation complete; independent full-package review is required.
Public activation remains off. This report and all SDD logs/notes are ignored.
Source base: `4302e7a7ed7472605ede0d3691e01fa6c0ae3fc1` on
`feature/lun-hotplug`, with accepted storage5f39d993 and network4302e7a.
Final source commit is recorded at the end after the scoped local commit.

No children, dependency changes, cloud/native/power operations, push or merge.
Used the existing SDD/executing-plans/TDD workflow and verification-before-
completion. Parent's sole-writer/affected-suite/independent-review instructions
supersede generic skill suggestions for children or a full project suite.

## Delivered contracts

- Boot2.106: selected real API admits before local replacement/reset, rechecks
  exact attached BDM/VIF/image identity, and atomically commits typed future
  policy plus receipt. ACTIVE pending_power_cycle true; STOPPED false. Direct
  old OVO replace/destroy and DB set/delete_all hit the instance write barrier.
  Completed managed topology stays unchanged; no domain/power call.
- Shares: real controller does not create mapping or save DETACHING before
  selected admission. Purpose-specific prepare/complete writers retain exact
  UUID/instance/share/old fields and commit the mapping result with its receipt.
  STOPPED allow and STOPPED/ERROR deny work. Positive allow/reuse leaves INACTIVE;
  exact successful deny removes mapping. No mount or hotplug here.
- Manila: invocation-owned SDK4.4.1 proxy preserves2.82 lock flags and string
  lock_reason; actual mutations set connect/status retries0, allow_reauthFalse,
  redirectFalse and logFalse. Polls bypass cache. Returned access ID is pinned;
  active exact-ID proof or qualified acknowledged exact-ID disappearance is
  required. Lost ID, pending/error/replaced rule, lost receipt and stale owner
  do not trigger automatic cleanup or another allow/deny.
- Qualified final deny: `[manila] share_access_nfs_scope=exclusive-host`, default
  `unqualified`. Receiver binds configured my_shared_fs_storage_ip and CONF.host
  through InstanceMapping/HostMapping cell UUID and ComputeNode ID/UUID/host/node.
  This declares exclusive principal ownership and terminal backend behavior;
  it does not prove either or settle earlier requests. Existing compute/share
  serialization plus exact durable references are checked through settlement.
  Real construction path is exercised. Other-host NFS and pending/UNKNOWN users
  cannot establish same-principal retention. Known same-host users retain rule.
  General shared CephX `nova` last deny stays unqualified/held, with mapping
  retained. Positive CephFS allow and NFS/CephFS mounts remain supported.
- Mounts: actual manager→driver→filesystem→shared singleton chain takes explicit
  lifecycle child scope with fixed intent/result, exact export/type/path and
  mapping identity. Existing generation/refcounts preserved. Last-user umount
  has one privsep attempt; uncertainty retains reference and per-resource
  exclusion, blocks new scoped/unscoped reuse, survives host generations and
  has no directory cleanup. A late remote worker cannot be inferred settled
  from local worker count or a later mount-table observation.
- Lifecycle handoff: `share_mount.prepare` and `resource_key` are available
  before parent dispatch. Task5b must restore current confirmed refs with
  `restore_owned([(intent,result),...],host)` and DISPATCHED/UNKNOWN exclusions
  with `restore_pending(intents,host)` before host_up. Task5e supplies actual
  user lifecycle construction/dispatch; Task5b supplies startup/background/
  restoration guards. The internal DB subwriter
  `nova.db.main.pvs_mutation.write_lifecycle_mount_status` is atomic with the
  later parent receipt, requires exact old mapping, and has no standalone RPC
  authority. No fake BDM/share token, new power workflow or global coordinator.
- Events: trusted controller/API and direct worker paths persist WAITING before
  acknowledgment. New first LUN is excluded by any queued row; existing active
  LUN can finish. Event admission ignores other WAITING rows, but excludes
  admitted/unclosed work. Source cell/host/node/compute and immutable resource
  binding are rechecked. Host ABA closes stale rows. Only equivalent open
  notifications coalesce; a terminal generation never absorbs a later event.
- Direct extension: finite selected capture wrapper runs before legacy action
  decorators. A notification with no prior InstanceAction can enqueue. Only
  admitted execution creates the real action and enters the original event
  path; active LUN defers without action/native work. UNKNOWN redelivery does
  not repeat the native action or action result.
- Deleted NIC: distinct trusted already-deleted branch reuses accepted native
  removal, cache/VIF/metadata/PCI/Placement receipts without fictional Neutron
  unbind/delete acknowledgment. QoS allocation and PCI release have actual
  positive tests, as does a completed managed topology. Native timeout and
  cache drift retain or stale the exact evidence, never legacy finally cleanup.
- Extension: actual installed FC/iSCSI connector/LinuxSCSI bodies perform one
  owned host scan and multipath resize. The one-shot `_multipath_resize_map`
  replaces only the installed retrying outer seam. NFS/RBD have no host rescan.
  Native LUKS offset and external LUKS2 mapping identity/capacity are checked
  before guest resize. Stopped guests never invoke live resize and require
  exact capacity. -1/skip/mismatch refuse without BDM-size save. Atomic size
  receipt follows settled exact frontend/source/capacity proof.
- `device=lun` extension is an explicit v1 qualification limitation, not a
  universal libvirt/QEMU statement. It is held BEFORE native work as
  needs_reconciliation / pvs_event_unsupported with phases={}. Exact owner/
  revision no-effect revoke is available. Ordinary device=disk extension on a
  completed managed topology is separately positive and preserves topology.
- Periodic consumer admits WAITING or finishes saved CONFIRMED event receipts;
  it never reconstructs DISPATCHED/UNKNOWN authority. Lost committed size receipt
  is observed without a second resize. Pre-effect unsupported/conflict reasons
  remain inspectable. In-progress/untagged notifications get no-effect stale
  outcomes instead of a spurious native attempt.

## Exact handoff to5a2z/5b/5c/5e

Normal maintainer contract: `doc/source/admin/pvs-device-mutation-contract.rst`.
It contains interfaces and rollout prerequisites, not raw session evidence.

InstanceDeviceMutation VERSION/MIN_VERSION1.6, fingerprint
`1.6-1c90d01d4dfd2da937eef1c84a258296`, separate PVS support1. Existing storage
support1/2/3 and network1 remain separate. No advertised public service/RPC
activation or new public HTTP family. Final5a2z must install real selectors,
receiver coverage and administrative routing; core LUN cached legacy connector
consumer remains its responsibility, untouched here.

`storage_adapters.volume_driver(host, native_control, connection_info)` again
requires no ordinary record/snapshot. Explicit `extension_volume_driver` is
selected by the PVS driver clone. Readiness review caught and tests removed a
provisional scope.snapshot['kind'] dependency. Actual run_helper/state/workers/
RPC remain in compute `_AttachInvocation`; mutation_native shares only
OwnedHelper/OwnedHost. check_native is local; RPC methods remain owner native
thread only; there is no generic new authority or fabricated journal.

`list_open(context, instance_uuid=..., project_id=...)` still returns all unclosed
rows including WAITING/UNKNOWN. New bounded history is
`InstanceDeviceMutation.list_pvs_event_history(context, instance_uuid,
project_id, limit=100, after_id=None)`: list, UUID order, integer limit1..1000;
marker must belong to that VM/project/event set. Continue with last ID until
empty. It is not a stable snapshot; repeat discovery for concurrent inserts
before a cursor. Includes closed stale/succeeded rows. Safe CLI display fields:
id, VM/project, kind/status/reason, revision, owner generation/role/host,
phase state, closure time. Never print raw request/CI/credentials/grants.

WAITING cancellation reuses `revoke_no_inflight(...,expected_revision,
expected_owner={role:None,id:None,generation:0,host:None},action_key)` and the
existing atomic action receipt. It races atomically with admission; lost
commit-reply replay is exact. Admitted no-effect refusal uses its real owner.
Admitted/UNKNOWN handling is unchanged. Invalidated DISPATCHED share evidence
stays DISPATCHED with needs_reconciliation/instance_state_changed; an invalidated
owner cannot rewrite it to UNKNOWN. Both states exclude no-inflight cleanup.

Task5c/rollout must qualify exclusive NFS principal/server/backend ownership,
Linux mountinfo/privsep behavior, exact installed helper versions, and preserve
the managed-LUN capacity limitation. No missing PVS Manila fork is inferred to
have stronger semantics; no per-mapping resource-lock cross-cell guarantee,
new global table/coordinator, force policy or different credential is supplied.

## Source/dependency qualification and limits

Pinned existing storage set: os-brick6.11.1, keystoneauth1 5.10.0,
oslo.concurrency7.1.0, python-cinderclient9.7.0. `qualify_extension` additionally
checks installed FC/iSCSI extend, LinuxSCSI extend/one-shot multipath, and LUKS
extend signatures. Existing network/Placement/VIF qualification from accepted
network report is reused unchanged (including neutronclient11.4.1 and the
installed owned SDK/native seams). Manila pins openstacksdk4.4.1/KSA5.10.0 plus
actual Proxy.request signature. Protocol scope: FC/iSCSI/NFS/RBD ordinary disks,
native LUKSv1 or owned external LUKS2; unsupported encryption is pre-effect held.
Virtiofs frontend capture accepts the fixed existing mount/passthrough/virtiofs
shape, tag identity and address; unknown layouts remain held.

Tests use real DB/OVO/conductor/controller/API/manager and installed helper bodies
with deterministic HTTP/native/privsep peers. No real API, privsep, block,
mount, network, power or cloud operations occurred. macOS runner imports missing
Linux capability symbols but fails real syscalls closed; storage_client is an
import-only unavailable-vendor shim. Legacy fake-I/O selections use the existing
NOVA_UNIT_SYNC_TPOOL=1 because sandbox denies its localhost socket. They prove
no scheduling/native Linux behavior. Owner/thread/late worker tests use the
normal scoped runner; no sync-tpool claim is substituted for them. Deployment,
Manila fork/backends, QEMU/libvirt versions and hardware/HA remain unqualified.

## Verification and RED/GREEN record

All logs are siblings named `task-5a2p-*.log`. Normal command is
`.venv/bin/python validation/run-unit.py <selectors>`. Tests print exact fully
qualified IDs. Final multi-suite logs begin with the literal command. Supervisors
used subprocess.run(timeout=60 or120) with early tool yields; no blocked long
wait or dependency installation. Counts below overlap; do not sum them as unique.

- Producer RED1/1b/2/3: real boot replacement/reset and controller create/delete
  bypasses, then7 GREEN3 cases. Initial fixture corrections were launched_at,
  controller keyword body, and an independent DB observer context.
- RED4 missing share receiver→GREEN4e9; RED5 missing production NFS qualifier→
  GREEN5b11. Required ComputeNode fixture columns corrected.
- RED6b missing mount scope→GREEN6 3; RED7 missing manager scope→GREEN7 5.
  RED6 first attempt misused TestCase.patch (fixture error, not product RED).
- RED8 no durable event module→GREEN8 13. RED9 direct event bypass, RED10 missing
  receiver→GREEN10 16 incl real deleted-NIC chain.
- RED11 missing extension→GREEN11c17 after disk address and action-start fixes.
  RED12 queued row incorrectly allowed new LUN. RED13 successor immutable
  binding wrongly included volume_size; corrected while preserving frozen target.
  GREEN13 20 incl active LUN finish, successor completion and later LUN success.
- RED14 no periodic observer→GREEN14 27; RED15 no waiting cancellation→GREEN15 1
  including committed-reply replay and admission exclusion.
- RED16 startup pending restoration/typed writer absent→GREEN16 8. RED17 lost
  host-generation refs and NFS4 mismatch→GREEN17 34. RED18 filesystem topology
  unsupported→GREEN18 full47 topology cases.
- RED19 other-host NFS user wrongly retained principal→GREEN19b29; earlier
  GREEN19 notification fixture lacked persisted flavor. Positive same-host
  reuse/retention and unqualified final deny retained.
- RED20 stopped encrypted observation lacked offset→GREEN20 5: RBD no rescan,
  stopped native offset, installed FC/iSCSI bodies and one-send multipath timeout.
- RED21 missing pre-effect held disposition and missing external mapping
  rechecks→GREEN21 3 incl -1 refusal. RED21b/21c corrected keymanager fixture then
  demonstrated only one mapping probe instead of selection/before/after.
- RED22 valid in-progress/untagged notifications rejected→GREEN22 2 incl positive
  managed ordinary-disk extension. RED23 unsupported encryption after host effect
  and invalid offset reaching resize→GREEN23 2.
- CHECK24 share fault matrix initially had3 fixture errors (controller converts
  TimeoutError to HTTP500 and DB update has explicit positional fields). Fixed;
  GREEN26 includes those cases. CHECK25 all4 deleted-event QoS/PCI/timeout/cache
  cases pass.
- RED26 startup confirmed refs missing→GREEN26 56 PVS+mount cases including late
  remote umount/new-user exclusion and generation/startup restoration.
- CHECK27 real two-session duplicate/cancel race and controller HTTP persistence
  pass; exposed pre-existing same-volume concurrency fixture incompatible with
  already accepted storage exclusion. Corrected only fixture to distinct volumes.
  CHECK28 8 passes incl boot rollback/reply loss and completed topology.
- CHECK29 CephFS allow and ERROR instance qualified deny both pass.
- RED30 readiness findings: native factory demanded ordinary record, history
  unbounded. Behavioral fixes pass; expected OVO hash change updated/tested.
- RED31 external decrypted capacity exceeded host request and still resized
  guest→GREEN31 3 incl capacity bound, positive external helper, OVO fingerprint.
- CHECK32 managed deleted event and share rollback/Ceph last deny pass. Stale-host
  test initially expected UNKNOWN; existing invalidation correctly retains
  DISPATCHED with needs_reconciliation. Assertion corrected to accepted semantics;
  GREEN32 all4 pass. No authority relaxation.
- CHECK33 exposed direct extension action decorator preceding enqueue. First
  attempted edit matched the wrong decorator prefix and did not change manager;
  GREEN33 repeated RED. Correct outer selected wrapper→GREEN33b5 including
  positive actual execution and three legacy extension selectors. GREEN34 3
  proves no-action direct request success/event result, active-LUN deferral and
  no action/native replay after UNKNOWN.

Final completed selections:

1. `task-5a2p-final-focused.log`:212 passed,16.178s; PVS/mount, full accepted
   network mutation and adapters, real DB concurrency, OVO hash and topology.
2. `task-5a2p-final-core.log`:365 passed,32.829s; PVS/mount, full ordinary v2
   conductor/native storage helpers, swap/snapshot, common DB v1/v2/concurrency,
   contract/conductor and OVO/hash.
3. `task-5a2p-final-legacy.log`:35 passed,1.004s, synchronous fake-I/O harness;
   selected existing share allow/deny and manager/libvirt extension methods,
   plus corrected controller delete fixture.
4. `task-5a2p-green32.log`:4 passed,0.958s, final exact managed-NIC/share cases.
5. `task-5a2p-green34.log`:3 passed,0.402s, final direct-extension boundary.
6. Final package selection and static result are appended after completion.

Legacy regression1 was interrupted (exit130) after tpool socket denial/hang;
never counted as passing. Regression2:59 cases/1 synthetic controller fixture
failure. Regression3:99 cases/1 fixture callback-signature failure (98 passed).
That sole failing selector was corrected and passes in final-legacy35. Original
fake mount-state constructor adapted to the extended singleton constructor;
no legacy production behavior was weakened to satisfy tests. No full Nova,
Linux-native or doc-build suite is claimed.

Static self-review: parsed every changed/new Python AST; diff whitespace and
selected indentation/trailing-whitespace rules pass. Changed-file pyflakes
finds only unchanged test_objects.py Parent redefinition at906/914, outside
this patch. Full pep8/style is not claimed. Reviewed source diffs for protected
write order, exact receipts, no cleanup on uncertainty, private activation,
non-replay, lifecycle ownership and dependency qualifications. The new maintainer
doc contains interfaces/prerequisites only; raw commands/history stay ignored.

Final package result: `task-5a2p-final-package.log` is GREEN74,5.657s after the
last direct-extension correction. Literal command:

```
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_pvs_mutation nova.tests.unit.virt.libvirt.volume.test_owned_share_mount nova.tests.unit.compute.test_network_mutation.NetworkMutationTest.test_deleted_event_on_completed_topology_updates_exact_nic_only nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions
```

Final static refresh: all35 changed/new Python ASTs parsed; `git diff --check`
exit0; pycodestyle selectE101/E111/E112/E113/E901/W291/W292/W293 exit0; pyflakes
only the exact pre-existing test_objects Parent redefinition, no new finding.
These refreshes include the final capture_extension wrapper. No unresolved
failing selector or implementation matrix case remains. Deployment qualification,
later lifecycle owner construction and public receiver activation are the
explicit handoffs above, not claims of deployed readiness or work omitted here.

## Commit and review handoff

Scoped source commit: `769cd860f6e927acf1e25fca2d8e72baf9dba0da` (`Add durable PVS boot, share and trusted event
consumers`), directly atop accepted4302e7a. 36 source/test/doc files; this
commit adds no SDD artifacts (the pre-existing tracked storage report is untouched). Post-commit `git status --short` is empty. No push/merge.
The final source range for independent review is4302e7a..769cd86. This commit is
an implementation handoff, not independent acceptance or public activation.

Root review focus: all required branches and uncertainty cases above; qualified
NFS scope and shared Ceph boundary; lifecycle pending/ref reconstruction and
parent receipt handoff; WAITING versus active-LUN serialization; direct event
capture ahead of execution decorators; exact installed extension adapters,
source/capacity proofs and managed-LUN pre-effect disposition; bounded discovery
and existing no-inflight cancellation. No concrete implementation blocker remains.

## Read-only established E/F/W follow-up during independent review

At root's request, ran the exact accepted-network cached policy at frozen
`769cd860f6e927acf1e25fca2d8e72baf9dba0da`. This was a read-only style follow-up:
no source/index/HEAD changes, dependency installation, suites or fixes. The
limited static claims above were not a full E/F/W pass. Full established style
acceptance now has the introduced findings below and remains open for the
batched independent-review correction pass.

Environment:

```
PYTHONDONTWRITEBYTECODE=1
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages
```

Exact prefix:

```
.venv/bin/python -m flake8 --isolated --select=E,F,W --ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731
```

Appended all35 Python paths from
`git diff 4302e7a7ed7472605ede0d3691e01fa6c0ae3fc1..HEAD --name-only` as separate
argv entries. Full literal command and all output:
`task-5a2p-style-review.log`. Timeout60s; exit1;346 findings.

Baseline classification used the same prefix for each of the24 existing paths
with `--stdin-display-name=<path> -` and stdin exactly
`git show 4302e7a7ed7472605ede0d3691e01fa6c0ae3fc1:<path>`; timeout30s per call.
The11 new paths have no baseline. Complete commands/results:
`task-5a2p-style-base.log`. Equal-line mappings plus exact code/message/column
matches classify340 introduced findings and6 unchanged baseline findings.
Complete classification and per-file counts: `task-5a2p-style-classification.log`.

| Introduced code | Count |
|---|---:|
| E501 |332|
| E711 |2|
| E301 |1|
| E303 |3|
| E306 |2|

The332 length findings are primarily the new integration tests (172 total
introduced findings in test_pvs_mutation.py), plus new/changed source continuations.
The two E711 findings are SQLAlchemy `closed_at == None` expressions. They
remain style findings; no blanket ignore was added.

The6 baseline findings are F824 unused global declarations in
nova/privsep/fs.py at current lines271,280,299,300,362,363. They match the accepted
base exactly. This cached flake8 toolchain does NOT emit the previously observed
standalone-venv pyflakes Parent F811 warning in test_objects.py. That warning was
already verified unchanged; it must not be counted as an introduced finding or
invented into this run's output.

Post-run HEAD remains769cd86 and `git status --short` remains empty. All output
and this appended report remain ignored. No finding has been fixed yet; root
will batch the340 introduced style findings with independent review.
