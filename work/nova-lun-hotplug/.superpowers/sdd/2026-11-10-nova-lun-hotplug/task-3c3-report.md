# Task 3c3 — durable detach and coordinator invariant

Status: DONE_WITH_CONCERNS — Task3c3 implemented and locally verified; mandatory production Task3d bridge remains, as separately assigned by controller. Independent review is pending. Base `b5d4473`, branch `feature/lun-hotplug`. This unit adds actual detach to the reviewed attach executor. Task3 as a whole is **not production-complete**: the controller identified a mandatory Task3d conductor/OVO boundary integration (see below). No public API, lifecycle wiring or admin recovery is included.

## Exact request and shared execution contract

The internal canonical detach admission request is exactly:

```json
{"version": 1}
```

The version must be integer1, not boolean/float. No extra keys, device paths, BDM IDs, attachment IDs, proof flags, force parameters or new topology are accepted. The operation already fixes instance/project/host/volume. The executor resolves the allocation by volume UUID, the unique actual instance/volume BDM by allocation BDM UUID, its actual attachment, complete protected connection_info, saved WWID, disk alias and SCSI tuple. It validates lun/scsi volume BDM semantics, single attached reference and reservation, Cinder owning project/in-use/unencrypted/non-multiattach state, real RUNNING persistent KVM x86_64 domain and strict live/config agreement. New-attach flag and volume type allowlist are deliberately not admission gates for existing safe detach.

The same `Executor.execute(context, operation_id, instance)` dispatches kind attach/detach; same external host-shared Nova UUID lock, process-start identity, once-only claim, original ACTIVE/task/host/project owner, sealed hash, explicit versioned flow, DISPATCHED-before-I/O, no transaction across native calls, strict dispatch revision and duplicate observation semantics remain. Normal repository ownership checks were not weakened. Existing attach flow, sealed payload version, owner/revision guards and WWID semantics are unchanged. A final controller-requested shared read-only layout-support gate now rejects new attach before effects when that unchanged layout could not subsequently use supported detach.

## Ordered detach phases and sealed intents

Every phase seal has `{version:1, kind:'detach', phase, flow:[...], arguments:{...}}`. Order is explicit, not canonical JSON key order:

| Phase | Sealed arguments | Mutation and independent proof |
| --- | --- | --- |
| `disk_live` | exact protected live XML, native detach/live intent, immutable detach plan | One `detachDeviceFlags(...LIVE)`; actual `wait_live_absent` bounded read must return ABSENT. MATCH timeout, partial/unknown XML or identity mismatch is uncertainty. |
| `disk_config` | exact protected config XML and native detach/config intent | Recheck live ABSENT and protected connection/binding; one config detach; actual config ABSENT. |
| `disconnect` | original disconnect connection intent with BDM/attachment/volume IDs, full protected-CI SHA256 and original FC/iSCSI target/LUN authorization | Both disk scopes ABSENT, exact validated complete per-scope device/backend snapshots minus only the departing LUN, plus full released-topology readiness first; one driver disconnect with force=False. Complete strict native transport inventory must prove ABSENT with the immutable saved WWID. Missing connector device_path is never evidence. |
| `attachment_delete` | attachment_id | Recheck protected binding/Cinder authorization and both disk+transport absence; one `attachment_delete_once`. Named VolumeAttachmentNotFound from fresh GET plus a complete empty volume reservation list and independent available/empty-attachments owning-volume state must prove absence. |
| `bdm_destroy` | complete original BDM binding including exact serialized CI | Guarded local soft destroy only if actual row matches every sealed binding field. Fresh OVO BDM list must have no original UUID or volume for this instance. |
| `allocation_release` | semantic original topology and exact `release_allocation` result | Guarded DB write removes only this allocation and departing preserved disk descriptor, retains controllers/other topology. Fresh topology read must equal the released plan before phase confirmation. |

The immutable plan sealed with `disk_live` contains device_name; the complete original BDM binding; original and released semantic topology (instance/schema/controllers/allocations/machine/preserved descriptors); both native detach intents; disconnect intent; and full per-scope native device/backend snapshot intent. The saved WWID is mandatory at entry and every subsequent pre-release topology gate. Physical connection/WWID/reference/authorization must equal the captured identity; no initial rediscovery or CI widening is permitted. XML is sent from the sealed snapshot. Changes to required binding, CI, WWID, alias, address or retained topology fail closed.

Adapter `before_send` invokes `detach_send_guard` after adapter physical/driver-lookup reads. It rereads authoritative BDM/attachment/CI authorization and phase-specific disk absence, then uses `check_guard` after the final native RUNNING observation. That guard rereads durable operation/instance/topology and protected BDM binding while it must still exist. It requires the exact committed DISPATCHED phase/revision. Host/domain/revision/binding drift during long pre-send reads cannot issue the target effect. There is no retry or automatic effect replay.

