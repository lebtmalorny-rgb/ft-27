# Task5e1b implementation report — bounded actual stop

Status: DONE_WITH_CONCERNS; implementation complete for independent review, with documented deferred
qualification and pre-existing delete-boundary test concerns. Not self-accepted.
Exact BASE: `294ff14ec84b56dedd286ebf203aaf5d45b34603`.
Branch: `feature/lun-hotplug`.
Commit: 70cad6746569474e36eb00e7bc50685004168352.
Workspace: `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`.

This implements actual API.stop/force_stop → compute RPC → decorated manager →
libvirt stop/serial/CPU/share body and atomic stop completion. It does not implement
start or either reboot body. Their accepted finite admission remains; generic v2
power grants and unsupported bodies remain refused. No deployment, activation,
push, merge, installs, dependencies, native power, sysfs, fencing or cloud actions.
Only test peers were used. No child agents or other source/test writers.

## Exact public/private contracts and ownership

| Boundary | Contract and actual behavior |
| --- | --- |
| API.stop / force_stop | Existing stop state decorators remain. force_stop selects enabled mutations OR existing protected state before ordinary task/progress/action writes. Existing managed instances remain protected with attach/feature flags off, including nonadmin project context. Read-only protected selection elevates context. |
| Producer | Actual `require_local_stop` probes strict wire/driver first; private `local_power_admit` uses exact API owner and fixed `{'clean_shutdown': bool}` arguments. Record action only after admission; handoff exact token/revision/compute host/next lifecycle_stop. Existing synchronous call/asynchronous cast retained. |
| RPC/service/OVO | Compute6.11, service76, InstanceDeviceMutation VERSION/MIN1.13; fingerprint `1.13-e6aa1e57e3a843285a72030d2abf46cc`. `stop_instance(..., token_id=None, generation=None)` requires valid UUID/positive exact int and6.11 when either is present. No downgrade/drop of authority. Old ordinary wire path unchanged. Service75 cannot publish actual stop body. Old conductor registry1.12 and backport1.12 refuse. |
| Manager | Actual decorated stop dispatches authorized receiver before legacy body. Untracked managed invocation refuses. `reverts_task_state` rethrows managed/token stop errors without clearing task. Fault/event decorators remain reached; they do not mint completion. Driver handshake requires actual LibvirtDriver type. |
| Receiver | Host-shared external instance UUID lock; validate token/project/instance/kind2/request/host/exact handoff. Duplicate owned or closed history returns retained record; never claims again or resends. Fresh claim has random invocation owner. Fresh instance loaded through OVO; ownership checked before inputs/native work. |
| LocalPowerSession | Finite Session subclass with explicit `snapshot`, `topology`, `source_binding`, `bindings` from protected local_power receipt. Reuses Invocation/NativeControl worker accounting and mount gate; overrides only own fixed actions and finish. No startup request/admission fabrication, reconstructed grant or generic state patcher. |
| Own DB/OVO methods | `local_power_check`, `inputs_stop`, `prepare_stop`, `dispatch`, `confirm`, `unknown`, `finish_stop` all take context/token/revision/exact owner. Prepare adds exact fixed plan; dispatch adds only next exact phase+intent; confirm validates exact grant/current revision/owner generation/result; unknown retains DISPATCHED or marks UNKNOWN. |
| Protected before-image | Existing admission snapshot remains immutable: source host/node/vm/task/power/image/generation; complete topology; current volume BDMs with UUID/attachment/CI/device fields; accepted boot-order receipt/current binding and rows. Each own DB boundary compares current topology, volume bindings, boot policy, power state, raw NUMA and share inputs. |
| Final write | One DB writer transaction checks exact ordered fixed phases and every typed confirmed output; uses existing private `write_lifecycle_mount_status`; sets vm STOPPED, Nova power4, taskNone, progress0 and terminal finish receipt together. Full prior receipts retained. No ordinary save/deactivate_all or early share INACTIVE. |

