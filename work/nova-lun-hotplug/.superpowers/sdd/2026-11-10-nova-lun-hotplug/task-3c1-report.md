# Task 3c1 report — native observations and read-only compute contract

Status: DONE, ready for parent review. This is the narrowed Task3c1 scope authorized by the controller; Task3c2 and Task3c3 still implement the real durable attach/detach executors and their failure matrix. No execute RPC, placeholder successful workflow or tenant endpoint was exposed.

Commits: `49312ea` (HTTP401 regression) `fd78ed1` (strict observations and compute preflight contract). Review base: `d983931`.

## Exact consumer interfaces

### Read-only privileged transport inventory

`nova.privsep.lun_hotplug.observe_connection(expected, saved_wwid) -> {'state': state}` is a sys_admin privsep entrypoint with no mutating calls. `expected` is the original normalized sealed authorization `{'protocol': 'fibre_channel' | 'iscsi', 'paths': [{'target': normalized_target, 'lun': numeric_lun}, ...]}`; `saved_wwid` is required. It uses the same target/WWID normalization as the existing whole-device inspector.

- CONNECTED: matching whole SCSI paths or a matching multipath map remain. An orphan map with no slaves still counts as present. This state alone does **not** prove that a particular block source is safe for attach.
- ABSENT: two complete equal inventories show no relevant FC/iSCSI SCSI device or matching multipath map. It is strictly a current observation, not proof that a timed-out native/remote mutation settled or cannot arrive later.
- MISMATCH: wrong WWID on an authorized target/LUN, the same saved WWID on an unauthorized supported-transport path, wrong type at an authorized tuple, or conflicting whole-device identity.
- UNKNOWN: unreadable/missing/inconsistent required metadata, unsupported identity or transport classification, incomplete inventories, changed snapshots, or exceeded bounds. Exceptions/native bodies/paths are not returned.

Implementation `_connection_snapshot` enumerates `/sys/class/scsi_device`, `/sys/class/block`, FC transport targets and iSCSI sessions. The expected protocol's class plus the SCSI/block interfaces must exist. FC port_name and iSCSI targetname determine protocol identity. Remaining SCSI devices without a valid block child are not silently absent. Block SCSI devices are cross-checked back to the SCSI inventory; `dm-*` without DM metadata is UNKNOWN. Matching multipath UUIDs require the existing read-only active multipath-target check, including empty maps. Actual FC/iSCSI whole paths use the existing SCSI inspector. Device paths supplied by the connector are not used to infer host-wide absence.

Every enumerated directory is limited to 4096 entries and consumes at most 4097 names before rejecting. Two full snapshots compare names, identities, referenced metadata, device numbers and map slave lists. Metadata evidence stays internal; the output is a single fixed state, with no device paths or unrelated identities. This is a conservative userspace double-read, not an atomic kernel snapshot, fence or transport-settlement primitive. Changes which happen and revert between observations cannot be excluded.

Recognized local SCSI ancestry is ATA or virtio. Recognized non-SCSI block buses are nvme/virtio/xen/nd/mmc/ccw; partitions and loop/zram/ram virtual devices are unrelated. Other SCSI ancestry (including unclassified SAS/RAID/USB layouts), missing protocol classes, unsupported WWID formats and ambiguous layouts conservatively yield UNKNOWN. This is a native support/qualification limit, not claimed universal hardware support. No block data is opened/read/written, no os-brick discovery helper is invoked, and there is no login/logout, rescan, sysfs write, cleanup or new mutating ioctl. The pre-existing DM_TABLE_STATUS ioctl remains read-only.

### NativeAdapter additions

Construct with existing `driver.get_lun_hotplug_adapter(instance)` after independently checking actual durable instance/operation ownership.