After all six confirmations the executor independently re-observes both disk scopes, full strict transport absence, Cinder GET/list/owning-volume absence, BDM absence and released topology readiness (controllers retained), then persists internal invariant_verified and uses existing guarded finish. A finish failure invalidates that proof when original ownership still allows writing and retains the operation/task guard.

## New local writer for Task3d

`repository.write_detach(context, operation_id, expected_revision, phase, owner) -> None` accepts only `bdm_destroy` and `allocation_release` in an already DISPATCHED, hash-verified version1 detach seal. `owner` remains `{host, executor_id, generation}`. It loads arguments itself from the protected journal; no caller supplies new BDM values/topology authority. Existing `_locked` acquires instance/topology/operation and checks original ACTIVE/task/host/project/revision; `_owner` checks executor generation. No remote/native effect occurs in the writer.

BDM destroy validates exact UUID/instance/volume/attachment/name/type/bus/source/destination/delete-on-termination/boot-index/serialized-CI equality and soft deletes in one transaction. Allocation release checks no remaining matching BDM, confirmed destroy, exact original semantic topology and exact release transformation; topology allocation+descriptor update is atomic. Controller rows/addresses, other allocations/descriptors and operation history stay unchanged. Dispatch, local write, confirmation and terminal finish are separate commits. A lost response or crash between them leaves the same claimed active operation; even an already-removed allocation cannot be reused through admission until terminal finish. Actual rollback tests fail inside each writer after staging its change and prove rollback; interruption tests cover both committed local writes before confirmation and finish conflict.

**Mandatory later bridge:** `nova/cmd/compute.py` disables direct DB access on compute and sets NovaObject indirection to conductor. Current repository calls in preflight/executor (including earlier attach code) therefore need existing/new remotable OVO/conductor wrappers. Task3d must bridge read/claim/update/seal/dispatch/confirm/unknown/finish and both `write_bdm`/`write_detach` without moving native I/O into transactions or authorizing retry on lost mutation responses. This unit does not enable compute DB access or claim that local tests prove production compute dispatch works.

## Pure observation helpers for Task6

- `observe_detach_devices(adapter, intents) -> {'live': state, 'config': state}` uses actual NativeAdapter `observe_device`; states are ABSENT/MATCH/MISMATCH/UNKNOWN. Caller supplies verified original per-scope sealed intents.
- `observe_attachment_absent(context, volume_api, attachment_id, volume_id) -> bool` requires named attachment404 plus complete empty volume attachment/reservation list. Existing/present refs return False; all other read errors propagate, never become absence.
- `observe_bdm_absent(context, instance_uuid, volume_id, bdm_uuid) -> bool` reads actual instance BDM objects; no matching original UUID or volume must remain. DB errors propagate.
- `_Execution.verify_detach_invariant()` composes disk/transport/attachment/independent-volume/BDM/released-topology observations without effects. `allocation_released` independently compares actual persistent topology with the exact sealed released plan. These are observations, not permission to finish a different owner or settle an old effect.
- `NativeAdapter.detach_topology_intent(topology, volume_id)` validates full entry readiness and the complete known frontend set: every addressed frontend must belong to preserved_devices or a managed controller/allocation. It refuses unexplained addressed frontends and real disk/interface/controller/hardware nodes without provable addresses. Known non-addressed service/backend XML is explicitly classified rather than blanket rejected; the accepted classes and limitations are listed below. It returns internal `{version:1, instance_uuid, scopes:{live:{present:sha256,absent:sha256},config:{present:sha256,absent:sha256}}}`. Each absent hash removes exactly the departing managed disk; all other complete device XML, including disk type/source/driver/backend children, stays covered. All disk fingerprints must agree between live/config after narrow normalization; a different unrelated-disk backend is rejected. Non-storage service fields may be scope-specific (for example live allocated VNC port versus inactive autoport), and remain protected by their own per-scope complete hash.
- `NativeAdapter.observe_detach_topology(intent, detached)` is a pure observation; `detached` is exactly `{'live': bool, 'config': bool}`. It reads actual UUID/RUNNING persistent domain and each scope's complete devices/machine fingerprint, returning only MATCH/MISMATCH/UNKNOWN. No source/XML is emitted. The coordinator compares present/present before live send, absent/present before config send, and absent/absent before disconnect and every cleanup/final proof. Post-device confirmation checks intermediate fingerprints too. Mutation-boundary callbacks repeat the phase observation after adapter pre-send reads.
- Fingerprint normalization ignores generated non-ua aliases, interface runtime tap target names, libvirt-allocated pty source/tty fields, and XML whitespace/order; numeric addresses/controller fields normalize semantically. It retains disk source/backend/options and managed aliases. Unrecognized differences refuse cleanup. Runtime alias/tap/address normalization, live pty source/tty versus inactive XML, and intentional intermediate per-scope states are tested. This does not establish arbitrary out-of-band host/other-domain use or atomic native state across the final read-to-effect gap. Disk XML differences outside the narrow normalization (including live-only backend metadata) conservatively refuse admission/cleanup until qualified; no general libvirt runtime normalization or host inspection is claimed.
- Existing NativeAdapter `observe_connection` provides strict host-wide FC/iSCSI path/map inventory. ABSENT requires the Task3c1 two complete equal native snapshots, original normalized authorization and required WWID; alternate paths/orphan multipath maps count as present. Current ABSENT does not settle a delayed disconnect/delete or any previously UNKNOWN effect.