`_locked` uses accepted instance barrier/current owner and its task/source checks;
no transaction is held across libvirt, privsep, RPC or filesystem peers. Actual
SQL-disabled conductor serialization/handler/OVO/DB tests exercise dispatch,
confirm, inputs and finish, including committed reply loss. Read-only owner
checks/current boot binding OVO reads are outside native subcalls. Self-review
found a nested owner RPC in native observations; a red test reproduced it and
the final implementation separates `check_authority` from `observe/observe_off`.

## Fixed body/helper matrix

The protected stop plan has exactly profile, before, timeout, retry_interval,
decision, serial, cpu, shares. Observation has UUID, fresh live XML ID, raw state,
active, persistent, normalized policy and complete layout/backend/boot hash.
Raw active preflight accepts1/3/4 with live ID; already-off requires raw5,
inactive and no live ID. Raw6/CRASHED, transient, missing identity/domain refuse.

| Phase | Actual helper and fixed result | Uncertainty behavior |
| --- | --- | --- |
| stop_domain / clean | Original retained `_domain.shutdown()` exactly once, default native selection. Deadline starts before send. Read-only original-domain observations until timely raw5+inactive+no ID. Result `clean_observed_off`, sent true, acknowledged integer0, exact before/after. | Exception, timeout (including late successful return), raw4/shutdown-in-progress, still-active raw5, missing/replaced source/connection/owner or unjoined worker cannot confirm; no destroy fallback/retry. |
| stop_domain / nonclean | Original retained `_domain.destroy()` once, integer0 acknowledgment plus persistent original off observation. Result `destroy_returned_off`. Applies explicit clean false, effective timeout0 or qualified fresh no-ACPI AND no-QGA pre-send decision. | No recursive replacement destroy, error-to-absence success or later current-power completion. |
| stop_domain / already-off | Existing qualified persistent raw5 inactive source. No power command. `already_off_no_send`, sent false, acknowledgment null; stable before/after. | Missing domain/cached Nova power is never substitute. |
| stop_serial:N | Seal original bind TCP serial endpoints (console fallback), exact unique host/port. Release each only after confirmed stop using actual serial allocator `release_port`. Result exact endpoint + released. | Partial/exception/late release stops later children, retains earlier domain receipt. No replay. This is allocator bookkeeping, not socket/physical proof. |
| stop_cpu | Exact enabled/rawNUMA/dedicated/targets/strategy/governor plan. Actual decorated `core.set_offline/get_online` or `set_governor/get_governor`, once per target under native accounting. | Fixed `completed_best_effort` records per-core bool returned/readback or governor strings, including known busy/nonapplied. Empty target gives `not_required`. Exception/lost reply/unjoined work remains UNKNOWN and blocks shares. No legacy None success or physical-off claim. |
| mount:mappingUUID | Existing actual manager._umount_share → driver.umount_share → scoped share driver/mount manager, original export/principal/mapping identity. Last reference invokes privsep umount_once; other reference returns exact retained mounted identity. | Existing pending exclusion and host-generation reconstruction retained. No directory cleanup/retry/Manila access revoke/attachment deletion. Partial mixed shares keep DB active until full final transaction. |
| Finish | Current owner/task/host/full topology/bindings/NUMA/shares and all exact results; all child outputs immutable. | Interrupted transaction rolls all share+instance status changes back. Lost terminal reply reads succeeded receipt; no power/child replay. |

Serial, CPU and share children check original off/source continuity before and
after their work. Fixed CPU per-core boundary also checks current owner/inputs.
Native workers use the same actual Invocation; confirmation requires all joined.
No file lock, live ID, successful API return or policy enum is promoted into a
physical fence or a universal destroy-if-incarnation guarantee.

## Source identity, ordinary siblings and raw NUMA