- `readiness(topology) -> {'version': 1, 'machine': machine_dict}`. Strict actual Guest UUID, RUNNING/persistent domain, KVM x86_64 canonical machine, live/inactive frontend consistency, preserved-device descriptors, retained managed controllers and allocation tuples, and host machine-capability validation. Reads only; it neither plans allocations nor effects. `machine_dict` has uuid/domain_type/arch/type plus safe PCI/USB frontend descriptors. Native reads fail rather than becoming absence.
- `detach_preflight(topology, connection_info, *, bdm_uuid, attachment_id, volume_id, target_dev) -> (configs, intents)`. Both dictionaries are keyed by `live` and `config`. The saved allocation must identify the supplied BDM and have a saved WWID; attachment reference must be present. Readiness must pass. It verifies the protected connection's volume identity, whole source with saved WWID, exact alias/SCSI tuple/target and each live/config source against the complete authorization. `configs[scope]` is an internal object whose `to_xml()` returns the captured protected native XML string. `intents[scope]` is the existing version1 safe `device_intent('detach', scope, snapshot, identity)` shape including its exact XML hash. No detach is issued. These snapshots must subsequently be sealed and dispatched by the coordinator before `execute_device`.
- `observe_connection(intent, saved_wwid) -> {'state': CONNECTED|ABSENT|MISMATCH|UNKNOWN}`. The version1 connection intent must belong to the same instance and have connect/disconnect action. Uses its original `connection_identity` allowlist in the privileged inventory. Privsep communication errors become UNKNOWN without exception text. No connection mutation or domain/power action occurs.
- `observe_connected(connection_info, allocation, authorized_identity, saved_wwid=None) -> {'state': ...[, 'identity': safe_identity]}`. `authorized_identity` is the complete original `connection_identity` from the sealed connect intent. It must exactly equal the authorization encoded in the freshly loaded protected BDM CI; widening is MISMATCH. The existing whole-device inspector must validate the actual saved source against the allowed protocol/target/LUN and saved/declarative WWID, then inventory must be CONNECTED. Initial attach can derive the first WWID; conflicting saved/allocation/connector IDs fail. Only then does CONNECTED carry the Task3b safe identity, including observed paths separate from `authorized_paths`, and `connection_ref` with BDM UUID, volume UUID and canonical hash of the entire current protected connection_info. A contradictory ABSENT inventory after successful source inspection becomes UNKNOWN. This method does not persist CI/WWID; the executor must do so before QEMU.

Native effect method signatures and once-only semantics from Task3b are unchanged. Adapter arguments are trusted internal data, **not dispatch authority**. In particular, the adapter does not independently query BDM/Cinder ownership. Task3c2/3c3 must load actual protected BDM/attachment references, verify original sealed hashes and immutable authorization, persist derived connection_info and allocation WWID, and use the exact sealed payload/snapshot. A fresh mutable CI must never broaden old authorization. Saved snapshot return does not establish later presence/absence; recheck real state before effects and observe after them. No observed ABSENT can retire an unresolved earlier effect without the later explicit settlement/recovery rules.

### Driver, configuration and read-only RPC

- Base `ComputeDriver.capabilities['supports_lun_hotplug'] = False`; base `get_lun_hotplug_adapter(instance)` raises LunHotplugUnsupported.
- Libvirt advertises capability when configured virt_type is kvm and returns NativeAdapter. Actual x86_64, machine, UUID, persistence and RUNNING support is checked by readiness. Capability is independent of the new-attach flag, so future detach/restoration/recovery remains usable when new admission is disabled.
- `[compute] enable_lun_hotplug = False` by default. `[compute] lun_hotplug_allowed_volume_type_ids = []` by default; config validates UUID-shaped IDs and rejects names. These are admission inputs, not sufficient volume/device authorization.
- `task_states.VOLUME_HOTPLUG = 'volume_hotplug'`.
- Compute manager target 6.6, service version70 with history mapping to compute RPC6.6. Existing object field fingerprints are unchanged and tested.
- `ComputeAPI.preflight_lun_hotplug(ctxt, instance)`: requires can_send_version('6.6'), calls exactly that version on the owning compute, never downconverts. Unknown/missing/non-integer internal response version is unsupported, including JSON true and 1.0.
- `ComputeManager.preflight_lun_hotplug(context, instance)`: capability gate, fresh DB instance reload with system_metadata, exact host/project agreement and active vm_state, strict repository topology read (only named LunHotplugNotFound becomes unmanaged empty topology), then adapter.readiness. No admission, guard claim, topology allocation, writes or effects. An existing active operation/task guard remains untouched and readable with the flag disabled.
- RPC response: `{'version': 1, 'machine': machine_dict, 'new_attach_enabled': bool, 'allowed_volume_type_ids': list}`. Driver/readiness capability is separate from new-attach enablement. API admission must still inspect actual owning project, volume status/all attachments/type UUID/encryption/multiattach and repeat native checks in the actual executor. Preflight is not a durable authorization grant.