### Precise unaddressed service support

The detach-only snapshot accepts emulator; PCI/USB controller nodes already covered by saved machine descriptors (including normal root/disabled forms); graphics types vnc/spice/egl-headless/sdl/dbus; serial/console/channel types pty/unix/tcp/spicevmc/spiceport; PS/2 mouse/keyboard input; disabled video with model type none; disabled memballoon model none; and audio backends none/spice. These retain complete per-scope non-runtime XML fingerprints. Pty runtime source/tty is generated, so it is excluded; TCP/UNIX source/protocol/log options remain included. No socket is opened or console/log file inspected.

A realistic actual-adapter/stateful-domain attach-then-detach success fixture contains normal VNC live/inactive autoport forms, pty serial and console with live source/tty/generated aliases, log files, TCP serial with source host/service/mode and logd-shaped log element, UNIX guest-agent channel, PS/2 input, disabled video/memballoon and audio backend. The TCP/pty forms were checked against `LibvirtDriver._create_consoles_qemu_kvm`, `_create_pty_device`, `_create_serial_consoles` and existing serial config tests; no runtime port allocation/bind was invoked.

Actual disks/interfaces/SCSI controllers without addresses already fail native snapshot parsing. Unknown unaddressed hardware such as hostdev (explicit regression), unexplained addressed frontends, active hardware whose durable descriptor cannot be established, unlisted service types, and file/dev character backends conservatively refuse this detach path. This is a specific qualification limit, not a blanket refusal of ordinary consoles/graphics/services. No generic host file/network/backend inspection was added.

The pure `_validate_detach_layout(xmls)` helper is shared by new attach preflight (after pure planning, before reservation and BDM/Cinder/native effects) and detach snapshot capture. It checks the service/hardware support set and cross-scope disk fingerprint agreement. Two RED regressions demonstrated that attach previously admitted unsupported unaddressed hostdev and other-disk backend disagreement; the shared gate now rejects both without BDM/Cinder/transport/controller changes. The accepted service fixture installs its layout **before actual attach**, then performs actual detach, proving support-set consistency for that representative layout. Ordinary disk/cdrom APIs are untouched.

## Failure behavior and recovery boundary

Ordinary rejection before any dispatched effect may finish failed with unchanged existing topology/resources. After any dispatch/confirmation, failure leaves all still-needed resources and ownership guarded. DISPATCHED becomes UNKNOWN and status needs_reconciliation with safe `detach_uncertain`; no exception body, source XML, secret or native request is placed in reason/status. If original host/owner/state no longer matches, normal writers cannot advance and original durable DISPATCHED evidence remains for explicit recovery. Restart/duplicate delivery only projects durable status and never invokes a native effect again.

No disk timeout, heartbeat expiry, lock release, connector path disappearance, native method return, missing response or single component absence proves settlement. While either QEMU scope might still reference the disk, disconnect/attachment-delete/BDM-delete cannot proceed. Once disk/transport absence is proved, ambiguous later cleanup can leave fewer resources (for example attachment deleted but BDM retained); it still retains allocation/history/operation guard. No VM power action, controller unplug, legacy retry/force path or blanket rollback was introduced.

## TDD and validation

Working directory: `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`. Existing `.venv` and `validation/run-unit.py`; no dependency/harness or neighboring checkout edits. Logs are retained under `task-3c3-validation/` next to this report.