The retained adapter validates live/config machine, full preserved frontend set,
controller/allocation selectors and saved boot grammar. Extra unknown frontend
refuses. Current BDM UUID/target/device category/bus must match; managed LUN keeps
strict CI-authorized path/WWID inspections and allocation BDM UUID. Full normalized
ordinary live AND persistent backend fingerprints are sealed and rechecked,
including boot descriptors, not merely frontend hashes. Ordinary RBD network
sibling positive retains exact BDM/attachment/CI and makes no connector/rebuild
call. Root explicitly bounded this stop proof: stop connects, rebuilds and
disconnects no ordinary backend, so new backend-to-CI regeneration proof belongs
actual start/rebuild; it is not fabricated from startup receipts or a block-only
validator here. NFS/encryption native compatibility remains existing source and
later runtime qualification, not a new tested hardware claim.

Root inspected InstanceNUMATopology lazy legacy migration writes at
instance_numa.py165-177,272-312 and approved fixed protected `stop_inputs.numa`.
The implementation never accesses `instance.numa_topology` for stop planning.
Known current namespace `nova`, Topology name/version1.3 and Cell name/version1.6,
exact envelope/data keys and required fields are checked, then pure OVO primitive
deserialization is used. Dirtyflags are removed; tuples/lists normalize identically.
Disabled CPU management seals an actual no-op without loading/migrating legacy
NUMA. Absent raw NUMA is no-op even enabled. Enabled required unknown/legacy
schema refuses before power, without migration. Actual old raw JSON unchanged
and `obj_from_db_obj` uncalled are asserted. No new migration writer/patcher.

## Qualified native profile, source evidence and limits

Fixed profile `libvirt-10-qemu-8.2-kvm-x86-stop-v1` is source qualification, NOT
installed-host detection or a caller-selected fencing boolean. Code requires
persistent KVM x86 source and stable normalized policies: poweroff destroy;
reboot restart/destroy; crash destroy/coredump-destroy/preserve; lock poweroff,
pause, ignore or stock-default-no-respawn. Watchdog and explicit lock/crash
restart are outside this bounded profile. Autostart is observed/sealed, not
treated as proof that no daemon restart can occur.