The config help records the future executor's host-shared external-lock requirement: every compute/recovery container on the same host must use the same `[oslo_concurrency] lock_path` directory and underlying shared mount/inodes. A container-private directory cannot exclude another process. No lock implementation or execute handler is claimed in this unit. Kernel lock release also does not settle timed-out external requests.

## HTTP401 regression

`LunCinderApiTestCase.test_once_mutations_never_refresh_after_401` uses the real cinderclient/Keystone/requests stack and a refresh-capable token plugin. Each once-only create/update/complete/delete sees HTTP401, sends one native HTTP request and performs zero token invalidations. A legacy delete against HTTP401 then204 proves two requests, one invalidation and the refreshed token header. No production change was needed: existing allow_reauth=False passes; legacy semantics remain intact. This is coverage closure, not a claim of a pre-existing production failure.

## TDD and validation

All commands used this clone's existing `.venv` and `validation/run-unit.py`. Every test/style invocation captured its own process exit, including failures. No harness/dependency changes. Full retained logs are under `task-3c1-validation/`.

Common native prefix: `NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py`. Identity-only runs omit NOVA_UNIT_SYNC_TPOOL.

| Log | Selection/change | Exit and evidence |
| --- | --- | --- |
| inventory-red | privsep IdentityTest with new inventory tests | 1; 18 tests, 7 missing-API errors; later assertions did not run before APIs existed |
| inventory-green | same | 0; 18 tests |
| inventory-strict-red | missing FC interface and unknown SCSI transport cases | 1; 22 tests, 2 meaningful false-ABSENT failures |
| inventory-strict-green | same after conservative classification | 0; 22 tests |
| inventory-crosscheck-red | remaining SCSI block without inventory entry, missing DM metadata, iterator bound | 1; 25 tests, 3 meaningful failures |
| inventory-crosscheck-green | same after reverse checks and bounded consumption | 0; 25 tests |
| native-red | complete native adapter module including new APIs | 1; 31 tests, 5 missing-API errors |
| native-green | same after implementation | 0; 31 tests |
| contract-red | new manager contract module + RPC gate + libvirt factory | 1; 7 missing-contract errors |
| contract-green | same after implementation | 0; 7 tests |
| version-red | new manager module + unknown response RPC test | 1; 8 tests, 2 meaningful unknown-version acceptance failures and 1 test-fixture API error |
| version-green | strict contract response gates | 0; 8 tests |
| version-type-red | RPC unknown-contract test extended to true and1.0 | 1; 1 test, true incorrectly accepted as integer1 |
| version-type-green | manager contract + both new RPC tests | 0; 9 tests |
| observe-error-red | privsep communication exception observation | 1; 1 error from leaked RuntimeError |
| focused-green | full native adapter + full privsep module + manager contract | 0; 67 tests, including safe UNKNOWN after privsep failure |
| lun-task3c-auth | explicit401 regression | 0; 1 test |
| lun-task3c-auth-all | whole LunCinderApiTestCase | 0; 13 tests |

Logs use the prefix `lun-task3c1-` except the three retained `lun-task3c-auth*` logs. Intermediate fixture/implementation diagnostics were corrected without weakening requirements: existing patched auth mock cannot be autospecced twice; base virt driver needed its explicit exception import; strict temporary subsystem resolution required creating the fixture's `/bus/scsi` target; current oslo_config.set_override no longer accepts enforce_type (it validates directly). One edit script initially expected a nonexistent manager db import and stopped before manager/service changes; its subsequent test correctly showed those missing contracts. These are not represented as product RED proofs.