Common test command prefix:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py
```

| Log | Selection / result |
| --- | --- |
| `detach-red.log` | Exact `nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_detach_success_with_feature_disabled_retains_controller`: exit1, 1 expected failure (`succeeded != failed`) before detach implementation. |
| `detach-green.log` | Same exact test: exit0,1/1. Real SQLite BDMs/journal, real NativeAdapter, translated stateful Cinder records/domain XML/transport. |
| `matrix-red.log` | Entire compute executor module: exit1,156 tests,4 failures proving BDM substitution after adapter reads and disk reappearance during driver lookup still reached mutation. All24 detach interruption cases already passed. |
| `matrix-green.log` | Same module after mutation-boundary fix: exit0,156/156. |
| `absence-green.log` | Same module plus absence/rollback/finish/preflight supplementary regressions: exit0,178/178. These strengthen coverage; they were not initial feature RED proofs. |
| `final-read-red.log` | Exact release-no-op test plus four final-RUNNING-read binding tests: exit1,5 tests,4 failures. No-op allocation write was incorrectly confirmed; disk-live/config/disconnect still sent after binding drift during the guard's own native read. Cinder-delete case already rejected. |
| `final-read-green.log` | Entire module after exact release observation and post-native binding check: exit0,183/183. |
| `style-diagnostic.log` | Formatting-only findings; not product RED evidence. |
| `style-green.log` | E/F/W style over all3 changed files, existing ignore list unchanged: empty,exit0. |
| `regression-green.log`, `.exit` | Earlier directly affected combined regression below, before the final topology hardening: **713 tests in49.088s,OK,exit0**. |
| `topology-red.log` | Three exact executor cases for extra device at entry, extra device during disconnect lookup and other-disk source change during lookup: exit1,3 expected failures, cleanup incorrectly proceeded. |
| `topology-green.log` | Those three cases plus successful disabled-feature detach: exit0,4/4. |
| `topology-native-red.log` | Four exact native snapshot tests: exit1,4 tests,1 meaningful failure (different other-disk backends between live/config were accepted). Intermediate scopes, read error, normalization and untracked-unaddressed frontend tests passed. |
| `topology-final-green.log`, `.exit` | Focused impacted selection after initial topology hardening: **353 tests in42.820s,OK,exit0**. Includes186 executor tests and43 native adapter tests. |
| `service-devices-red.log` | Exact `LunExecutorTest.test_detach_accepts_normal_unaddressed_guest_services`: exit1,1 expected failure; blanket unaddressed refusal rejected normal guest services. |
| `service-devices-final-green.log`, `.exit` | Same focused impacted selection with classified service support: **354 tests in43.212s,OK,exit0**. |
| `tcp-console-red.log` | Same exact success fixture extended with Nova TCP serial/log shape: exit1,1 expected failure before tcp service classification. |
| `final-green.log`, `.exit` | After TCP compatibility, entire executor/native-adapter plus existing serial-config class: **233 tests in41.159s,OK,exit0**. |
| `layout-parity-red.log` | Exact executor unsupported-layout pair plus accepted realistic layout moved before actual attach: exit1,3 tests,2 meaningful failures; attach admitted layouts supported detach would reject. |
| `layout-parity-regression-red.log`, `.exit` | Focused359-test regression: exit1,1 existing malformed-XML test error. New helper parsed malformed XML before the original planner and exposed XMLSyntaxError instead of LunHotplugUnsupported. Moving the shared support check after the existing pure planner preserves the previous exception contract while still preceding all reservation/effects. |
| `layout-parity-final-green.log`, `.exit` | Final focused regression after all code changes: **359 tests in44.154s,OK,exit0** (includes189 executor and43 native-adapter tests; complete selections shown below). |
| `final-style.log`, `.exit` | All5 changed files, existing style ignores unchanged: empty,exit0. |

The detach matrix injects failure before dispatch, after committed dispatch before send, after native/local mutation before response, and after response before durable confirmation for all6 phases. Every send reads its committed DISPATCHED from an independent context and has no enginefacade writer context spanning the native callback. It checks actual BDM/Cinder/domain/transport/topology resource state after each interruption, restart no-replay, active guard, different-operation conflict even after allocation release, controller retention and safe error text. The original attach matrix and reviewed I1/I2 cases remain passing.

Additional tests include feature disabled/type allowlist empty, preserved departing descriptor removal, required saved-WWID loss and BDM binding mismatch before QEMU/transport, stopped domain/host/revision changes, live timeout using real bounded observer, partial live/config XML, removed retained controller, remaining alternate path/orphan-map states, UNKNOWN/MISMATCH inventory, delete no-effect/lost response/missing follow-up read/remaining reservation/stale independent volume, protected CI/binding mismatch before BDM destroy, atomic BDM/topology rollback and finish conflict. The stateful integration uses FC; underlying adapter/privsep selections also cover FC/iSCSI protocol/identity validation. Tests do not substitute missing device_path for native absence.

Earlier full directly affected command (713 tests, before final topology hardening):

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_contract nova.tests.unit.compute.test_rpcapi nova.tests.unit.volume.test_cinder nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.objects.test_lun_hotplug nova.tests.unit.objects.test_service nova.tests.unit.objects.test_objects nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.privsep.test_lun_hotplug nova.tests.unit.virt.libvirt.test_lun_topology nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_lun_hotplug_capability_and_adapter_factory
```