Source evidence read in accepted boundary preparation:
- [libvirt shutdown](https://libvirt.org/html/libvirt-libvirt-domain.html#virDomainShutdown), [destroy](https://libvirt.org/html/libvirt-libvirt-domain.html#virDomainDestroy), [isActive](https://libvirt.org/html/libvirt-libvirt-domain.html#virDomainIsActive): request acknowledgment versus synchronous destroy and inactive observation.
- [libvirt10 qemu_domain.c](https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_domain.c): UUID resolution; [libvirt-domain.c](https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/libvirt-domain.c): cached public ID.
- [qemu_driver.c](https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_driver.c), [qemu_process.c](https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_process.c): shutdown/destroy and same-process fake reboot; [QEMU8.2 runstate.c](https://raw.githubusercontent.com/qemu/qemu/v8.2.0/system/runstate.c): reset in existing main loop. Guest OS reset need not replace QEMU I/O lifetime.
- [domain_conf.c](https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/conf/domain_conf.c)17254-17279/25931: omitted on_lockfailure means provider DEFAULT, not poweroff.
- [nop](https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/locking/lock_driver_nop.c) inert; [lockd](https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/locking/lock_driver_lockd.c)591-595 ignores action; [lock daemon](https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/locking/lock_daemon.c)350+ owner/lease kill cleanup, no domain restart; [official sanlock documentation](https://libvirt.org/kbase/locking-sanlock.html) default lost-lock kill; [events configuration](https://libvirt.org/formatdomain.html#events-configuration) delegates default to lock manager.

Root explicitly approved `stock_default_no_respawn` for stock10 nop/lockd/sanlock;
it asserts neither which manager is installed nor whether it powers off. Pause
or other nonoff after send remains UNKNOWN. Raw tagged sanlock source failed web
cache misses through raw GitHub, blob, refs/tags and GitLab; no claim it was read.
Official sanlock docs support the bounded rule. Root directed no repeated fetch.

Task7 must qualify installed/vendor versions, lifecycle/autostart/recovery hooks,
all privileged and HA/automation lifecycle writers, daemon restart, old queued
requests and delayed executors across original precheck through final children.
The local UUID lock and fresh live XML ID cannot establish that exclusion. No
unconditional positive is claimed without it; stock libvirt has no atomic
original-incarnation CAS here. Cache/storage/FC/iSCSI/HBA durability and physical
I/O cessation were not tested. macOS local unit results are not deployed proof.

## Validation summary and remaining external concerns

One affected covering selection: **264 run, 263 pass, 1 error**,39.021s, exit1.
Exact argv/env: `task-5e1b-covering-command.json`; raw log:
`validation/task-5e1b-covering.log`. It includes all then52 stop tests, finite
local admission and first-LUN ordering, startup, SQL-disabled conductor, journal,
owned share mount, CPU API/core, OVO/version/service checks, manager share/no-share,
ordinary clean shutdown controls and private-destroy absence.

The one error is existing `LibvirtConnTestCase.test_destroy_timed_out`, which calls
public decorated destroy in NoDB fixture; unchanged `lun_startup.guarded` rejects
delete authority before timeout body. The traceback logs `Managed action delete
held: authority unavailable`. This selector is NOT passed. No independent BASE
execution claimed; source guard and test are unchanged in this unit. Delete
consumer remains parent-assigned5e4/final gate; no stop scope expansion.

After the self-review owner/native separation, all **53 then-current actual stop
tests passed**,19.358s, exit0 (`green-native-owner.log`). This supersedes original
21-case boundary failures and all child-path failures. A separately added missing
live-ID control passed1/1 (already guarded; no production change), and renamed
transient plus explicit crashed controls passed2/2. Final55 stop test methods
have passing coverage across those runs, not a claimed single55-test run.

Earlier existing `ComputeTestCase.test_stop` completed its stop assertions then
hung in terminate cleanup: terminate_instance/do_terminate_instance holds UUID
lock, _complete_deletion → protected boundary → lun_startup.boundary re-enters.
`green-native-ordinary.log` records five preceding passes, partial sixth test and
KeyboardInterrupt stack, tool exit130, no final test count. NOT a passing selector.
Root accepted separate actual unmanaged stop assertion without terminate teardown
and assigned delete cleanup to5e4/final gate. One `ps -axo` attempt was sandbox
denied; no retry or process-cleanup claim.

The final full15 changed Python paths pass E/F/W using existing ignore profile,
in-memory compile and working/full-BASE diff check; see `task-5e1b-final-checks.json`
and `validation/task-5e1b-final-static.log`. Original style36 findings were fixed;
no noqa additions or blanket ignore expansion. Static profile includes existing
E121-129/E131/E251/W504/E731 ignores as recorded in the exact command JSON.

Known warnings/limits preserved: macOS capability shim; absent storage_client
import-only stub; `NOVA_UNIT_SYNC_TPOOL=1` means no production tpool scheduling
proof; existing Eventlet, pbr/distutils and SQLAlchemy Inspector deprecations;
JSON/redundant policy warnings in failing outputs; expected DeviceBusy warning.
Early CPU tests attempted actual privsep helper start but existing fixture's
UnHelperfulClientChannel intercepted before helper/sysfs action. Corrected to
existing PrivsepFixture and fake filesystem. No installed dependency changes.

## Commands, raw failures and superseding evidence

Every unit run used cached Python3.11 `.venv/bin/python validation/run-unit.py`
with `NOVA_UNIT_SYNC_TPOOL=1`, output redirected to its named raw log. Detailed
expanded test-ID argv, exact summaries and SHA256 are in
`task-5e1b-test-evidence.json`. Early original shell selector grouping was not
separately persisted; that manifest explicitly reconstructs expanded exact cases
from raw unittest output rather than calling those original argv. Final covering
original argv/env is separately retained. Historical renamed test IDs require
corresponding current names for replay. No failed output was overwritten.

Static command:
`.venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5e1b-checks.py`.
This records full flake8 argv, compile manifest, `git diff --check` and
`git diff 294ff14ec84b56dedd286ebf203aaf5d45b34603 --check`. Final file hashes and
tracked/untracked status before commit are in `task-5e1b-manifest.json`.

| Raw log in validation/ | Exact result |
| --- | --- |
| task-5e1b-covering.log | Ran 264 tests in 39.021s; FAILED (errors=1) |
| task-5e1b-cpu-diagnostic.log | Ran 1 test in 0.711s; FAILED (failures=1) |
| task-5e1b-final-state-controls.log | Ran 2 tests in 1.078s; OK |
| task-5e1b-final-static.log | static check: compiled: 15; exit: 0; exit: 0; exit: 0 |
| task-5e1b-green-boundaries.log | Ran 21 tests in 7.789s; FAILED (failures=1) |
| task-5e1b-green-children.log | Ran 5 tests in 2.188s; FAILED (errors=3) |
| task-5e1b-green-cpu-profile.log | Ran 6 tests in 2.231s; FAILED (failures=1) |
| task-5e1b-green-final-boundaries.log | Ran 7 tests in 2.843s; FAILED (errors=1) |
| task-5e1b-green-fixtures.log | Ran 3 tests in 1.355s; OK |
| task-5e1b-green-layout-legacy.log | Ran 2 tests in 1.121s; OK |
| task-5e1b-green-native-ordinary.log | 5 passed then interrupted test_stop cleanup; exit130 |
| task-5e1b-green-native-owner.log | Ran 53 tests in 19.358s; OK |
| task-5e1b-green-ordinary-bindings.log | Ran 3 tests in 1.459s; FAILED (failures=1) |
| task-5e1b-green-path-first.log | Ran 4 tests in 1.587s; FAILED (errors=3) |
| task-5e1b-green-path-second.log | Ran 4 tests in 1.809s; FAILED (errors=3) |
| task-5e1b-green-path-third.log | Ran 4 tests in 1.744s; OK |
| task-5e1b-red-boundaries.log | Ran 21 tests in 7.690s; FAILED (failures=1, errors=2) |
| task-5e1b-red-children.log | Ran 8 tests in 3.175s; FAILED (failures=2, errors=3) |
| task-5e1b-red-cpu-profile.log | Ran 2 tests in 1.100s; FAILED (failures=1, errors=1) |
| task-5e1b-red-cpu-read.log | Ran 1 test in 0.751s; FAILED (failures=1) |
| task-5e1b-red-final-boundaries.log | Ran 9 tests in 3.755s; FAILED (errors=3) |
| task-5e1b-red-layout-legacy.log | Ran 2 tests in 1.061s; FAILED (failures=1) |
| task-5e1b-red-missing-id.log | Ran 1 test in 0.744s; OK |
| task-5e1b-red-native-owner.log | Ran 1 test in 0.923s; FAILED (failures=1) |
| task-5e1b-red-native-policy.log | Ran 2 tests in 1.103s; FAILED (failures=2) |
| task-5e1b-red-ordinary-bindings.log | Ran 3 tests in 1.499s; FAILED (failures=2) |
| task-5e1b-red-path-corrected.log | Ran 4 tests in 1.588s; FAILED (errors=3) |
| task-5e1b-red-path-ready.log | Ran 4 tests in 1.613s; FAILED (failures=3) |
| task-5e1b-red-path.log | Ran 4 tests in 1.557s; FAILED (errors=4) |
| task-5e1b-style-first.log | static check: compiled: 15; exit: 1; exit: 0; exit: 0 |
| task-5e1b-style-second.log | static check: compiled: 15; exit: 1; exit: 0; exit: 0 |
| task-5e1b-style-third.log | static check: compiled: 15; exit: 0; exit: 0; exit: 0 |
| task-5e1b-versions-cpu.log | Ran 36 tests in 2.922s; FAILED (failures=1) |

Failure explanations: initial router property setter/launch date/service defaults
were fixture preparation errors; genuine red path lacked actual stop execution.
Generic journal._grant refusal was preserved, with purpose-specific stop validator
added. Boundary21 red had missing service75 floor plus missing action-event setup
and global monotonic mock exhaustion; second21 run had only naive-vs-UTC whole-row
comparison mismatch. Child8 red exposed frontend-only backend fingerprint and
malformed timing default; NUMA dirty flags then tuple/list shape caused remaining
CPU errors. Privsep fixture absence, missing DeviceBusy.file_path, nonadmin
protected lookup and old OVO fingerprint were corrected. Native-policy2 red
exposed wrong default lock label and timeout starting after return. Layout extra
frontend and ordinary BDM binding negatives required fixed guards. Ordinary
category remaining error came from legacy=True fixture normalizing cdrom to disk;
legacy=False makes the real category test meaningful. NUMA read red showed actual
legacy migration write; protected raw inputs removed it. Owner/native red showed
nested RPC and drove separation. Green logs with failed summaries stay failed.
The missing-ID file has a red prefix but passed immediately against the existing
stop-plan guard; it is a supplemental control, not a fabricated red/green cycle.

## Manifest and self-review

15 Python source/test paths:

- `nova/compute/api.py`
- `nova/compute/local_power_contract.py`
- `nova/compute/lun_local_power.py`
- `nova/compute/manager.py`
- `nova/compute/rpcapi.py`
- `nova/db/main/local_power.py`
- `nova/db/main/startup.py`
- `nova/objects/device_mutation.py`
- `nova/objects/service.py`
- `nova/tests/unit/compute/test_lun_local_power.py`
- `nova/tests/unit/compute/test_lun_stop.py`
- `nova/tests/unit/objects/test_objects.py`
- `nova/virt/libvirt/cpu/api.py`
- `nova/virt/libvirt/driver.py`
- `nova/virt/libvirt/local_power.py`

Reviewed producer ordering, strict wire/service/object changes, decorated manager
and direct driver bypasses, own fixed grant/phase/result validation, before-image
rechecks, original target/live observations, raw off interpretation, worker joins,
serial/CPU/share result meaning, pending reference restoration, and atomic DB
finish. Reviewed no storage connect/disconnect/delete or guest creation/redefine
in stop. Reviewed old NUMA loader avoided. No generic startup grant loosening,
public arbitrary-value completion RPC, caller Boolean native proof or automatic
replay introduced. Tests use real control bodies and DB/OVO/conductor; only
external transport/native/filesystem peers and notifications are mocked.

Review concerns remain explicit: deployed profile/exclusion cannot be proven here;
legacy enabled NUMA needs separate qualification/migration before stop can proceed;
existing public delete controls are not green and remain mandatory later. Root
must read this report then run independent review from the exact full BASE through
commit, not just final edit. All5e1c-e/5e2-4/f/g/h/6/7 remain mandatory.


## Independent-review correction wave — I1, I2, I3

Fix BASE: `70cad6746569474e36eb00e7bc50685004168352`.
Original full BASE remains `294ff14ec84b56dedd286ebf203aaf5d45b34603`.
Fix commit: fb68b4649daec738b0373dcb435e03a02e07bfc7. Same sole source/test author; no children.
Read task-5e1b-fix-brief.md first, then entire task-5e1b-review.md. The independent
review's exact AST probe is a valid defect reproduction, not passing implementation
evidence. This appendix supersedes the original implementation's deadline/QGA
claims and the earlier omission of required ordinary encrypted/NFS-volume proof.
Independent re-review is still required; this is not self-acceptance.

### I1 — timely final clean witness

The prior Stop.run checked its deadline before potentially blocking owner RPC and
native observation. Both actual production-path tests reproduced late successful
stop: configured five seconds, fake external clock advanced to ten during owner
reply or domain.info, yet the first off witness authorized children and finish.
The original late-shutdown-return control did not cover this boundary.

Stop.run now checks monotonic time after `_scope` and `native_call(observe)` have
returned, before accepting even an off witness. Expiry raises conflict and keeps
the persisted stop phase UNKNOWN/DISPATCHED. One shutdown remains the only send;
no destroy fallback, serial release, CPU phase, umount, final VM/share write or
duplicate replay occurs. The tests use actual API/RPC/decorated manager/driver,
SQL-disabled conductor and actual DB/OVO, with clock/native peers fake. They assert
only stop_domain exists, share remains active, owner/task remains, and duplicate
delivery cannot resend. No timeout was added to serial/CPU/share after a timely
witness: a positive advances fake time beyond five seconds during real serial
bookkeeping, then successfully completes CPU/final stop.

### I2 — narrow output-only QGA state

Primary evidence supplied and verified by root: [libvirt channel documentation](https://libvirt.org/formatdomain.html#channel)
defines active virtio channel target `state` as output-only connected/disconnected
since1.2.11. This predates the pinned libvirt10 profile. No new network lookup or
source-version qualification was performed in the correction wave.

New private stop-only `_live_devices_digest` parses a copy with the existing safe
parser and removes only `state` whose value is connected/disconnected on exact
`channel/target[@type="virtio"][@name="org.qemu.guest_agent.0"]`. The unchanged
full digest then protects every other field. Persistent XML uses the unchanged
full digest directly. The shared `_normalized_device`, `_devices_digest`, topology
snapshot, storage/backend identity and BDM proof were not modified.

The QGA fixture is present before the initial real LUN attach/admission, so its
actual persistent target/source/address are captured in the protected topology.
Actual stop positives cover connected and disconnected live state disappearing
after raw SHUTOFF/inactive. The connected case uses SQL-disabled conductor.
Persistent target-name and explicit unix source-path changes remain UNKNOWN;
existing ordinary-backend-drift and full-topology tests remain passing. Channel
name/type/address, persistent configuration, source path and disk/backend data
are never broadly removed. Unknown state values are not normalized. Automatically
generated unix source path equivalence was NOT added: exact provenance remains
required, as the review brief prescribed. No generic normalization expansion.

### I3 — actual encrypted and NFS ordinary volume siblings

Three actual stop-body positives now supplement the RBD case: native LUKS1,
external LUKS2 and NFS-backed volume. Each starts with the managed LUN and a
current ordinary BDM/attachment/CI, uses actual backend driver's `get_config`
for the backend XML, retains the established frontend, then executes actual
API/RPC/decorated manager/libvirt stop with SQL-disabled conductor and fake native
peers. LUKS1 includes the native `<encryption format="luks"><secret .../>` from
real volume configuration and fake existing libvirt secret. External LUKS2 uses
an already-connected mapped block path and no native encryption element. NFS uses
actual NFS driver path construction/export/name and `type=file` configuration.
No real cryptsetup, key fetch, connector, NFS mount or secret creation occurs.

All three assert exactly one shutdown, terminal succeeded/STOPPED, unchanged
complete ordinary BDM primitive (including CI/attachment), unchanged native
backend/frontend XML, unchanged managed LUN BDM/topology, no secret create/delete,
and zero reconnect/rebuild/disconnect calls. Guards on those forbidden methods
would fail the test if called; the actual stop body itself is never mocked.
This proves these bounded retained-source stop representations. It does not
claim actual NFS/SAN/encryption runtime acceptance or new backend-to-CI proof for
start/rebuild. The earlier NFS ShareMapping umount test remains distinct.

### Exact correction commands and results

All unit commands below use Python3.11.15 cached `.venv/bin/python`, with
`NOVA_UNIT_SYNC_TPOOL=1`; no installation or dependency/profile change.

- Initial five selected regressions: original exact argv/env/log is
  `task-5e1b-fix-red-command.json`; raw `validation/task-5e1b-fix-red.log`:
  **5 run, 2 failures, 2 errors**,2.394s, exit1. Two I1 assertion failures are
  real late completion; I2 positive raises real fingerprint conflict. The second
  error is a negative test fixture expecting DeviceMutationConflict while the
  actual topology guard correctly raised LunHotplugConflict. The persistent
  source-path negative passed. Corrected the assertion to the two exact known
  conflict types; production exception behavior was not weakened.
- Expanded ten focused cases: original exact argv/env/log is
  `task-5e1b-fix-focused-command.json`; raw `validation/task-5e1b-fix-focused.log`:
  **10 run, 9 passed, 1 error**,4.113s, exit1. The error is fixture-only:
  `host.find_secret.return_value` was None before assigning UUIDString in the
  native-LUKS1 setup. Assigned an explicit fake existing secret. NFS volume,
  external LUKS2, deadline negatives, QGA positives/negatives and timely-witness
  late-child positive passed in this run.
- Exact fixture correction rerun:
  `NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_stop.StopTest.test_native_luks1_ordinary_volume_sibling_stops_without_rebuild > validation/task-5e1b-fix-luks-fixture.log 2>&1`
  — **1/1 passed**,0.910s, exit0.
- One affected covering selection, exact argv/env/log in
  `task-5e1b-fix-covering-command.json`: complete test_lun_stop,
  test_lun_local_power, libvirt test_lun_hotplug.NativeAdapterTest and
  test_lun_topology. Raw `validation/task-5e1b-fix-covering.log`:
  **211/211 passed**,26.913s, exit0, including all **65 stop tests**. This covers
  stop/local admission plus shared normalization/topology consumers; no shared
  normalizer production edit. No repetition of the prior264 selection.

A style-only shortening renamed the external-LUKS2 case after the focused run
from `test_external_luks2_ordinary_volume_sibling_stops_without_rebuild` to
`test_external_luks2_ordinary_sibling_stops_without_rebuild`; covering uses the
current name. Original argv in focused JSON is retained, not silently rewritten.
The nativeLUKS1 first error is not classified as a production regression.

Full static command:
`.venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5e1b-checks.py`.
First fix static log reported3 E501 diagnostics; corrected wrapping only. Final
`validation/task-5e1b-fix-static-final.log` passes all15 full-unit changed paths
E/F/W with the same existing profile, in-memory compile, working and full-BASE
diff. Additional exact command
`git diff 70cad6746569474e36eb00e7bc50685004168352 --check` passes. Full argv/output
and fix/full checks are recorded in `task-5e1b-fix-checks.json`; file hashes and
both bases in `task-5e1b-fix-manifest.json`; raw-log SHA256 and exact summaries in
`task-5e1b-fix-evidence.json`. No suppression/noqa/profile expansion.

### Correction manifest, self-review and limits

Only two source/test paths changed in this fix:
- `nova/virt/libvirt/local_power.py`: stop-only live QGA state digest and the
  post-blocking-read clean deadline check.
- `nova/tests/unit/compute/test_lun_stop.py`: ten meaningful regression/positive
  tests and bounded source/backend fixture helpers.

Self-reviewed final fix for accepting late witness, accidentally timing later
children, normalizing persistent/source/backend data, and falsely replacing NFS
volume proof with share cleanup. Fixed behavior follows exact reviewed scope.
No wire/OVO/service/schema contract changed; preceding version validation remains
applicable. Native profile/all-writer/queue drainage/physical I/O qualification
still belongs Task7, with all later lifecycle units mandatory.

M1 remains explicit: warnings are not pristine. Existing macOS/import-only shim,
synchronous TPOOL, Eventlet/pbr/distutils/SQLAlchemy and policy warnings remain;
intentional DeviceBusy behavior remains a typed best-effort result with its
existing warning, not broad suppression or native proof. The prior264 run stays
263pass+1error; the interrupted delete cleanup stays exit130. These unresolved
delete/full-gate failures were neither rerun, bypassed nor declared harmless by
this correction. No native/sysfs/cloud/deploy/activation/push/merge actions.

Evidence-artifact correction during final audit: unittest headings already carry
the method in their qualified parenthesized ID. The original expanded-case argv
extractor had appended it twice; `task-5e1b-test-evidence.json` is corrected from
the unchanged raw logs. This is a reproduction-manifest fix, not a new test run;
original raw results/counts and separately recorded exact argv are unchanged.