Affected regression command:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py $(cat .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-2-machine-driver-selection.txt) nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_lun_hotplug_capability_and_adapter_factory nova.tests.unit.virt.libvirt.test_lun_topology nova.tests.unit.virt.libvirt.test_config nova.tests.unit.virt.libvirt.volume.test_volume nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.privsep.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_contract nova.tests.unit.compute.test_rpcapi nova.tests.unit.volume.test_cinder nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.objects.test_lun_hotplug nova.tests.unit.objects.test_service nova.tests.unit.objects.test_objects
```

`regression.log`: **exit0, 910/910 passed**. After this run the only behavior change was stricter integer response-version validation; the covering manager/RPC tests were rerun as version-type-green, **exit0, 9/9 passed**. Affected manager behavior is exercised by the new real-cell tests, not claimed as a run of all manager tests. All object fingerprints and Service history checks passed. Full project/tox/native suites were not run.

Final cached flake8 E/F/W covers all changed production/test files with the established ignored codes plus a per-file E501 exception for the pre-existing full libvirt driver line (current line6229, unchanged in this unit). Full-style diagnostic log first found that known baseline plus one new manager long line; the new line was wrapped. Final `style-green.log`: exit0, empty. `git diff --check`: separate command, exit0. Earlier style wrapping findings were fixed. Existing macOS native-syscall/storage-client/fake synchronous-I/O harness notices, pbr/distutils and oslo_concurrency eventlet deprecations remain; output is not warning-free.

## Self-review, files and limits

Self-review fixed false absence from missing protocol metadata, unknown SCSI classification, orphan/incomplete DM metadata, missing reverse SCSI inventory, unbounded iterator consumption; strict internal response-version checks and safe UNKNOWN for privsep communication failures all have regression evidence above. Original observed-versus-authorized path semantics remain intact. The new capability is independent of enable_lun_hotplug. Existing legacy disk/cdrom code paths were not rewritten. No operation status or guard is updated by preflight.

Changed files: compute manager/rpcapi/task_states; conf/compute; objects/service; privsep/lun_hotplug; virt/driver and libvirt driver/lun_hotplug; tests for compute read-only contract/RPC, privsep inventory, libvirt adapter/factory, and the Cinder401 regression. No DB migration/field changes, no execute implementation, no dependencies/harness edits, no neighboring repository, source archive, remote service, real host or SAN mutation.

Tests use realistic temporary sysfs layouts and native/HTTP doubles. They do not prove actual Linux privsep/sysfs/DM ABI behavior, QEMU/libvirt runtime detach/event semantics, SAN device lifecycle, concurrency/HA, remote completion or fencing. The conservative transport support restrictions above must be qualified on intended hardware. Task3c2/3c3 must implement durable single-owner execution and all interruption matrices; Task6 must settle uncertain old effects before resource retirement. Full Task3 is not complete.


## Review fix round 1 — strict inactive descriptors and complete directory bounds

Review: `task-3c1-review.md`, both Important findings. Fix base: `fd78ed1`. Fix commit: `44a8d69` — Validate both LUN XML scopes and bound native directory scans. All earlier evidence is retained; this section supersedes the original readiness/source-path and directory-bounding claims where noted.

Readiness now resolves each saved managed alias in **both** live and inactive XML and runs the full strict native `_descriptor` on each. Every retained controller matches its saved semantic descriptor in both scopes. Every allocated disk must remain a raw block LUN with its saved alias/address, and both safe disk descriptors must agree. A managed incompatible shape raises path-free LunHotplugConflict. The original topology `_same_devices` checks remain for preserved frontend topology but no longer stand in for native disk validation. Explicit regressions cover inactive block-to-file/source-file and raw-to-qcow2 changes, repeat them in the live scope, and cover inactive controller model drift. Existing whole-device checks for detach remain required.

Readiness has no independently loaded protected BDM authorization from which to prove that two different source paths are aliases of the same allowed whole LUN. It therefore conservatively rejects unequal source path strings across the managed live/inactive disks, even if a later privileged check might establish a shared WWID. The controller accepted this conservative limit. Source strings remain internal comparison data; they are not added to readiness/RPC responses or safe journal intents. The source-drift regression proves rejection in either scope. The later coordinator must still independently check protected BDM/attachment ownership, original sealed authorization/hashes and actual whole-device identity.

All privileged directory enumeration now uses **context-managed os.scandir**, not Path.iterdir: inspection of the installed Python3.11 pathlib implementation showed Path.iterdir calls eager os.listdir before yielding. Merely wrapping Path.iterdir in islice would not bound the actual directory read. The common `_inventory_names` limits consumption to 4097 entries (4096 plus overflow detection), closes its scanner on normal/rejecting paths, and is now used by `_whole`, initial multipath slave inspection and the slave reread. Direct SCSI slave rejection uses a context-managed scanner and reads at most one entry; a first slave already establishes an unsupported stacked device. Existing metadata errors still raise Unsupported or become UNKNOWN at the observation boundary. No read failure becomes absence, no identity requirement is weakened, and no new native mutation is added.

New chain regressions invoke the complete inventory path with realistic temporary layouts and inject an OS scanner iterator which fails if consumed beyond its bound. They cover inventory -> SCSI -> `_whole`, inventory -> matching mapper -> `_whole` after a smaller first read, direct-SCSI slave short-circuit, and both initial/reread multipath slave scans through the existing whole-device inspector. A complete successful inventory plus device-inspection regression forbids os.listdir entirely, proving the native read path no longer depends on eager directory materialization. The isolated bounded-helper test additionally checks scanner context exit. The only production enumeration sites are the bounded scandir helper and the one-entry scandir slave check.

### RED / GREEN and final validation

All commands ran from `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`. Each test/style command captured its own exit status, and final diff check ran separately. Logs below are retained under `task-3c1-validation/` with the `lun-task3c1-` prefix.

Initial command, after adding the descriptor and complete-chain regression tests but before production fixes:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.privsep.test_lun_hotplug
```