Focused impacted command after topology/service changes (353 then354 tests):

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_hotplug nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.virt.libvirt.test_lun_topology nova.tests.unit.privsep.test_lun_hotplug nova.tests.unit.objects.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_contract nova.tests.unit.compute.test_rpcapi.ComputeRpcAPITestCase.test_lun_execute_requires_66_without_fallback
```

Verification command after TCP console compatibility adjustment (233 tests):

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_hotplug nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.virt.libvirt.test_config.LibvirtConfigGuestSerialTest
```

Final command after shared attach/detach layout admission:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_hotplug nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.virt.libvirt.test_lun_topology nova.tests.unit.privsep.test_lun_hotplug nova.tests.unit.objects.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_contract nova.tests.unit.compute.test_rpcapi.ComputeRpcAPITestCase.test_lun_execute_requires_66_without_fallback nova.tests.unit.virt.libvirt.test_config.LibvirtConfigGuestSerialTest
```

Exact extra RED selections (append to the common test prefix):

```text
# layout-parity-red.log
nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_attach_rejects_undetachable_unaddressed_hardware
nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_attach_rejects_undetachable_backend_disagreement
nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_detach_accepts_normal_unaddressed_guest_services
# service-devices-red.log and tcp-console-red.log each use the last exact test above
# final-read-red.log
nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_detach_release_requires_actual_persisted_absence
nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_detach_final_read_binding_disk_live
nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_detach_final_read_binding_disk_config
nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_detach_final_read_binding_disconnect
nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_detach_final_read_binding_attachment_delete
# topology-red.log
nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_detach_extra_device_at_entry
nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_detach_extra_device_during_disconnect_read
nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_detach_other_source_changed_during_disconnect_read
# topology-native-red.log
nova.tests.unit.virt.libvirt.test_lun_hotplug.NativeAdapterTest.test_detach_topology_rejects_other_disk_backend_disagreement
nova.tests.unit.virt.libvirt.test_lun_hotplug.NativeAdapterTest.test_detach_topology_observes_intentional_intermediate_scopes
nova.tests.unit.virt.libvirt.test_lun_hotplug.NativeAdapterTest.test_detach_topology_normalizes_runtime_alias_tap_and_address
nova.tests.unit.virt.libvirt.test_lun_hotplug.NativeAdapterTest.test_detach_topology_rejects_untracked_unaddressed_frontend
```

Style command:

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/compute/lun_hotplug.py nova/db/main/lun_hotplug.py nova/virt/libvirt/lun_hotplug.py nova/tests/unit/compute/test_lun_hotplug.py nova/tests/unit/virt/libvirt/test_lun_hotplug.py
```

Existing macOS native-capability shim/storage-client/synchronous-tpool notices and pbr/distutils, SQLAlchemy, policy, oslo_concurrency/eventlet deprecations remain; output is not warning-free. No full Nova/tox suite, real Linux sysfs/DM/privsep, SAN, QEMU/libvirt/os-brick/Cinder, guest acceptance, MariaDB/Galera/HA/fencing, lock-mount deployment, cloud effects or host operations were performed.

## Self-review / remaining units

Audited once-only dispatch/owner binding, exact sealed native and BDM identities, mandatory WWID, intentional intermediate live/config differences, full absence prerequisites, local transactional release and terminal guard. The new tests drove the concrete fixes above. Shared executor file now exceeds950 lines and integrated test module exceeds1500 lines; no unplanned split/refactor was made. Reviewable scope is five files: `nova/compute/lun_hotplug.py`, `nova/db/main/lun_hotplug.py`, `nova/virt/libvirt/lun_hotplug.py`, `nova/tests/unit/compute/test_lun_hotplug.py`, `nova/tests/unit/virt/libvirt/test_lun_hotplug.py`.

Self-review found that prior native readiness was a subset check and device absence used alias/address/target. With controller approval, the final detach-specific known-device-set and protected whole-device/backend snapshots close extra-device and changed-backend cases while preserving attach phase/identity safety; the explicitly approved final common layout gate aligns new attach admission with supported detach. Entry rejection has no effects and may release its own guard; post-dispatch ambiguity remains guarded. No open question from this self-review remains. Conservative refusal of unknown actual hardware lacking a durable frontend descriptor is intentional; normal explicitly classified non-addressed services are covered by a realistic accepted fixture. These boundaries must be considered during native qualification. No arbitrary host/other-domain inventory was added.

Historical RED/GREEN command exits are preserved in their log summaries and the execution transcript; final regression/style also have separate .exit files. All logs and this report remain in the existing ignored SDD area, not the source commit. `git diff --check` was empty/exit0 after the final code changes; staged check and commit identity are recorded below.

Task3d must make the DB/OVO/conductor boundary production-valid. Task4 must normalize the request and add policy/API/status exposure; Task5 must make lifecycle/ordinary topology mutation honor the operation guard and retain intentional native power semantics for explicitly requested lifecycle work; Task6 must implement explicit settlement, positive exclusion/ownership transfer and recovery using pure observations without replay. The feature remains disabled by default. Local results do not establish production HA or hardware readiness.

## Final commit and handoff

Commit: **`7bee4da` — Execute durable LUN detach with complete topology proofs**. Five scoped source/test files, 1207 insertions/6 deletions. Final full focused result is359/359 after all code changes; earlier713/713 broad regression remains evidence for unchanged RPC/Cinder/object/service portions, not a claim those713 were rerun after final hardening. Final style and staged diff check have empty logs and exit0. `git status --short` after commit is empty. Report/logs remain in the ignored SDD work area as in preceding tasks.

Task3c3 source work is complete and ready for independent review. Status DONE_WITH_CONCERNS reflects the mandatory Task3d production conductor/OVO bridge and explicit native qualification/support-set limits, not an intentionally unfinished detach/recovery placeholder. Recovery itself remains a separately authorized later task; no automatic recovery was introduced.

## Task3c3 fix round1 — same-domain explicit backing overlap (2026-11-12)

Resolves review I1 from `task-3c3-review.md`, starting at `7bee4da` on
`feature/lun-hotplug`. Review M1 remains disclosed: the local dependency/harness
warning baseline is not clean. No Task3d conductor bridge, new recovery, host
inventory, mount discovery, SAN mutation, dependency installation or remote work
was introduced. One source implementer, no child agents.

### Design and contracts

- New privileged read-only `inspect_backing(device_path, kind)` accepts a
  protected XML `file` or `block` source and returns only
  `{'wwids': [normalized NAA/EUI identities]}`. `_inspect_backing(..., root)` is
  its synthetic-sysfs test seam. `_backing_snapshot` compares two complete
  observations: a block source starts from stat.st_rdev; a regular file starts
  from stat.st_dev and inode. Resolved `/sys/dev/block` identity is checked
  against its dev number. Partitions follow their whole device; DM/MD follow
  every slave. Multipath additionally requires the existing read-only active
  target validation and agreement between map and slave WWIDs. Every leaf must
  be an identifiable type-0 SCSI device. Missing/unsupported metadata, orphan
  maps, non-SCSI leaves, dependency cycles, bounded-work exhaustion or drift
  raise path-free Unsupported; an inspect_device failure is never treated as
  evidence that another disk differs. No block contents are read.
- The dependency observer bounds evidence to 64 entries and reuses bounded
  per-directory iteration. It reads only dependencies reached from one XML
  source. It does not inventory the host or other domains. Aliases, multipath
  slaves, partitions and regular files on the same primary block device return
  the same physical WWID even when their path strings differ.
- `_backing_sources(disk)` reads raw and explicitly complete qcow2 XML chains,
  with a maximum of 32 source nodes and repeated-source rejection. Each qcow2
  node needs a backingStore, including a terminal empty backingStore when it
  has no backing. Every explicit file/block leaf is observed. Raw has no hidden
  image-format backing chain. RBD objects belong to an independent protocol
  namespace from the local FC/iSCSI block source. An empty CDROM tray has no
  source. These support ordinary independently identified raw/qcow2 local
  images, block disks, RBD and empty removable media.
- `_independent_backing(xml, wwid=None, departing_alias=None)` is the common
  gate. Without a candidate WWID it verifies the support set before attach's
  first external effect. Once the candidate whole-device identity exists,
  execute_device compares every surviving disk/backing source in both scopes
  with the immutable candidate WWID before QEMU attach; the current managed
  disk alias is excluded when it is already present in the other scope.
- Detach topology-intent construction proves independent surviving sources
  before accepting the entry baseline. The protected topology intent now also
  contains normalized `wwid` and `departing_alias`. Every subsequent
  observe_detach_topology re-resolves backing identities, in addition to the
  existing exact per-scope device/backend hashes. Thus unchanged XML pointing
  through a rebound alias cannot authorize cleanup. The existing coordinator
  invokes this observer before transport/resource cleanup and at its final
  native mutation boundary. Unknown/overlap after dispatch retains resources
  and the operation guard; entry rejection has no effects and can finish its
  own guard normally.
- A new focused boundary test exposed an attach BDM attachment-id drift during
  the additional observer: the old check_guard checked phase/host/revision but
  not this final BDM binding. The narrow fix refreshes Cinder authorization and
  protected CI in the disk before_send callback, then executes the existing
  dispatch guard. During disk_live/disk_config dispatch, check_guard now also
  compares the freshly loaded BDM UUID, volume UUID, attachment UUID and CI
  hash against the sealed identity after the native RUNNING read; the existing
  check_plan still requires the immutable saved WWID. No phase sequence,
  dispatch/replay behavior, owner binding or identity acceptance was relaxed.