- `review1-red.log`: **exit1**, `Ran 68 tests`, `FAILED (failures=7)`. Three managed disk cases incorrectly returned readiness (inactive file backing, non-raw format, unproved source-path drift). Four helper-chain regressions exceeded the permitted iterator consumption, including direct-SCSI slave enumeration. Controller-model drift was already rejected and remains covered; it is not counted as a new failing behavior.
- `review1-green.log`: **exit0**, `Ran 68 tests`, `OK` after initial semantic/bounded-helper changes.
- Final audit then identified eager pathlib enumeration. OS-boundary scanner tests plus the no-listdir test were added before changing production enumeration. Same command: `review1-scandir-red.log`, **exit1**, `Ran 69 tests`, `FAILED (failures=5)`. The eager-listdir assertion failed and four scanner-boundary regressions showed the old implementation bypassing the constrained OS scanner. A preceding edit script had a syntax error and ran the unchanged68-test suite; that intermediate unchanged-suite pass is not represented as RED evidence.
- Same command after context-managed os.scandir implementation: `review1-scandir-green.log`, **exit0**, `Ran 69 tests`, `OK`.

Final combined selection includes both complete native modules and directly affected manager/readiness/RPC/capability contracts:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.privsep.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_contract nova.tests.unit.compute.test_rpcapi.ComputeRpcAPITestCase.test_lun_preflight_requires_66_without_fallback nova.tests.unit.compute.test_rpcapi.ComputeRpcAPITestCase.test_lun_preflight_rejects_unknown_contract_response nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_lun_hotplug_capability_and_adapter_factory
```

`review1-final-green.log`: **exit0**, **79/79 passed**, `OK`. An earlier directly affected contract run also passed **10/10**, exit0 (`review1-contract-green.log`). The broad910-test selection was deliberately not rerun for this scoped fix, per controller instruction; no broader regression claim is added.

Final style command (only the four changed files; no per-file exception needed):

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/privsep/lun_hotplug.py nova/virt/libvirt/lun_hotplug.py nova/tests/unit/privsep/test_lun_hotplug.py nova/tests/unit/virt/libvirt/test_lun_hotplug.py
```

`review1-style-green.log`: **exit0**, empty. Earlier `review1-style.log` contains a long test-context-manager line that was wrapped. Separate `git diff --check`: **exit0**. Existing harness and deprecation/policy notices remain disclosed; these results are not warning-free or native Linux/libvirt/SAN acceptance.

Only four scoped implementation/test files changed. Self-review confirmed semantic comparison in both scopes, no source-path leakage, scanner closure, bounds applying through reused helpers, retained exact WWID/allowlist and whole-device checks, and unchanged no-effect/read-only behavior. Executor, tenant API, recovery/settlement and hardware-qualification work remains in the later units previously listed.