### Supported-proof boundary and qualification limits

This is **same-domain explicit QEMU source independence**, plus the primary
block dependency closure of a file's filesystem device. It is not complete
host-storage-use exclusion. The existing deployment prerequisite remains that
a dedicated whole Cinder LUN is not mounted or otherwise used by the host.
stat.st_dev cannot prove absence of hidden multi-device filesystem members,
external filesystem journal/log/realtime devices or unrelated host mounts.
Those dependencies are not discovered or qualified here. No filesystem-
specific ioctl/mount inventory was added. The controller explicitly confirmed
this bounded scope after the implementer raised the distinction.

Opaque or omitted qcow2 chains (including inactive XML omitting necessary
proof), nonempty dataStore, mirrors, unrecognized image formats, direct network
iSCSI/other unknown network sources, unsupported block leaves, and unresolved
file filesystem devices fail closed in shared admission. The gate does not
blanket-reject qcow2: tests exercise a complete qcow2 -> qcow2 -> raw block
chain and a qcow2 image with explicit empty terminal backingStore. Both live
and persistent scopes must carry sufficient matching backend proof. Libvirt
semantics were supplied/verified by the controller against
https://libvirt.org/kbase/backing_chains.html and
https://libvirt.org/formatdomain.html. Neither those documents nor these unit
tests establish deployed XML, Linux/QEMU/SAN or guest acceptance.

### TDD, commands and observed evidence

All commands ran in `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`.
Test command prefix below is exactly:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py
```

Append the listed selectors to that prefix. Logs live in the ignored
`task-3c3-validation/` sibling directory. Initial runs did not create separate
exit files; their actual unittest result is recorded below. Final commands
preserve exit files. No failed run is omitted.

1. `fix-overlap-red.log`: selector
   `nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_detach_known_source_overlap_at_entry`.
   **1 test, 1 failure**: disconnect and attachment_delete occurred while the
   known surviving disk still used the departing source (the review case).
2. `fix-backing-red.log`: **16 tests, 10 failures, 6 errors** before production
   edits. The compute/native cases failed because overlap/unknown/support
   checks were absent; six new privsep cases raised missing-API AttributeError
   because the observer had not been implemented. Exact selector suffixes:
   - under `nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.`:
     `test_detach_known_source_overlap_at_entry`,
     `test_detach_backing_overlap`, `test_detach_backing_unknown`,
     `test_detach_backing_late_unknown`,
     `test_attach_candidate_backing_overlap`,
     `test_attach_candidate_backing_unknown`;
   - under `nova.tests.unit.virt.libvirt.test_lun_hotplug.NativeAdapterTest.`:
     `test_backing_overlap_in_either_scope_rejects_detach_entry`,
     `test_backing_unknown_is_not_disjoint_at_detach_entry`,
     `test_backing_alias_rebound_after_snapshot_preserves_unknown`,
     `test_backing_opaque_layout_rejected_before_attach_effects`;
   - under `nova.tests.unit.privsep.test_lun_hotplug.IdentityTest.`:
     `test_backing_alias_and_multipath_slave_have_same_identity`,
     `test_backing_partition_and_filesystem_are_not_independent`,
     `test_backing_unrelated_scsi_and_raw_file_are_identified`,
     `test_backing_unknown_or_unreadable_is_not_disjoint`,
     `test_backing_dependency_cycle_and_orphan_map_rejected`,
     `test_backing_changed_between_snapshots_is_unknown`.
3. `fix-backing-green1.log`: selectors are the full compute, native libvirt and
   privsep test_lun_hotplug modules. **281 tests, 3 errors**: synthetic sysfs
   had a dangling bus/scsi subsystem target in three positive new tests.
   Corrected that fixture by creating bus/scsi; production strictness was not
   weakened. `fix-privsep-green.log`, full privsep module: **38 tests, OK**.
4. `fix-chain-red.log`: selectors under NativeAdapterTest are
   `test_backing_complete_qcow2_chain_identifies_every_source` and
   `test_backing_qcow2_explicit_empty_chain_is_supported`.
   **2 tests, 2 Unsupported errors** demonstrated the initial raw-only gate
   rejected provable chains. Implemented bounded explicit chain support.
   `fix-chain-green.log`, full native module: **51 tests, OK**.
5. `fix-guard-green.log`: selectors are compute
   `test_attach_guard_after_backing_read`,
   `test_detach_guard_after_backing_read`, plus the full privsep module.
   **42 tests, 1 failure, 1 error**. Attach emitted disk_live after injected
   BDM attachment-id drift; this was the meaningful RED for the additional
   narrow binding fix. The separate error was Darwin's signed makedev result
   in the new DM fixture; used the established fixture's unsigned mask.
   `fix-guard-final-green.log`, same command: **42 tests, OK** after the fix.
6. `fix-final-green.log` / `.exit`: command below, **383 tests, OK, exit 0**, in
   47.345 seconds. This is the final combined directly affected selection.
7. Strengthened the native overlap test to exercise overlap separately in
   either scope, then `fix-native-final.log` / `.exit`, full native module:
   **51 tests, OK, exit 0** (0.983 seconds). Production after the combined run
   changed only a wrapped comment; this final native run covers the strengthened
   test. No unrelated 713-suite repetition.
8. Original reviewer script rerun with
   `NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python /tmp/review_lun_detach_source_overlap.py`:
   `fix-reviewer-repro.log` / `.exit`, **1 test, OK, exit 0**. Output:
   `REVIEW_RESULT failed events [] remaining_live_config_source [True, True] connected True attachments 1 bdms 1 guard None`.
   Entry rejection retains resources. The fixture now has a real raw file
   source, so the unchanged external reproduction adds a second source and is
   rejected conservatively; the committed regression replaces the known
   source in place and separately proves the actual physical-overlap branch.

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_hotplug nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.privsep.test_lun_hotplug nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.virt.libvirt.test_lun_topology nova.tests.unit.objects.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_contract nova.tests.unit.compute.test_rpcapi.ComputeRpcAPITestCase.test_lun_execute_requires_66_without_fallback nova.tests.unit.virt.libvirt.test_config.LibvirtConfigGuestSerialTest
```

Style command:

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/compute/lun_hotplug.py nova/privsep/lun_hotplug.py nova/virt/libvirt/lun_hotplug.py nova/tests/unit/compute/test_lun_hotplug.py nova/tests/unit/privsep/test_lun_hotplug.py nova/tests/unit/virt/libvirt/test_lun_hotplug.py
```

`fix-style.log` / `.exit`: two E501 overlength lines, exit 1. Wrapped comment
and test constructor; `fix-style-final.log` / `.exit`: empty output, exit 0.
Final staged diff verification and commit identity are recorded below.

### Self-review

Reviewed every production addition and its directly affected callers: source
parser/observer fail closed; map/slave/partition alias paths cannot bypass WWID
comparison; unrelated recognized storage remains supported; both XML scopes
are checked; unchanged XML with new backing uncertainty is re-observed before
cleanup; the candidate is checked before QEMU send; late BDM drift is checked
after the observer; native guard, immutable identity and phase seals remain
in force. Existing detach interruption and attach identity/dispatch matrices
pass in the 383 selection. New post-dispatch uncertainty retains transport,
Cinder, BDM and active guard; entry refusal performs no effects. Synthetic
sysfs uses real temporary dependency directories and mocked stat/DM ioctl;
coordinator tests use the existing real SQLite repository/stateful domain
fixture with privileged calls replaced at their external boundary.

Limits remain explicit: macOS runner native shims and optional synchronous
tpool mode; existing pbr/distutils, SQLAlchemy, Eventlet/lockutils and policy
warnings; no native Linux privsep/sysfs hardware qualification, real SAN,
QEMU/libvirt/Cinder/guest/cloud acceptance, MariaDB/Galera/HA tests, or full Nova
tox suite. Mandatory Task3d production conductor/OVO bridge and later API,
lifecycle and recovery tasks remain. The feature stays disabled by default.

### Fix commit and handoff

Commit **`f40aa498a9a772801fd76b8524e7c3ab67a8c9a4`** (`f40aa49`),
`Reject same-domain LUN backing overlap before hotplug cleanup`.
Six scoped source/test files, 516 insertions/3 deletions. `git diff --check`,
`git diff --cached --check` and final style recheck were empty/exit 0;
`git status --short` after commit is empty. Report and evidence remain in the
existing ignored SDD area. A preliminary shell-only AGENTS-path check used
zsh's special `path` variable and caused subsequent git lookups in that one
shell to fail with command-not-found; reran the read/check commands in a fresh
shell with a task-specific variable. No repository mutation occurred in that
failed command and no applicable AGENTS file was found.

The topology-intent shape retains internal version 1 with additional required
proof fields; an older persisted plan lacking them observes UNKNOWN rather
than absence and is never replayed by the normal executor. This is conservative
across upgrade; explicit reconciliation remains Task6.

Status **DONE_WITH_CONCERNS**, ready for independent re-review. I1 is addressed
within the approved same-domain explicit-source boundary; M1 existing warning
baseline remains disclosed. Task3d and native/cloud/HA qualification remain
mandatory later gates, not completed by this source commit.
