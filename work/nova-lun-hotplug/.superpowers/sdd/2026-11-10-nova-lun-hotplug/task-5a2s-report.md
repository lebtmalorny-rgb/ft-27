# Task5a2s — review fixes implemented; pending targeted re-review

Review range: `e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6` through the commit
containing this final report. Checkpoint1 is `7ab8ab0`; checkpoint2 is `5e7a182`;
checkpoint3 `2c18fc2` contains snapshots and the explicit unmanaged interleaving
correction.
The package retains the complete attach/detach/offloaded/legacy, PUT+swap, and
snapshot scope. The independent full-package review found S1/S2 and evidence gaps S3/S4.
They are addressed in the combined fix round recorded below; targeted re-review
range is `2c18fc299d28bce86c626461162bb5ea2a707307` through this report’s fix commit. This is **scoped local source-test evidence**, not acceptance of actual
RPC rollout, native devices, all storage protocols, or production activation.

## Final implementation and fixed contracts

* Actual API admission precedes BDM/Cinder mutations; reserve-call/final-cast
  timing and public return/body behavior remain. Compute claim winners alone
  capture under the shared external UUID lock, seal and dispatch once, retain
  one grant through actual helpers and fixed local writes, then verify and
  atomically finish. Repeated/delayed delivery observes saved state and never
  constructs an invocation from DISPATCHED/UNKNOWN or a receipt.
* Hosted modern/legacy ordinary attach and detach preserve readonly/CD-ROM,
  multiattach, tagged metadata, encryption and stopped/running/paused scopes.
  Offloaded flows use actual API-side no-domain contracts, null host/name,
  modern/legacy Cinder calls and delete-on-termination. Native removal must
  settle before encryptor/connector/Cinder cleanup. Unknown halts later sends,
  retries, compensating cleanup, local saves and success.
* Attribute PUT and swap keep one token and attributes-first order, exact old
  and new BDM/attachment/volume identities, migration size/save_volume_id,
  actual copy/pivot/redefine helpers, and a fixed BDM rebind receipt. Managed
  LUN swap stays refused. The selected native-LUKS-v1 swap branch is refused
  before attributes; the external-LUKS2 branch now has a composed installed FC+encryptor+owned
  libvirt swap success test added in the review-fix round.
* Snapshot create/delete use the actual assisted controller, API, manager,
  libvirt Guest/block-job and BDM refresh bodies. Create preserves eligible
  no-agent unquiesced success, with no second snapshot after ambiguous quiesced
  send. Live pull/commit require exact job completion event plus settled job
  absence and expected backing chain; stopped rebase uses one invocation-bound
  qemu-img call. Offline intermediate commit stays refused. Exact Cinder
  snapshot/volume/status is checked before native effect; the one90% callback
  follows known native completion, then available/100% or known-callback delete
  absence is required before exact modern/legacy CI refresh and atomic receipt.
* OVO `InstanceDeviceMutation` is **1.4/MIN1.4**; actual fingerprint is
  `1.4-621fe788540b04059d8a9ab12ee281b6`. Explicit support levels1/2/3 cover
  ordinary storage, PUT+swap, and snapshots. Old conductors/receivers refuse
  before admission/effects. Existing flow1/2 saved records remain readable
  with their original validation; object downgrade/reinterpretation is refused.
* New fixed flow1 kinds are `volume_attach_legacy`, `volume_attach_offloaded`,
  `volume_attach_legacy_offloaded`, `volume_detach`, `volume_detach_offloaded`,
  `volume_attributes`, `volume_swap`, `volume_snapshot_create` and
  `volume_snapshot_delete`. Existing modern attach2 shapes are retained.
  Exact schemas live in the contract modules; no arbitrary field writer exists.
  Local checkpoints are `device_metadata_updated` before `bdm_connected`,
  `storage_detached`, `bdm_swapped`, and `snapshot_connection_refreshed`.
* New unmanaged descriptor proofs explicitly use `target_v1` domain/target
  hashes. Swap adds target_source_free_hashes; snapshot adds target frontend
  hashes. Existing scope_hashes/source_free_hashes retain their full-layout
  meaning for historical validation. Managed proofs preserve the complete
  layout; ordinary unrelated layouts do not acquire managed LUN parser limits.
  Tagged metadata writers use explicit `disk_target_v1` output hashes and CAS
  only the selected disk entry, preserving concurrent unrelated entries.
  Offloaded unmanaged detach has an explicit sealed metadata_mode; managed and
  historical no-domain records keep whole-metadata semantics. Exact same-disk
  metadata drift still refuses. No unmanaged NIC-wide serialization was added.

## Qualification and remaining closure limits

Selected local source-test tuple: os-brick6.11.1, keystoneauth1 5.10.0,
oslo.concurrency7.1.0, python-cinderclient9.7.0. Dependencies were not changed.
Installed helper bodies are exercised through invocation-owned adapters for
Linux generic iSCSI TCP (including selected multipath worker paths), generic FC,
native LUKS1 and external LUKS2. No library fork, decorator unwrapping, global
production monkeypatch, or cached-helper mutation was added. Unknown dependency
or selected helper signatures/configuration refuse; unsupported late Cinder CI
or encryptor/provider retains the admission and causes no further native effect.
This is not a claim for iSER, vendor FC variants, RBD, NVMe, VSBD or every backend.

Snapshots independently qualify already-attached **NFS file-backed qcow2** with
an exact normalized absolute same-directory backing chain (bounded32 nodes),
known file formats and explicit terminal backing information. This does not
qualify NFS connect/mount, network-backed snapshot chains, relative/opaque
backing layouts or arbitrary backends. Existing unselected unmanaged legacy
routes remain available and selected unsupported layouts fail closed. The
native event ABI/delivery, libvirt persistent/live chain behavior, actual
qemu-img and supplied PVS Cinder terminal policy need target-host qualification.
Subscription cleanup only deregisters bookkeeping; a lost registration reply
may leave an unidentifiable subscription and retained admission, never repair
or a repeated storage operation.

The privileged LUKS probe uses identity-bound complete reads of only the primary
and pinned-v2.7.5-compatible secondary header regions. Signatures, nonzero
unknown bytes, short/I/O reads or identity drift forbid initial formatting.
Zero sampled regions mean only the qualified negative-header branch of the
existing encryption policy, never proof of a blank device. No default isLuks
read-only assumption, metadata parser, repair command, or forced-format input.
Real Linux sysfs/DM/cryptsetup/block-device behavior remains unverified.

Mandatory downstream LUN closure remains explicit: `lun_hotplug.NativeAdapter`
still delegates its connection phase through the cached legacy volume driver
after before_send. It does **not** acquire this package's single-attempt native
connector guarantees. Final5a2 must pass an invocation retained from the winning
LUN dispatch into the qualified owned connector adapter, with native_call,
check_native, worker accounting, mark_incomplete and exact removal proof;
marshal owner-thread authority separately. Never invent an ordinary BDM token
or reconstruct a native scope from a saved LUN phase. This interface handoff is
named remaining full5a2 work, not a claim of core LUN native closure.

Unmanaged interleaving is proven with actual storage receivers/writers and a
clearly labelled independent NIC XML/metadata peer, plus two legitimate
ordinary/offloaded admissions and first-LUN exclusion. The real NIC producer,
typed metadata writer and call/cast token interleaving remain5a2n/final closure.
Actual advertised compute RPC serialization/version fencing, all direct ORM
and lifecycle bypasses, service rollout/host fencing and5b–h remain gated.
Public token transport selectors stay unset; no service71/RPC6.7 advertisement
or first-LUN activation was added. No native storage, cloud, power, archive,
neighbor-checkout or dependency modifications occurred.

## Final verification summary

Checkpoint1:157 tests/14.493s. Checkpoint2:67 selected tests/3.721s plus5
admission/OVO checks. Checkpoint3 integration: **207 tests/22.346s, OK** across
actual storage receiver/OVO/DB/helper paths, swap, snapshot and descriptor tests.
Snapshot-specific38-test qualification and5 metadata replay/historical/managed
checks passed. Selected existing snapshot API/libvirt/manager regressions and
OVO fingerprint passed (38 actual tests); a mistaken extra selector was corrected
and its actual qemu-img test passed separately with the Cinder HTTP callback
loss/body test. Existing BDM refresh tests and final style/AST/diff evidence are
recorded below. All runs use bounded subprocesses; no unchanged common685 or
full repository suite was rerun.

Everything below is chronological evidence. Statements such as “in progress”,
“unsupported factory” or “remaining work” in those checkpoint notes describe
that historical step, not the final state above. Failed intermediate runs and
fixture/selector corrections are preserved rather than presented as passes.

## Verification provenance retained so far

All commands run in `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`, using
the existing local environment; dependencies were not installed or changed.
Each test invocation used this exact bounded supervisor, substituting the
literal `arguments` and log path from the table below:

```python
from pathlib import Path
import subprocess
cmd = ['.venv/bin/python', 'validation/run-unit.py', *arguments]
log = Path('.superpowers/sdd/2026-11-10-nova-lun-hotplug/' + log_name)
with log.open('w') as stream:
    result = subprocess.run(cmd, stdout=stream,
                            stderr=subprocess.STDOUT, timeout=60)
print(log.read_text()[-6000:])  # Display length varied; runner was unchanged.
print('runner exit', result.returncode)
raise SystemExit(result.returncode)
```

Supervisor invocation was `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python - <<'PY'`
with that code. Every listed child finished normally within60 seconds; no
termination behavior is claimed. Test prefix in the table is
`nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.`

| Log | Literal arguments (prefix expanded as above) | Observed result |
| --- | --- | --- |
| `task-5a2s-red1.log` | prefix + `test_readonly_disk_helper_and_managed_finish_bind_actual_ci` | 1 run,1 error, exit1; real helper/CI checkpoint succeeded then verifier lacked `connection_info` interface |
| `task-5a2s-green1.log` | prefix + same readonly test; `nova.tests.unit.virt.libvirt.test_device_mutation`; `nova.tests.unit.db.main.test_device_mutation_v2` | 25/25 pass,1.313s,exit0 |
| `task-5a2s-red2.log` | prefix + `test_actual_api_lost_reserve_reply_retains_bdm_and_admission` | 1 run,1 failure,0.272s,exit1; actual old API destroyed reserved BDM,expected1/actual0 |
| `task-5a2s-green2.log` | prefix + same reserve test | 1 run,1 error,0.327s,exit1; retained BDM assertions passed, test expected wrong exception class from real first-LUN admission |
| `task-5a2s-green2b.log` | prefix + same reserve test; prefix + `test_storage_old_conductor_refuses_before_reservation` | 2/2 pass,0.319s,exit0; real first-LUN conflict is `LunHotplugConflict`, old1.1 conductor refuses before BDM/token writes |
| `task-5a2s-red3.log` | prefix + `test_attach_metadata_then_ci_have_one_immutable_grant` | 1 run,1 error,0.310s,exit1; actual helper reaches absent `save_device_metadata` |
| `task-5a2s-green3.log` | prefix + same metadata test; `nova.tests.unit.db.main.test_device_mutation_v2` | 17 run,1 error,1.268s,exit1; real conductor recursively decoded OVO-looking metadata dict argument into an OVO |
| `task-5a2s-green3b.log` | same metadata test + DB module | 17/17 pass,1.232s,exit0; purpose-specific metadata argument uses canonical JSON string across conductor, then exact validated primitive at writer |
| `task-5a2s-red4.log` | prefix + `test_installed_iscsi_timeout_blocks_retry_and_cleanup`; prefix + `test_installed_iscsi_success_and_symlink_failure_retain_scope` | 2 run,2 errors,0.285s,exit1; scoped adapter module absent |
| `task-5a2s-green4.log` | same two installed-iSCSI tests | 2 run,2 errors,0.363s,exit1; real installed synchronization required test lock_path |
| `task-5a2s-green4b.log` | same two tests | 2 run,2 errors,0.410s,exit1; static multipath status probe bypassed injected executor (test fixture refused privsep startup before any helper); second fake lacked that probe |
| `task-5a2s-green4c.log` | same two tests | 2 run,1 failure,0.355s,exit1; overbroad LinuxSCSI fake lacked pure lun_for_addressing, so symlink peer was never reached |
| `task-5a2s-green4d.log` | same two tests | 2/2 pass,0.373s,exit0; retain actual LinuxSCSI and replace only selected syscall peers; installed decorators/retry/catch paths execute |
| `task-5a2s-red5.log` | `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_unmanaged_unrelated_frontend_has_no_managed_layout_policy` | 1 run,1 error,0.162s,exit1; unmanaged capture interface absent |
| `task-5a2s-green5.log` | `nova.tests.unit.virt.libvirt.test_device_mutation` | 9/9 pass,0.200s,exit0 |
| `task-5a2s-red6.log` | prefix + `test_actual_api_delayed_attach_receiver_finishes_once` | 1 run,1 error,0.278s,exit1; internal native factory/receiver not present |
| `task-5a2s-green6.log` | same delayed receiver test | 1/1 pass,0.305s,exit0; duplicate delivery observes succeeded record, exactly create/update/native/complete, no replay |

The readonly test also catches atomic managed finish and preservation of all
existing descriptors. Native/XML observations are peers. The metadata test runs
the real block-device attach body, its explicit CI save and update_db-finally
save through real conductor/SQLite DB; driver physical attachment is a peer.

One read-only diagnostic used `runpy.run_path('validation/run-unit.py',
run_name='__main__')` under `mock.patch('unittest.main')` (zero tests) and printed
a synthetic `InstanceDeviceMetadata(...).obj_to_primitive()` to confirm native
OVO field names. Initial diagnostic imported `nova.objects` without registering
types and failed AttributeError; second imported `virt_device_metadata` directly
and completed. No credentials or native storage data were involved.

Existing runner reports macOS capability shim (native syscalls fail closed),
import-only unavailable storage_client shim and existing distutils/SQLAlchemy/
oslo_concurrency deprecation warnings. No native storage, cloud, power or remote
effect occurred. These local tests are not runtime or all-protocol acceptance.

## Remaining qualification and closure limits

Initial source-test dependency tuple is exactly os-brick6.11.1,
keystoneauth1 5.10.0, oslo.concurrency7.1.0, python-cinderclient9.7.0. Version
preflight is present; private signature/selected-class/native adapter contract
tests are still implementation work. No deployed tuple is established.

Actual production RPC wire serialization/service71/RPC6.7 fencing, full5a2
producer/receiver coverage, broader connectors/encryptors, lifecycle5b-h,
rollout drain and first-LUN activation remain closed. This report will be
updated with all remaining changed-path RED/GREEN, selected regressions,
style/AST/diff checks, exact commit and final boundaries before review.

## Cryptsetup probe clarification carried into implementation

Root independently inspected official cryptsetup v2.7.5 sources. `isLuks` exit1
can represent I/O/unsupported errors and is not definitive non-LUKS evidence;
default crypt_load may also recover/write LUKS2 metadata. The exploratory
negative-exit exemption in the executor was removed before any encrypted
success test/claim. No default isLuks probe is considered read-only here.

Accepted narrow replacement: complete read-only reads of exact stable
connector-selected block identity at primary and all pinned secondary header
locations. Any signature means never format, without claiming full validity;
zero sampled header regions are the qualified initial-format branch, not
proof the entire device is blank. Unrecognized nonzero data, short/I/O reads
or identity drift block formatting. No new repair command, broad metadata
parser, user-supplied blank/force proof or crypto-policy switch. The existing
open/format helpers remain retained-grant effects. Probe implementation and
encrypted helper contract tests are currently in progress.


## Recovery checkpoint: installed encryption and actual Libvirt attach

The native driver factory now owns a shallow driver clone, its host/guest
wrappers and fresh volume helper/connector; shared cached driver state is not
modified. The actual Libvirt attach body and actual metadata rebuild run in the
new test, with only physical guest/connector peers. Source integration is still
in progress: only iSCSI is wired here; FC, disconnect, crypto factory/binding
edge cases and other flows remain open. The earlier factory-stub statement
above describes the historical GREEN6 state, not current source.

Additional exact selector/output evidence (same60s supervisor and prefix):

| Log | Literal arguments | Observed result |
| --- | --- | --- |
| `task-5a2s-red7.log` | `nova.tests.unit.privsep.test_storage_probe` | 3 errors,0.150s,exit1,missing privileged header probe |
| `task-5a2s-green7.log` | same | 3/3,0.169s,exit0; fake stat/open/pread/fstat only |
| `task-5a2s-red8.log` | prefix+`test_installed_luks2_zero_regions_preserve_initial_format_success`; prefix+`test_installed_luks2_existing_header_success_never_formats`; prefix+`test_luks_exit_one_and_probe_io_failure_never_authorize_format`; prefix+`test_luks_probe_io_failure_has_zero_format` | 4 errors,0.498s,exit1,missing scoped encryption executor |
| `task-5a2s-green8.log` | same four selectors | 4/4,0.470s,exit0; actual installed Luks2 body, fake executor and privileged probe |
| `task-5a2s-red9.log` | `nova.tests.unit.privsep.test_storage_probe.MappingProbeTest` | 2 errors,0.162s,exit1,missing mapping observer |
| `task-5a2s-green9.log` | `nova.tests.unit.privsep.test_storage_probe`; `nova.tests.unit.privsep.test_lun_hotplug` | 45/45,0.613s,exit0; bounded sysfs fixture + read-only DM target primitive, original LUN wrapper unchanged in meaning |
| `task-5a2s-red10.log` | prefix+`test_real_libvirt_attach_uses_owned_connector_and_guarded_save` | 1 error,0.304s,exit1,driver factory deliberately unsupported |
| `task-5a2s-green10.log` | same | 1 error,0.319s,exit1; host peer lacked supports_amd_sev |
| `task-5a2s-green10b.log` | same | 1 error,0.306s,exit1; synthetic nested flavor retained dirty fields |
| `task-5a2s-green10c.log` | same | 1 failure,0.289s,exit1; diagnostic assertion identified exactly flavor as additional dirty field |
| `task-5a2s-green10d.log` | same | 1/1,0.304s,exit0; fixture reset recursively, actual driver/volume configuration/metadata/BDM save bodies |

Mapping observation returns only kind and block identity. It compares bounded
kernel DM-name inventories and selected device identity around the read, checks
single crypt slave or exact multipath node, and uses active DM_TABLE_STATUS
without table/key output. It chooses a helper name branch only, never settles
an unknown operation or proves external stability after observation. Unreadable
inventory and inconsistent binding raise; no status-exit/path-absence heuristic.


## Scoped adapter and receipt follow-up verification

Same bounded supervisor as above; native-workers uses timeout30 seconds, all others60. Every child completed; no stranded test was repeated.

| Log | Exact selectors | Result |
| --- | --- | --- |
| `task-5a2s-green11.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_zero_regions_preserve_initial_format_success`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_existing_header_success_never_formats`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_luks_exit_one_and_probe_io_failure_never_authorize_format`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_luks_probe_io_failure_has_zero_format`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_existing_mapping_never_reads_decrypted_header`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_mapping_io_failure_is_not_absence` | Ran 6 tests in 0.675s; FAILED (errors=6); exit1 |
| `task-5a2s-green11b.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_zero_regions_preserve_initial_format_success`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_existing_header_success_never_formats`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_luks_exit_one_and_probe_io_failure_never_authorize_format`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_luks_probe_io_failure_has_zero_format`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_existing_mapping_never_reads_decrypted_header`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_mapping_io_failure_is_not_absence` | Ran 6 tests in 0.645s; OK; exit0 |
| `task-5a2s-red12.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_fc_success_preserves_generic_connector`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_fc_identity_failure_cannot_settle` | Ran 2 tests in 0.344s; FAILED (errors=2); exit1 |
| `task-5a2s-green12.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_fc_success_preserves_generic_connector`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_fc_identity_failure_cannot_settle` | Ran 2 tests in 0.348s; OK; exit0 |
| `task-5a2s-red13.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_zero_regions_formats_once_then_creates_secret`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_header_opens_without_format`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_identity_drift_blocks_format_and_secret`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_existing_crypt_mapping_is_not_blank_raw_device` | Ran 4 tests in 0.494s; FAILED (failures=1); exit1 |
| `task-5a2s-green13.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_zero_regions_formats_once_then_creates_secret`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_header_opens_without_format`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_identity_drift_blocks_format_and_secret`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_existing_crypt_mapping_is_not_blank_raw_device` | Ran 4 tests in 0.498s; OK; exit0 |
| `task-5a2s-red14.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_attach_metadata_wrong_native_address_cannot_confirm`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_attach_metadata_drift_after_receipt_cannot_confirm` | Ran 2 tests in 0.389s; FAILED (failures=2); exit1 |
| `task-5a2s-green14.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_attach_metadata_wrong_native_address_cannot_confirm`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_attach_metadata_drift_after_receipt_cannot_confirm`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_attach_metadata_then_ci_have_one_immutable_grant` | Ran 3 tests in 0.490s; OK; exit0 |
| `task-5a2s-red15.log` | `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_attach_cannot_change_unrelated_source_or_interface_policy` | Ran 1 test in 0.151s; FAILED (failures=1); exit1 |
| `task-5a2s-green15.log` | `nova.tests.unit.virt.libvirt.test_device_mutation`; `nova.tests.unit.db.main.test_device_mutation_v2` | Ran 26 tests in 1.219s; OK; exit0 |
| `task-5a2s-red16.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_late_iscsi_worker_records_settlement_after_another_worker_poison` | Ran 1 test in 0.301s; FAILED (errors=1); exit1 |
| `task-5a2s-green16.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_late_iscsi_worker_records_settlement_after_another_worker_poison`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_iscsi_timeout_blocks_retry_and_cleanup`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_iscsi_success_and_symlink_failure_retain_scope` | Ran 3 tests in 0.423s; OK; exit0 |
| `task-5a2s-native-workers.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_iscsi_multipath_joins_native_workers_before_success`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_iscsi_native_worker_timeout_blocks_late_send` | Ran 2 tests in 3.433s; OK; exit0 |

GREEN11 first revealed that os-brick Executor._execute is a decoding wrapper,
not the injected callable; the owned encryptor now explicitly retains its
executor before calling the installed constructor. GREEN11b tests actual
installed LUKS2 bodies through the owned factory, including old crypt mapping
name preservation and unreadable mapping refusal.

RED13 caught native LUKS1 treating an existing external crypt mapping as a raw
format candidate. The selected native branch now refuses that incompatible
mapping before probe/format/secret. Its negative probe and format share one
identity-bound executor. Existing raw-header success and initial raw format
success remain covered.

RED14 caught metadata drift/wrong native address at confirmation. Current
metadata hash and exact generated PCI bus address are now checked both at
confirmation and final atomic finish. RED15 caught unrelated source/filter
policy drift invisible to the managed topology descriptor shape. Fresh captures
retain full per-scope frontend hashes, normalize equivalent numeric addresses,
and preserve those hashes in result linkage; existing stored flow shapes are
not rewritten. The topology preimage still compares only topology data.

RED16 safely calls a late worker after another worker poisons the scope; it
never strands the installed loop. Owned worker progress now records stopped
and failed counts even if scope refuses entry, with native mutex protection
for monotonic counters. Two subsequent installed multipath tests use actual
native threads: normal two-login discovery joins both workers; first login
reply loss permits one send, refuses late sends/cleanup, and leaves zero
workers with sticky uncertainty. No native storage syscall was executed.

Mandatory shared consumer still open: nova/virt/libvirt/lun_hotplug.py
NativeAdapter.execute_connection currently delegates to cached legacy driver
connect/disconnect after one before_send callback. It has not gained the new
owned connector guarantees. Final5a2 closure must construct a retained scope
only on winning LUN dispatch and marshal owner-thread authority separately;
never create a scope from a saved DISPATCHED row or invent an ordinary token.
Reusable connector scope methods are native_call, check_native, worker
accounting and mark_incomplete. Existing LUN legacy delegation is not native
single-attempt closure.


## Hosted detach checkpoint, still incomplete package

| Log | Exact selectors | Result |
| --- | --- | --- |
| `task-5a2s-red17.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_actual_detach_begin_timeout_retains_original_bdm_and_admission` | Ran 1 test in 0.257s; FAILED (failures=1); exit1 |
| `task-5a2s-green17.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_actual_detach_begin_timeout_retains_original_bdm_and_admission` | Ran 1 test in 0.288s; OK; exit0 |
| `task-5a2s-red18.log` | `nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_preserves_bodies_and_selected_attachment`; `nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_http_loss_has_one_send_and_no_cleanup` | Ran 2 tests in 0.141s; FAILED (errors=2); exit1 |
| `task-5a2s-green18.log` | `nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_preserves_bodies_and_selected_attachment`; `nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_http_loss_has_one_send_and_no_cleanup` | Ran 2 tests in 0.151s; OK; exit0 |
| `task-5a2s-red19.log` | `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_detach_requires_seen_exact_target_and_preserves_every_other_field` | Ran 1 test in 0.130s; FAILED (errors=1); exit1 |
| `task-5a2s-green19.log` | `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_detach_requires_seen_exact_target_and_preserves_every_other_field` | Ran 1 test in 0.160s; OK; exit0 |
| `task-5a2s-red20.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_actual_detach_receiver_removes_bdm_after_known_native_and_cinder` | Ran 1 test in 0.278s; FAILED (errors=1); exit1 |
| `task-5a2s-green20.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_actual_detach_receiver_removes_bdm_after_known_native_and_cinder` | Ran 1 test in 0.324s; OK; exit0 |
| `task-5a2s-red21.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_real_libvirt_detach_verifies_absence_before_disconnect`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_real_libvirt_detach_reply_loss_never_disconnects_matching_xml`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_real_guest_swallowed_xml_error_cannot_be_absence` | Ran 3 tests in 0.323s; FAILED (errors=3); exit1 |
| `task-5a2s-red21b.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_real_libvirt_detach_verifies_absence_before_disconnect`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_real_libvirt_detach_reply_loss_never_disconnects_matching_xml`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_real_guest_swallowed_xml_error_cannot_be_absence` | Ran 3 tests in 0.845s; FAILED (errors=1); exit1 |
| `task-5a2s-green21.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_real_libvirt_detach_verifies_absence_before_disconnect`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_real_libvirt_detach_reply_loss_never_disconnects_matching_xml`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_real_guest_swallowed_xml_error_cannot_be_absence` | Ran 3 tests in 0.747s; OK; exit0 |

Same60s bounded subprocess supervisor. RED17 demonstrates the actual API
begin-detaching reply-loss admission gap. Hosted detach now has its own
`volume_detach` flow1, immutable exact BDM binding (including nullable legacy
attachment), API begin_detaching grant and compute handoff. No attach1/2 row
is reinterpreted. New ordinary Cinder once methods exercise the actual installed
client/session/request stack with only HTTP peers: begin, initialize, terminate,
attach and detach preserve payload/selected identity; each500/504/read-timeout
has exactly one send and no compensating cleanup.

RED20/GREEN20 use actual delayed API→conductor→DB→manager/block-device→Cinder
helper bodies with a native-only factory peer. The new typed removal capture
binds the seen source/target plus each scope's exact remaining frontend hash;
missing-before, leftover-after, scope mismatch and unrelated drift refuse.
The compute scope records this proof before Cinder unmap/delete and atomically
removes metadata/BDM with one retained-grant local receipt. Duplicate delivery
observes saved success; actual native disconnect qualification remains open.

RED21 first failed on the test's missing standard fake-libvirt fixture; the
fixture was added, and RED21b then failed the meaningful positive path because
it lacked the required removal proof. The owned host now clones actual Guest
and wraps its native domain too, so Guest.get_disk cannot swallow XML I/O
failure as absence. GREEN21 runs the actual Libvirt detach/Guest bodies with
native domain and connector peers: config-only success disconnects only after
strict removal proof; a completed detach with lost reply or swallowed XML read
failure has zero disconnect/Cinder-delete and retains BDM/admission. Driver
factory is now enabled for this selected scoped path; installed connector
DISCONNECT is still deliberately refused until dedicated binding/absence tests.

Scoped live detach selects one attempt and treats missing completion event as
unknown; live/event tests remain outstanding. Scope-specific disappearance
catches no longer authorize disconnect. Existing public/unscoped behavior is
unchanged; direct managed bypass guards are still required before checkpoint1.

No checkpoint commit yet. Still open in checkpoint1: installed strict
disconnect (including encrypted close and exact connection binding), live and
managed/legacy detach, offloaded flows, all existing valid API states, direct
managed guards, receipt replay/stale/rollback negatives, selected regressions
and style/fingerprint checks. Swap/PUT and snapshots remain later checkpoints
within the same full package. No native/cloud/runtime acceptance is claimed.


## Installed disconnect qualification, checkpoint1 still open

Same bounded60s subprocess command form (`.venv/bin/python validation/run-unit.py` plus exact selectors below), no native device actions.

| Log | Exact selectors | Result |
| --- | --- | --- |
| `task-5a2s-red22.log` | `nova.tests.unit.privsep.test_storage_probe.ConnectionProbeTest.test_absence_requires_complete_readable_inventory`; `nova.tests.unit.privsep.test_storage_probe.ConnectionProbeTest.test_selected_identity_and_all_paths_are_required_before_removal` | Ran 2 tests in 0.168s; FAILED (errors=2); exit1 |
| `task-5a2s-green22.log` | `nova.tests.unit.privsep.test_storage_probe.ConnectionProbeTest.test_absence_requires_complete_readable_inventory`; `nova.tests.unit.privsep.test_storage_probe.ConnectionProbeTest.test_selected_identity_and_all_paths_are_required_before_removal` | Ran 2 tests in 0.164s; OK; exit0 |
| `task-5a2s-red23.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_disconnect_finishes_only_after_exact_device_removal`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_disconnect_loss_has_no_cinder_or_cleanup`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_empty_discovery_cannot_settle_detach` | Ran 3 tests in 0.794s; FAILED (errors=2); exit1 |
| `task-5a2s-green23.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_disconnect_finishes_only_after_exact_device_removal`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_disconnect_loss_has_no_cinder_or_cleanup`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_empty_discovery_cannot_settle_detach` | Ran 3 tests in 0.752s; OK; exit0 |
| `task-5a2s-red24.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_close_preserves_successful_detach`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_wrong_device_close_never_settles` | Ran 2 tests in 0.671s; FAILED (errors=2); exit1 |
| `task-5a2s-red24b.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_close_preserves_successful_detach`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_wrong_device_close_never_settles` | Ran 2 tests in 0.636s; FAILED (failures=1); exit1 |
| `task-5a2s-green24.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_close_preserves_successful_detach`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_wrong_device_close_never_settles` | Ran 2 tests in 0.620s; OK; exit0 |

RED22 missing bounded connection observation; GREEN22 exact selected block/sysfs
identity, nonempty complete path set, stable before identity and complete readable
post-removal inventory. No ordinary WWID/type restriction. Multipath-specific
proof cases remain to be added.

RED23/GREEN23 execute actual hosted API/conductor/DB/manager/block-device/libvirt,
Guest, installed iSCSI connector and LinuxSCSI removal bodies. Only native
syscall/HTTP/discovery peers are substituted. Known removal completes once;
completed device deletion with lost reply stops Cinder/delete and retains BDM;
empty discovery cannot settle detach. Owned SCSI seam routes the static multipath
probe through the guarded executor and blocks direct finally symlink cleanup
on uncertainty. The connector keeps the installed named external lock and body;
its encrypted-link decorator is replaced locally because it swallowed unlink
failure. Qualified disconnect checks exact selected-device membership before
removal and exact absence only after known helper success. FC body uses the same
seam but needs dedicated installed-path tests before claiming it qualified.

RED24 initially exposed a test-only missing key-manager constructor fixture;
RED24b then demonstrated wrong-device cryptsetup exit4 being accepted as successful
detach. GREEN24 keeps actual installed LUKS2 close success but requires a current
exact crypt mapping, single attempt/exit0 and complete readable named DM absence.
Exit4 is unknown, stops disconnect/Cinder, retains BDM. No key lookup or real
cryptsetup command ran. Private mapping-absence primitive needs direct fixture
coverage; no native/runtime acceptance is implied.


## Further checkpoint1 tests and explicit offloaded contracts

Same60s bounded supervisor; exact runner `.venv/bin/python validation/run-unit.py` plus selectors:

| Log | Exact selectors | Result |
| --- | --- | --- |
| `task-5a2s-fc-disconnect.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_fc_disconnect_preserves_complete_native_success`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_fc_disconnect_loss_retains_bdm`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_fc_empty_paths_do_not_prove_detach` | Ran 3 tests in 0.734s; OK; exit0 |
| `task-5a2s-red25.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_detach_confirmation_links_exact_local_receipt`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_detach_local_writer_exact_wire_replay_is_one_commit` | Ran 2 tests in 0.369s; FAILED (failures=1); exit1 |
| `task-5a2s-green25.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_detach_confirmation_links_exact_local_receipt`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_detach_local_writer_exact_wire_replay_is_one_commit` | Ran 2 tests in 0.374s; OK; exit0 |
| `task-5a2s-red26.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_paused_detach_keeps_live_and_config_scopes`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_resized_detach_keeps_observed_live_scope`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_soft_deleted_detach_keeps_config_only_scope`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_shelved_detach_keeps_config_only_scope`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_unmanaged_detach_preserves_unrelated_opaque_frontend` | Ran 5 tests in 0.493s; FAILED (errors=4); exit1 |
| `task-5a2s-green26.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_paused_detach_keeps_live_and_config_scopes`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_resized_detach_keeps_observed_live_scope`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_soft_deleted_detach_keeps_config_only_scope`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_shelved_detach_keeps_config_only_scope`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_unmanaged_detach_preserves_unrelated_opaque_frontend` | Ran 5 tests in 0.656s; OK; exit0 |
| `task-5a2s-red27.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_attach_preserves_null_host_name_without_compute`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_complete_reply_loss_retains_bdm_and_admission`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_modern_detach_removes_only_after_known_delete` | Ran 3 tests in 0.358s; FAILED (failures=3); exit1 |
| `task-5a2s-green27.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_attach_preserves_null_host_name_without_compute`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_complete_reply_loss_retains_bdm_and_admission`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_modern_detach_removes_only_after_known_delete` | Ran 3 tests in 0.429s; OK; exit0 |
| `task-5a2s-red28.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_legacy_exact_termination_detach_and_volume_delete`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_legacy_termination_loss_stops_later_mutations` | Ran 2 tests in 0.320s; FAILED (errors=2); exit1 |
| `task-5a2s-green28.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_attach_preserves_null_host_name_without_compute`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_complete_reply_loss_retains_bdm_and_admission`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_modern_detach_removes_only_after_known_delete`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_legacy_exact_termination_detach_and_volume_delete`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_legacy_termination_loss_stops_later_mutations` | Ran 5 tests in 0.576s; OK; exit0 |
| `task-5a2s-red29.log` | `nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_volume_delete_once_preserves_success_and_never_retries_unknown` | Ran 1 test in 0.127s; FAILED (errors=1); exit1 |
| `task-5a2s-green29.log` | `nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_volume_delete_once_preserves_success_and_never_retries_unknown` | Ran 1 test in 0.133s; OK; exit0 |

Installed generic FC disconnect now has actual-body success/lost-device-delete/
empty-discovery coverage through the same API→DB→real libvirt/helper chain.
RED25 found missing local receipt linkage in detach confirmation. Confirmation
now binds exact receipt hash; full same-wire local-writer replay is one commit.
RED26 found the prior hosted-only active/stopped gate excluding existing public
paused/resized/soft-delete/shelved operations. Fixed allowed states preserve
observed domain scope: paused uses live+config, resized/soft-delete support
observed live or config, stopped/shelved config-only. The unmanaged integration
case preserves opaque aarch64+mdev frontend, without imposing managed LUN layout.

New fixed kinds `volume_attach_offloaded`/`volume_detach_offloaded`, each version1,
require shelved_offloaded and admitted_host=None. Attach has API reserve_bdm
(device_name=None, exact nullable defaults), attachment_create, bind_attachment,
and offloaded_attach phases; no compute handoff. Existing modern Cinder create/
complete payloads remain. Detach seals exact existing full BDM binding, selected
legacy attachment ID and metadata preimage; retained offloaded_detach scope
executes either attachment_delete or exact legacy begin→optional stashed
connector terminate→detach, plus delete-on-termination volume delete. Completion
is explicit no_domain=True and binding/metadata hashes, never fabricated XML.
BDM/metadata removal and protected completion commit together in finish. Saved
managed topology revision is checked; existing targeted preserved descriptor is
removed atomically for an old named BDM. New unnamed offloaded reservations do
not invent a topology descriptor. Managed no-domain tests remain outstanding.

GREEN28 covers modern attach/detach, completion reply loss, legacy exact connector/
attachment plus delete-on-termination, and termination reply loss stopping later
mutations. GREEN29 exercises actual installed Cinder HTTP stack for volume delete:
202 success,500/504/read-timeout/404 each exactly one send, no silent absence.
Offloaded native helper scopes are created only from the winning fresh dispatch;
they retain accounting/poison state across their exact remote sequence.

Still open: legacy hosted attach entry contract (current public attach always
creates modern3.44 attachment; legacy helper applies to preexisting null-ID BDM),
legacy hosted detach and offloaded legacy attach qualification, live event tests,
managed offloaded cases/atomic rollback/stale guards, direct managed bypass,
selected existing regressions, fingerprint/style/self-review. Full swap/PUT and
snapshot checkpoints remain unimplemented. No checkpoint commit or package
completion/native runtime claim.


## Live, direct guards, and legacy admission progress

Bounded runner `.venv/bin/python validation/run-unit.py` with exact selectors below; timeout60s except live-detach30s.

| Log | Exact selectors | Result |
| --- | --- | --- |
| `task-5a2s-connection-proofs.log` | `nova.tests.unit.privsep.test_storage_probe.ConnectionProbeTest.test_absence_requires_complete_readable_inventory`; `nova.tests.unit.privsep.test_storage_probe.ConnectionProbeTest.test_multipath_requires_exact_complete_slaves_and_active_target`; `nova.tests.unit.privsep.test_storage_probe.ConnectionProbeTest.test_named_mapping_absence_requires_readable_stable_inventory`; `nova.tests.unit.privsep.test_storage_probe.ConnectionProbeTest.test_selected_identity_and_all_paths_are_required_before_removal` | Ran 4 tests in 0.149s; FAILED (errors=1); exit1 |
| `task-5a2s-connection-proofs-fixed.log` | `nova.tests.unit.privsep.test_storage_probe.ConnectionProbeTest.test_absence_requires_complete_readable_inventory`; `nova.tests.unit.privsep.test_storage_probe.ConnectionProbeTest.test_multipath_requires_exact_complete_slaves_and_active_target`; `nova.tests.unit.privsep.test_storage_probe.ConnectionProbeTest.test_named_mapping_absence_requires_readable_stable_inventory`; `nova.tests.unit.privsep.test_storage_probe.ConnectionProbeTest.test_selected_identity_and_all_paths_are_required_before_removal` | Ran 4 tests in 0.152s; OK; exit0 |
| `task-5a2s-red30.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_hosted_legacy_detach_has_named_binding_and_exact_remote_identity`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_hosted_legacy_terminate_loss_prevents_detach_and_bdm_delete` | Ran 2 tests in 0.366s; FAILED (failures=2); exit1 |
| `task-5a2s-green30.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_hosted_legacy_detach_has_named_binding_and_exact_remote_identity`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_hosted_legacy_terminate_loss_prevents_detach_and_bdm_delete` | Ran 2 tests in 0.365s; OK; exit0 |
| `task-5a2s-red31.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_untracked_managed_helper_save_cannot_bypass_local_receipt`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_untracked_managed_api_detach_refuses_before_cinder`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_untracked_managed_libvirt_detach_refuses_before_domain_call` | Ran 3 tests in 0.424s; FAILED (failures=3); exit1 |
| `task-5a2s-green31.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_untracked_managed_helper_save_cannot_bypass_local_receipt`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_untracked_managed_api_detach_refuses_before_cinder`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_untracked_managed_libvirt_detach_refuses_before_domain_call`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_unscoped_actual_helper_save_remains_legacy` | Ran 4 tests in 0.490s; OK; exit0 |
| `task-5a2s-red32.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_untracked_manager_attach_refusal_never_enters_old_cleanup` | Ran 1 test in 0.294s; FAILED (failures=1); exit1 |
| `task-5a2s-green32.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_untracked_manager_attach_refusal_never_enters_old_cleanup` | Ran 1 test in 0.285s; OK; exit0 |
| `task-5a2s-installed-decorators.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_disconnect_finishes_only_after_exact_device_removal`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_disconnect_loss_has_no_cinder_or_cleanup`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_empty_discovery_cannot_settle_detach`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_fc_disconnect_preserves_complete_native_success`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_fc_disconnect_loss_retains_bdm`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_fc_empty_paths_do_not_prove_detach`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_close_preserves_successful_detach`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_wrong_device_close_never_settles` | Ran 8 tests in 1.266s; OK; exit0 |
| `task-5a2s-existing-guards.log` | `nova.tests.unit.virt.test_block_device.TestDriverBlockDevice.test_volume_attach`; `nova.tests.unit.virt.test_block_device.TestDriverBlockDevice.test_volume_attach_ro`; `nova.tests.unit.virt.test_block_device.TestDriverBlockDeviceNewFlow.test_volume_attach`; `nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_attach_volume_with_vir_domain_affect_live_flag`; `nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_detach_volume_with_vir_domain_affect_live_flag_legacy`; `nova.tests.unit.compute.test_compute.ComputeVolumeTestCase.test_attach_volume_serial`; `nova.tests.unit.compute.test_compute.ComputeVolumeTestCase.test_detach_volume_bdm_destroyed` | Ran 7 tests in 0.669s; FAILED (errors=4); exit1 |
| `task-5a2s-existing-guards-fixed.log` | `nova.tests.unit.virt.test_block_device.TestDriverBlockDevice.test_volume_attach`; `nova.tests.unit.virt.test_block_device.TestDriverBlockDevice.test_volume_attach_ro`; `nova.tests.unit.virt.test_block_device.TestDriverBlockDeviceNewFlow.test_volume_attach`; `nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_attach_volume_with_vir_domain_affect_live_flag`; `nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_detach_volume_with_vir_domain_affect_live_flag_legacy`; `nova.tests.unit.compute.test_compute.ComputeVolumeTestCase.test_attach_volume_serial`; `nova.tests.unit.compute.test_compute.ComputeVolumeTestCase.test_detach_volume_bdm_destroyed` | Ran 7 tests in 0.675s; OK; exit0 |
| `task-5a2s-live-detach.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_live_detach_waits_for_matching_event_and_both_scope_removals`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_live_detach_event_timeout_does_not_retry_or_disconnect`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_live_detach_failed_event_does_not_retry_or_disconnect` | Ran 3 tests in 0.536s; FAILED (errors=3); exit1 |
| `task-5a2s-live-detach-fixed.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_live_detach_waits_for_matching_event_and_both_scope_removals`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_live_detach_event_timeout_does_not_retry_or_disconnect`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_live_detach_failed_event_does_not_retry_or_disconnect` | Ran 3 tests in 1.772s; OK; exit0 |
| `task-5a2s-red33.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_private_connector_contract_drift_refuses_before_reservation` | Ran 1 test in 0.241s; FAILED (failures=1); exit1 |
| `task-5a2s-green33.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_private_connector_contract_drift_refuses_before_reservation`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_actual_api_lost_reserve_reply_retains_bdm_and_admission`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_storage_old_conductor_refuses_before_reservation` | Ran 3 tests in 0.320s; OK; exit0 |
| `task-5a2s-red34.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_legacy_attach_keeps_preexisting_binding_and_readonly_success`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_legacy_attach_remote_loss_never_compensates_or_replays`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_legacy_attach_native_loss_never_compensates_or_saves_ci` | Ran 3 tests in 0.340s; FAILED (errors=3); exit1 |
| `task-5a2s-green34.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_legacy_attach_keeps_preexisting_binding_and_readonly_success`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_legacy_attach_remote_loss_never_compensates_or_replays`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_legacy_attach_native_loss_never_compensates_or_saves_ci` | Ran 3 tests in 0.446s; OK; exit0 |
| `task-5a2s-red35.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_legacy_attach_has_fixed_no_domain_result`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_legacy_attach_loss_retains_existing_bdm` | Ran 2 tests in 0.291s; FAILED (errors=2); exit1 |
| `task-5a2s-green35.log` | `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_legacy_attach_has_fixed_no_domain_result`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_legacy_attach_loss_retains_existing_bdm`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_modern_detach_removes_only_after_known_delete`; `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_legacy_attach_keeps_preexisting_binding_and_readonly_success` | Ran 4 tests in 0.519s; OK; exit0 |

Progress suite `task-5a2s-checkpoint1-progress.log` exact arguments:
`nova.tests.unit.compute.test_device_mutation_v2`
`nova.tests.unit.virt.libvirt.test_device_mutation`
`nova.tests.unit.privsep.test_storage_probe`
`nova.tests.unit.volume.test_cinder.LunCinderApiTestCase`:
120 tests /10.692s /OK /exit0,60s bound, before the later guards/legacy changes.

Connection proof fixture initially used macOS-incompatible signed makedev for
major253; changed synthetic DM fixture to representable major7. Production code
unchanged. Direct crypt-name absence and exact complete multipath slave-set /
active DM target now covered. No raw mapping keys/tables emitted.

Important self-review correction: the temporary disconnect implementation used
inspect.unwrap despite preparation forbidding decorator unwrapping. Removed it.
Final owned disconnect retains installed trace/synchronization/encrypted-result
decorators. It translates the custom-link path in an invocation-owned CI copy,
disables only that copy's decorator unlink branch, and performs exact absence
plus strict custom-link unlink from the final iSCSI cleanup / FC removal seam
inside the installed lock. Eight actual-body cases passed after this correction.

Untracked managed API, DriverVolumeBlockDevice attach/detach/save and libvirt
attach/detach reject before storage effects. Manager reserve/public attach and
internal attach/detach/metadata boundaries reject too. RED32 caught a lower-level
refusal entering the OLD manager cleanup; public/manager guards now precede that
catch, leaving BDM/Cinder intact. Unmanaged old helper behavior still passes.
This lookup does not admit an old unmanaged call: first-LUN activation still
requires final public routing/host fencing. Arbitrary direct ORM writes and
other lifecycle paths remain explicit closure concerns, not protected by this
read-only API/helper guard.

Selected seven existing block-device/libvirt/manager tests initially had three
missing unmanaged topology lookup fixtures and one real regression: unscoped
libvirt attach unnecessarily lazy-loaded device_metadata. Fixed the real read
regression (preimage only for scoped path), modeled the new read-only boundary in
the existing NoDB block-device fixture; all seven passed. Existing libvirt test
fixture already models no topology. Live tests initially tried invalid timeout0;
changed fixture to valid timeout1. Actual Guest + AsyncDeviceEventsHandler tests
then passed: config+live success with matching event, timeout/failure no repeat,
no connector/Cinder mutation, BDM retained.

RED33: private connector signature drift had not been checked before admission.
Preflight now checks selected iSCSI/FC factory mapping, bounded private signatures
including disconnect seams/SCSI/encryptor, and configured default iSCSI iface,
then explicit OVO/transport storage contract; old receiver refusal retained.

New `volume_attach_legacy` v1 seals a preexisting exact null-attachment BDM. Its
only remote phase is `compute_volume_attach_legacy`; internal API producer
`_attach_legacy_volume` admits fresh before initialize/native/save/attach, then
handoff→receiver uses same UUID lock and immutable-grant receipt chain. No modern
ID is forged and no existing attach1/2 row is reinterpreted. Result verifier is
explicit `disk_attach_legacy`, nullable attachment validated only there. Existing
purpose-specific CI/metadata writers accept the separately checked fixed legacy
phase; existing modern contracts stay intact. Actual helper preserves readonly
success. Both native reply loss and remote attach reply loss stop its historical
rollback detach/terminate and finally save. `volume_attach_legacy_offloaded` v1
uses `offloaded_legacy_attach`, exact existing null-host/name/attachment binding,
known Cinder attach_once and explicit no-domain result. Public legacy routing
remains a final5a2 wire obligation; no old-RPC fallback exists.

Checkpoint1 still open: managed hosted/offloaded removal and atomic rollback/
stale negatives, independent unmanaged completion, stronger exact contract
validation, selected regression expansion, style/AST/object fingerprint,
self-review and commit. Swap/PUT and snapshots remain full-package checkpoints2/3.

## Checkpoint1 binding, atomicity and contract evidence

Same bounded supervisor as above; literal selector lists and observed outcomes:

* `task-5a2s-detach-atomic.log`: `Ran 3 tests in 0.501s /  / OK`.
  * `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_managed_detach_commits_exact_topology_removal`
  * `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_detach_local_receipt_and_bdm_delete_roll_back_together`
  * `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_detach_finish_topology_and_closure_roll_back_together`
* `task-5a2s-red36.log`: `Ran 2 tests in 0.342s /  / FAILED (failures=2)`.
  * `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_same_bdm_second_unmanaged_detach_refuses_before_cinder`
  * `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_bdm_drift_after_dispatch_refuses_before_native_helper`
* `task-5a2s-green36.log`: `Ran 2 tests in 0.363s /  / OK`.
  * `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_same_bdm_second_unmanaged_detach_refuses_before_cinder`
  * `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_bdm_drift_after_dispatch_refuses_before_native_helper`
* `task-5a2s-checkpoint1-contracts.log`: `Ran 2 tests in 0.382s /  / FAILED (failures=1)`.
  * `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_independent_unmanaged_tokens_capture_after_preceding_completion`
  * `nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions`
* `task-5a2s-red37.log`: `Ran 2 tests in 0.135s /  / FAILED (failures=2)`.
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_storage_detach_seal_rejects_malformed_removal_proof`
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_unknown_truthy_access_mode_cannot_verify_a_disk`
* `task-5a2s-green37.log`: `Ran 17 tests in 0.593s /  / OK`.
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_attach_cannot_change_unrelated_source_or_interface_policy`
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_cdrom_readonly_and_exact_source_required`
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_detach_requires_seen_exact_target_and_preserves_every_other_field`
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_interface_identity_binds_exact_port_and_mac`
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_managed_lun_and_usb_controller_drift_reject`
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_running_and_stopped_add_exact_disk`
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_saved_topology_drift_and_managed_lun_preservation`
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_storage_detach_seal_rejects_malformed_removal_proof`
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_unknown_truthy_access_mode_cannot_verify_a_disk`
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_unmanaged_unrelated_frontend_has_no_managed_layout_policy`
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_unrelated_drift_scope_machine_and_collisions_reject`
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_usb_endpoint_drift_and_collision_reject`
  * `nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_usb_endpoint_roundtrip_and_nested_disk_delta`
  * `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_managed_detach_commits_exact_topology_removal`
  * `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_unmanaged_detach_preserves_unrelated_opaque_frontend`
  * `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_legacy_attach_keeps_preexisting_binding_and_readonly_success`
  * `nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions`
* `task-5a2s-offloaded-atomic.log`: `Ran 2 tests in 0.356s /  / OK`.
  * `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_managed_offloaded_detach_removes_saved_target_without_domain`
  * `nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_offloaded_finish_rolls_back_bdm_topology_and_closure`

RED36 caught two actual gaps: a second existing-BDM request for the same volume could be admitted on an unmanaged guest, and BDM drift after the winning dispatch could reach native/Cinder before the local writer rejected it. Existing-binding request admission now rejects the same-volume overlap while retaining different unmanaged volume tokens; helpers reload the exact BDM after dispatch before entry. GREEN36 passed both negatives. Two actual independent API→receiver attaches also completed, with the second baseline captured after the first completion under the shared UUID lock.

Managed hosted detach local receipt+BDM rollback and final topology+closure rollback passed. Offloaded managed saved-target removal and atomic BDM+topology+closure rollback passed without inventing domain observations. Existing local writer exact-wire replay test remains in the selected suite.

RED37 caught permissive new detach baseline/proof types and unknown truthy access mode. New storage seals validate version type, scope hashes, binding/CI hash, removal descriptor and readonly type. Effective access-mode validation matches the existing driver ro/rw contract. A valid proof control was added so malformed-proof refusals cannot accidentally pass because of an unrelated fixture mismatch. OVO fingerprint RED observed `1.2-6b7a1f06173971feea55864ffee20fe9`; the updated fingerprint passed GREEN37.

Cached autopep8 (no dependency installation) and bounded token-based line wrapping were used on changed Python files; AST dumps before/after each mechanical pass were identical. Initial style logs record only line-length/spacing and one unused import, then progressive formatting. Final style/test result will follow. The report remains IN PROGRESS; swap/PUT and snapshot checkpoints have not yet begun.

## Checkpoint1 validation and self-review

`task-5a2s-checkpoint1-focused.log`: 148 tests /13.803s, one failure in the new independent-token fixture because its final assertion selected an unordered BDM. Both actual tokens had succeeded. The assertion now selects by exact volume+instance identity.

`task-5a2s-encrypted-unlink.log`: two installed encrypted custom-link disconnect cases passed /0.616s. Exact path translation succeeds; unlink reply loss after known device removal stops Cinder deletion and retains the BDM.

`task-5a2s-checkpoint1-final.log`: **157 tests /14.493s /OK /exit0**,60s subprocess bound. Exact full command is the log's `COMMAND` first line, reproduced below. This includes the affected conductor/storage descriptor/privsep/Cinder classes, object fingerprint and seven selected existing actual block-device/libvirt/compute regressions. It is not the full Nova suite or native runtime qualification.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2', 'nova.tests.unit.virt.libvirt.test_device_mutation', 'nova.tests.unit.privsep.test_storage_probe', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase', 'nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions', 'nova.tests.unit.virt.test_block_device.TestDriverBlockDevice.test_volume_attach', 'nova.tests.unit.virt.test_block_device.TestDriverBlockDevice.test_volume_attach_ro', 'nova.tests.unit.virt.test_block_device.TestDriverBlockDeviceNewFlow.test_volume_attach', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_attach_volume_with_vir_domain_affect_live_flag', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_detach_volume_with_vir_domain_affect_live_flag_legacy', 'nova.tests.unit.compute.test_compute.ComputeVolumeTestCase.test_attach_volume_serial', 'nova.tests.unit.compute.test_compute.ComputeVolumeTestCase.test_detach_volume_bdm_destroyed']
```

Final cached flake8 E/F/W check (`task-5a2s-style-final.log`) passed exit0 over22 changed/new Python files, with the common accepted ignore list E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731. AST parse all22 passed; `git diff --check` passed exit0. Style command uses the same cached flake8 PYTHONPATH documented in common5a2i report, no installs.

Self-review examined actual API/helper/driver catches and finally blocks, immutable grant/local receipt linkage, DB atomicity and post-dispatch freshness, exact removal before close/disconnect/Cinder, installed decorators and owned helper state. No public selector or RPC/service advertisement was enabled. Full package still requires swap/PUT and snapshot checkpoints and independent review.

Mandatory LUN handoff remains: `nova/virt/libvirt/lun_hotplug.py:NativeAdapter.execute_connection` still reaches its cached legacy driver after before_send. Final5a2 must pass a **fresh retained native scope from the winning LUN dispatch** into the qualified connector adapter with native_call/check_native/worker/mark_incomplete and exact removal authority. Do not invent an ordinary BDM token, replay a saved DISPATCHED row, or construct a scope from saved receipts. Count installed connect/disconnect failure/cleanup attempts through that actual LUN path before claiming native single-attempt closure. Current package tests do not establish this downstream consumer.

Other remaining closure limits: actual advertised wire serialization/version fences and transport routing; direct ORM and lifecycle bypass coverage; host rollout/fencing before first-LUN activation; target Linux binary/sysfs/DM/cryptsetup+storage protocol runtime qualification. Selected source-tested dependency tuple remains os-brick6.11.1/keystoneauth1 5.10.0/oslo.concurrency7.1.0/python-cinderclient9.7.0. This checkpoint does not establish universal storage backend support. No native storage, dependency, cloud or power changes occurred.

## Checkpoint2 in progress — PUT and swap preparation

Checkpoint1 committed as `7ab8ab0`. Checkpoint2 is not complete. Public selector remains unset. New fixed volume_attributes and volume_swap records use explicit support contract2/OVO1.3, without changing existing flow1/2 records. The controller shares its existing immutable-attribute validation; combined >=2.85 PUT retains one token before attributes-first local save and through Cinder prepare/final cast.

`task-5a2s-red38.log`: Ran 2 tests in 0.255s /  / FAILED (failures=2).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap']
```

`task-5a2s-red38b.log`: Ran 2 tests in 0.275s /  / FAILED (failures=2).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap']
```

`task-5a2s-green38.log`: Ran 2 tests in 0.304s /  / FAILED (errors=2).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap']
```

`task-5a2s-green38b.log`: Ran 2 tests in 0.306s /  / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap']
```

`task-5a2s-red39.log`: Ran 1 test in 0.244s /  / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_put_keeps_one_token_from_attributes_through_cast']
```

`task-5a2s-red39b.log`: Ran 1 test in 0.289s /  / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_put_keeps_one_token_from_attributes_through_cast']
```

`task-5a2s-green39.log`: Ran 3 tests in 0.365s /  / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap']
```

`task-5a2s-green39b.log`: Ran 3 tests in 0.371s /  / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap']
```

RED38 first exposed a fixture wire requirement (DISABLE_DB_ACCESS); corrected to the established checked conductor peer. RED38b then proved old attribute save had no token/receipt and lost-local-reply hook was never reached. GREEN38 reached the new writer but the fixture used nonexistent BDM.refresh; exact volume+instance reload corrected it, GREEN38b passed2. RED39 initially passed body positionally despite actual validation decorator requiring keyword; corrected RED39b demonstrated the attribute token already closed before swap, leaving zero open receipts. GREEN39 kept one token but test instance lacked launched_at required by unchanged API state decorator; proper launched instance fixture passed GREEN39b3. No decorator/admission mock bypass was used.

Native swap/atomic bdm_swapped and snapshot checkpoints remain outstanding; fingerprint/style and broader affected regression checks will follow after the new methods stabilize.

## Checkpoint2 native swap progress

`task-5a2s-red40.log`: Ran 1 test in 0.135s /  / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_swap_source_only_keeps_exact_target_and_unrelated_frontend']
```

`task-5a2s-green40.log`: Ran 1 test in 0.133s /  / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_swap_source_only_keeps_exact_target_and_unrelated_frontend']
```

`task-5a2s-red41.log`: Ran 1 test in 0.282s /  / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_actual_swap_helper_rebinds_bdm_from_known_migration_result']
```

`task-5a2s-green41.log`: Ran 1 test in 0.326s /  / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_actual_swap_helper_rebinds_bdm_from_known_migration_result']
```

`task-5a2s-green41b.log`: Ran 1 test in 0.319s /  / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_actual_swap_helper_rebinds_bdm_from_known_migration_result']
```

`task-5a2s-red42.log`: Ran 2 tests in 0.387s /  / FAILED (failures=1, errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_swap_native_loss_has_no_finally_callback_or_local_rebind', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_swap_complete_loss_stops_delete_old_migration_and_save']
```

`task-5a2s-green42.log`: Ran 6 tests in 0.669s /  / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap']
```

`task-5a2s-red43.log`: Ran 2 tests in 0.650s /  / FAILED (errors=2).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_copy_pivot_redefine_and_exact_finish', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_copy_loss_cannot_redefine_or_disconnect']
```

`task-5a2s-red43b.log`: Ran 2 tests in 0.619s /  / FAILED (errors=2).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_copy_pivot_redefine_and_exact_finish', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_copy_loss_cannot_redefine_or_disconnect']
```

`task-5a2s-red44.log`: Ran 2 tests in 0.621s /  / FAILED (failures=2).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_missing_copy_job_is_not_completion', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_existing_job_refuses_before_new_connection']
```

`task-5a2s-green43-44.log`: Ran 4 tests in 0.938s /  / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_copy_pivot_redefine_and_exact_finish', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_copy_loss_cannot_redefine_or_disconnect', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_missing_copy_job_is_not_completion', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_existing_job_refuses_before_new_connection']
```

`task-5a2s-green43-44b.log`: Ran 12 tests in 1.530s /  / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap']
```

`task-5a2s-red45.log`: Ran 3 tests in 0.274s /  / FAILED (errors=3).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_native_luks_swap_refuses_before_combined_attribute_save', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_preserves_bodies_and_selected_attachment', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_http_loss_has_one_send_and_no_cleanup']
```

`task-5a2s-green45.log`: Ran 3 tests in 0.273s /  / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_native_luks_swap_refuses_before_combined_attribute_save', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_preserves_bodies_and_selected_attachment', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_http_loss_has_one_send_and_no_cleanup']
```

Pure exact source-replacement proof preserves complete source-free XML per scope, target descriptor/address/alias, all unrelated frontend. No invented remove/add delta for source-only swap. Actual manager migration success normalizes serial/volume_id/data.volume_id and records bdm_swapped in the same immutable grant. First GREEN41 exposed real OVO no_device=None coercion to False; writer now preserves that actual existing behavior.

RED42 proved the old manager finally attempted migration(error=True) after native loss and overwrote the original complete error. Scoped failure now marks incomplete before legacy compensations; the success completion path stays available. RED43 first hit a fixture constant (Nova defines block job COPY locally), corrected RED43b exercised real Guest/block-copy helper and missing proof/finally redefinition. RED44 demonstrated actual unowned abort and treating missing copy job as completion. Scoped native code now refuses existing jobs before new connection, requires known copy job+mirror-ready exact source, confirms synchronous pivot leaves no job, restores configuration only on the known-success path, verifies both scopes before old disconnect. Missing-job exception remains wrapped by existing VolumeRebaseFailed semantics; corrected assertion in GREEN43-44b. Twelve tests passed including actual copy/pivot/redefine positives and native reply-loss counts; transport connection boundaries are peers in these copy-specific tests, installed connector bodies are independently exercised in checkpoint1.

RED45 caught missing legacy reserve/migration single-attempt wrappers and pre-effect native-LUKS swap preflight. Actual installed Cinder HTTP bodies and 500/504/ReadTimeout counts pass after additions. Native-LUKSv1 swap now refuses before combined attribute save/admission; provider selection accepts only the already-qualified front-end LUKS2 branch for encrypted swap. Remaining checkpoint2 work: legacy/simple/migration/resize/CD-ROM/readonly and old-receiver qualification, managed source replacement/atomic writer replay+rollback/stale negatives, direct guard/error mapping, selected old regressions and final style/fingerprint/self-review. Snapshot checkpoint3 still not started.


### Checkpoint2 qualification continuation

`task-5a2s-swap-branches.log`: Ran 4 tests in 0.924s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_legacy_swap_preserves_old_attachment_mode_and_migration_id', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_simple_swap_uses_new_id_without_migration_callback', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_resize_preserves_new_size_and_source_only_shape', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_swap_writer_exact_wire_replay_is_one_commit']
```

`task-5a2s-swap-atomic.log`: Ran 5 tests in 0.975s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_managed_swap_preserves_descriptors_and_advances_revision', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_readonly_swap_preserves_exact_native_mode', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_cdrom_swap_preserves_readonly_frontend', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_swap_bdm_and_receipt_roll_back_together', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_swap_finish_revision_and_closure_roll_back_together']
```

`task-5a2s-red46.log`: Ran 2 tests in 0.304s / FAILED (errors=2).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_put_old_receiver_is_bad_request_before_attributes', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_put_admission_refusal_remains_http_conflict']
```

`task-5a2s-green46.log`: Ran 2 tests in 0.305s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_put_old_receiver_is_bad_request_before_attributes', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_put_admission_refusal_remains_http_conflict']
```

`task-5a2s-swap-regressions.log`: Ran 12 tests in 0.474s / FAILED (failures=1, errors=4).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_swap', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_swap_only_old_microversion', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_volume_api_usage', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_new_attachment_id_cinder_migrate_true', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_new_attachment_id_cinder_migrate_false', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_compute_driver_exception', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_swap_volume_volume_api_usage', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_swap_volume_volume_api_usage_new_attach_flow', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_copy', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_copy_failure']
```

`task-5a2s-red47.log`: Ran 2 tests in 0.296s / FAILED (errors=2).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_swap_target_cannot_overlap_an_existing_unmanaged_attachment', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_untracked_private_swap_helpers_refuse_managed_before_effect']
```

`task-5a2s-red47b.log`: Ran 2 tests in 0.293s / FAILED (failures=1, errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_swap_target_cannot_overlap_an_existing_unmanaged_attachment', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_untracked_private_swap_helpers_refuse_managed_before_effect']
```

`task-5a2s-green47.log`: Ran 26 tests in 2.754s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap']
```

`task-5a2s-swap-regressions2.log`: Ran 46 tests in 3.304s / FAILED (errors=7).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_swap', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_swap_only_old_microversion', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_volume_api_usage', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_new_attachment_id_cinder_migrate_true', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_new_attachment_id_cinder_migrate_false', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_compute_driver_exception', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_swap_volume_volume_api_usage', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_swap_volume_volume_api_usage_new_attach_flow', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_copy', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_copy_failure', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_multiattach', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_multiattach_no_driver_support', 'nova.tests.unit.compute.test_storage_swap', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_preserves_bodies_and_selected_attachment', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_http_loss_has_one_send_and_no_cleanup']
```

`task-5a2s-swap-regressions3.log`: Ran 46 tests in 3.347s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_swap', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_swap_only_old_microversion', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_volume_api_usage', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_new_attachment_id_cinder_migrate_true', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_new_attachment_id_cinder_migrate_false', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_compute_driver_exception', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_swap_volume_volume_api_usage', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_swap_volume_volume_api_usage_new_attach_flow', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_copy', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_copy_failure', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_multiattach', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_multiattach_no_driver_support', 'nova.tests.unit.compute.test_storage_swap', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_preserves_bodies_and_selected_attachment', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_http_loss_has_one_send_and_no_cleanup']
```

RED46 established that the new selected unsupported/conflict exceptions otherwise became HTTP500; controller maps them to the existing HTTP400/409 families. Branch and atomic tests preserve legacy/migration/simple swap, resize, readonly/CD-ROM, exact writer wire replay, unchanged managed descriptors, and rollback of BDM/receipt and topology/closure. RED47 initially had invalid CI/topology fixtures; corrected RED47b demonstrated missing candidate-volume exclusion and untracked private-helper effect. Admission now excludes overlap on either old or candidate volume while preserving distinct unmanaged volumes. Direct API legacy, manager swap and initialize helpers reject managed topology before effect. The old initialize helper receives instance identity explicitly from its real manager caller; direct calls must supply a BDM identity.

Regression1: 12 tests, fingerprint changed as expected to InstanceDeviceMutation1.3-3acd3944ffe7380428c0a0631947d0d8; four existing NoDB manager fixtures lacked the new read-only topology observation. Regression2: 46 tests, six fixture errors from missing exception resource_id plus one missing lock_path; corrected only those fixtures. Regression3: 46 passed, including actual old conductor1.2 refusal before attribute/admission, stale host/BDM refusal, stale revision rejection by the new writer, existing old happy/error paths and installed Cinder one-send bodies. New source/tests use cached formatting tools only; no dependency installation. Snapshots remain outstanding.

### Checkpoint2 commit evidence

`task-5a2s-checkpoint2.log`: Ran 67 tests in 3.681s / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_swap', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_swap_only_old_microversion', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_volume_api_usage', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_new_attachment_id_cinder_migrate_true', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_new_attachment_id_cinder_migrate_false', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_compute_driver_exception', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_swap_volume_volume_api_usage', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_swap_volume_volume_api_usage_new_attach_flow', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_copy', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_copy_failure', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_multiattach', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_multiattach_no_driver_support', 'nova.tests.unit.compute.test_storage_swap', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_preserves_bodies_and_selected_attachment', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_http_loss_has_one_send_and_no_cleanup', 'nova.tests.unit.virt.libvirt.test_device_mutation', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_native_luks_blocked', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_disconnect_new_volume_on_copy_error', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_disconnect_new_volume_on_pivot_error', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_with_changed_attachment_id', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_with_changed_serverId', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_with_changed_device', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_with_changed_tag']
```

`task-5a2s-checkpoint2-final.log`: Ran 67 tests in 3.721s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_swap', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_swap_only_old_microversion', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_volume_api_usage', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_new_attachment_id_cinder_migrate_true', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_new_attachment_id_cinder_migrate_false', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_compute_driver_exception', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_swap_volume_volume_api_usage', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_swap_volume_volume_api_usage_new_attach_flow', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_copy', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_copy_failure', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_multiattach', 'nova.tests.unit.compute.test_compute_mgr.ComputeManagerUnitTestCase.test_swap_volume_with_multiattach_no_driver_support', 'nova.tests.unit.compute.test_storage_swap', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_preserves_bodies_and_selected_attachment', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_ordinary_once_http_loss_has_one_send_and_no_cleanup', 'nova.tests.unit.virt.libvirt.test_device_mutation', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_native_luks_blocked', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_disconnect_new_volume_on_copy_error', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_swap_volume_disconnect_new_volume_on_pivot_error', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_with_changed_attachment_id', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_with_changed_serverId', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_with_changed_device', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_with_changed_tag']
```

`task-5a2s-checkpoint2-admission.log`: Ran 5 tests in 0.622s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.db.main.test_device_mutation.DeviceMutationTest.test_admission_both_orders_and_unmanaged_independence', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_same_bdm_second_unmanaged_detach_refuses_before_cinder', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_independent_unmanaged_tokens_capture_after_preceding_completion', 'nova.tests.unit.objects.test_device_mutation']
```

First 67-test run exposed one legacy test passing instance=None to native-LUKS swap rejection. Fixture now supplies a real fake Instance; production guard unchanged. Final checkpoint2: 67 passed in3.721s; targeted changed admission plus both OVO serialization paths:5 passed in0.622s. Final style log task-5a2s-style2-final2.log records E/F/W exit0 and AST21; git diff --check exit0. Formatting used cached black with string normalization disabled on the three new files, then only W503 correction, after the earlier AST-identical wrapping pass. No dependency edits.

Self-review: new contracts carry exact preimages, prepare identities and migration branch, source-only proof, purpose-specific bdm_swapped receipt and atomic topology revision/closure. New support version2 requires OVO1.3; old conductor and receiver refuse before attributes. This is the second serial implementation checkpoint, not full package acceptance. Actual native device/cryptsetup/libvirt/Cinder protocol integration and wire71/6.7 routing remain unverified/disabled. Snapshot checkpoint3 is next; full review includes checkpoint1+2+3 from e813a940.

### Checkpoint3 in progress: snapshots and unmanaged interleaving

Checkpoint2 committed as5e7a182. Snapshot request/proof/writer work below is uncommitted; full package not complete.

`task-5a2s-red48.log`: Ran 1 test in 0.274s / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_create_uses_one_exact_token_before_final_cast']
```

`task-5a2s-red48b.log`: Ran 1 test in 0.255s / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_create_uses_one_exact_token_before_final_cast']
```

`task-5a2s-green48.log`: Ran 1 test in 0.269s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot']
```

`task-5a2s-red49.log`: Ran 2 tests in 0.554s / FAILED (errors=2).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_snapshot_backing_proof_preserves_complete_unrelated_frontend', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_actual_snapshot_create_callback_terminal_refresh_and_finish']
```

`task-5a2s-green49.log`: Ran 3 tests in 0.579s / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot']
```

`task-5a2s-green49b.log`: Ran 3 tests in 0.605s / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot']
```

`task-5a2s-green49c.log`: Ran 3 tests in 0.605s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot']
```

`task-5a2s-red50.log`: Ran 3 tests in 0.617s / FAILED (errors=2).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_create_native_loss_never_sends_error_or_completion_callback', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_create_callback_loss_cannot_poll_refresh_or_complete', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_snapshot_callback_once_preserves_body_and_has_one_loss_send']
```

`task-5a2s-green50.log`: Ran 6 tests in 0.917s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_snapshot_callback_once_preserves_body_and_has_one_loss_send']
```

RED48 first had missing launched_at; corrected RED48b reached absent token routing. GREEN48 establishes actual API admission and typed final cast for volume_snapshot_create. RED49 missing native backing verifier/receiver; GREEN49 first exposed fixture native ID(), GREEN49b exposed premature local-chain validation before first writer (delegation moved after unchanged common empty-chain check). GREEN49c: actual create helper, exact backing change, strict callback, available100%, actual DriverBDM refresh and same-grant snapshot_connection_refreshed receipt/finish. RED50 exposed native exception overwritten by attempted scoped error callback and missing installed Cinder callback once method. GREEN50 six tests pass; native loss sends no callback, lost callback sends no terminal reads/refresh, installed HTTP callback preserves90% body with one request on500/504/read-timeout.

Root identified cross-package unmanaged NIC concurrency: full remaining-domain hashes currently cause false storage poisoning if an independently admitted NIC changes. Pending correction must explicitly version unmanaged proof shape, preserve historical full-domain hash semantics, and bind only domain identity plus affected disk frontend/source/address/readonly. Managed full preserved-layout proof stays strict. This affects ordinary before/add/detach/swap and new snapshot verifiers; real receiver interleaving and target-drift tests remain required.

Snapshot delete block-job tests RED51 active: require matching completion event on retained exact target/job after registered observation, not disappeared job or cursor inference. Normal no-agent preflight fallback remains eligible; no second snapshot send after ambiguous native failure. Stopped qemu-img pull, commit/offline refusal, strict terminal/busy/404 rules, local writer replay/rollback/stale negatives, all managed direct guards and final protocol/wire qualification remain in progress.

### Snapshot/native and unmanaged proof evidence continuation

`task-5a2s-red51.log`: Ran 2 tests in 0.594s / FAILED (failures=1, errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_actual_snapshot_delete_waits_for_job_and_exact_absence', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_missing_delete_job_without_completion_event_is_not_success']
```

`task-5a2s-green51.log`: Ran 7 tests in 0.956s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot']
```

`task-5a2s-red52.log`: Ran 1 test in 0.141s / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_unmanaged_disk_proofs_admit_independent_nic_change']
```

`task-5a2s-green52.log`: Ran 1 test in 0.145s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_unmanaged_disk_proofs_admit_independent_nic_change']
```

`task-5a2s-green52-receivers.log`: Ran 26 tests in 1.628s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_unmanaged_attach_allows_independent_nic_native_peer', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_unmanaged_real_detach_allows_independent_nic_native_peer', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_unmanaged_real_swap_allows_independent_nic_native_peer', 'nova.tests.unit.compute.test_storage_snapshot', 'nova.tests.unit.virt.libvirt.test_device_mutation']
```

`task-5a2s-red53.log`: Ran 1 test in 0.142s / FAILED (failures=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_unmanaged_detach_cannot_mistake_renamed_target_for_removal']
```

`task-5a2s-red54.log`: Ran 2 tests in 0.303s / FAILED (errors=2).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_public_create_preserves_optional_response_id', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_public_delete_binds_actual_controller_volume_id']
```

`task-5a2s-green53-54.log`: Ran 11 tests in 1.218s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot', 'nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest.test_unmanaged_detach_cannot_mistake_renamed_target_for_removal']
```

`task-5a2s-red55.log`: Ran 3 tests in 0.644s / FAILED (failures=1, errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_stopped_snapshot_delete_uses_one_known_qemu_img_rebase', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_live_intermediate_snapshot_delete_keeps_commit_wait', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_legacy_snapshot_refresh_initializes_once_and_saves_receipt']
```

`task-5a2s-green55.log`: Ran 13 tests in 1.456s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot']
```

`task-5a2s-red56.log`: Ran 1 test in 0.314s / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_untracked_managed_snapshot_helpers_refuse_before_effect']
```

`task-5a2s-green56.log`: Ran 14 tests in 1.514s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot']
```

`task-5a2s-red57.log`: Ran 23 tests in 2.304s / FAILED (errors=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot']
```

`task-5a2s-red58.log`: Ran 1 test in 0.573s / FAILED (failures=1).

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_snapshot_identity_mismatch_refuses_before_native_and_callback']
```

`task-5a2s-green57-58.log`: Ran 24 tests in 2.261s / OK.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot']
```

RED51/ GREEN51: delete uses actual Guest.blockRebase and an invocation-owned BLOCK_JOB_2 event subscription armed before its one launch. Only exact domain/target/type completion plus no remaining job and exact expected backing chain permits callback; missing job alone refuses. Native event callback uses a native mutex only, no OVO/RPC/log/green wait. Subscription deregistration is explicitly bookkeeping-only and may run after unknown; it never cancels/retries/repairs a block job. Lost registration reply can retain an unidentifiable subscription and admission; native host qualification remains required.

RED52/GREEN52 and26-test receiver group establish additive target_v1 unmanaged mode, unchanged old scope/source-free hashes and old-mode validation, separate domain/target/source-free hashes, actual storage attach/detach/swap/snapshot receiver successes with a concurrent NIC XML peer. Managed full-layout regressions stay strict. Two legitimate ordinary admissions exercise existing first-LUN exclusion; no fabricated NIC rows. Actual NIC producer/token/call-cast interleaving remains mandatory5a2n/final closure. RED53 caught renamed target mistaken for removal; target_v1 removal additionally excludes retained target alias/volume serial/source under another target.

RED54 actual assisted controller caught optional create id and delete_info.volume_id compatibility. Create id remains bound and returned; delete volume_id must match and its known backing inputs are normalized, preserving previously ignored non-effect fields. New conflict/unsupported exceptions map to this API existing400 family. RED55: stopped real qemu-img helper lacked explicit attempts1/raise_timeout; added invocation executor. Legacy fixture initially needed instance obj_reset_changes. GREEN55 covers stopped pull, live commit and legacy initialize_once refresh. RED56 actual untracked managed driver helper crossed effect boundary; public/private create/delete, callback with explicit instance, and refresh now guard before effects.

RED57 preserves original snapshot API any-hosted-vm-state allowance (including error with an actual running domain), while task/host/authority and observed scopes remain bound. Other new negatives already passed: quiesce ambiguous send has no fallback, delete job loss/wrong event/busy status, available without100%, refresh loss/finally suppression, old receiver and offline intermediate refusal. RED58 caught missing initial exact Cinder snapshot/volume/state preflight; now checked before native call and callback, then terminal status is separately required after known callback. GREEN57-58:24 tests passed. Remaining work: managed snapshot proof/finish, writer exact replay+rollback/stale/old-conductor cases, selected old regressions, final1.4 fingerprint/style/AST/self-review/report lead rewrite and checkpoint3 commit. No runtime/wire activation claim.

## Checkpoint3 additional receipts and metadata interleaving evidence

New unmanaged `target_v1` proofs now select explicit `disk_target_v1` metadata receipts. They CAS only the selected volume disk entry and preserve unrelated current entries. Historical full-metadata hashes retain their meaning; managed paths retain full metadata checks. Offloaded unmanaged detach has an explicit new metadata_mode in its sealed no-domain intent/result; historical and managed no-domain records retain strict full-metadata comparison. Actual tagged storage receiver tests use a clearly labelled independent NIC XML/metadata peer, not a NIC producer. Paired existing offloaded flow tests exercise two legitimate tagged-disk admissions and first-LUN exclusion while either remains open. Real NIC typed-writer/producer interleaving remains mandatory5a2n/final closure.

`task-5a2s-snapshot-receipts.log`: Ran 32 tests in 3.011s; OK

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot']
```

`task-5a2s-snapshot-qualification.log`: Ran 38 tests in 3.459s; OK

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_snapshot']
```

`task-5a2s-red59.log`: Ran 3 tests in 0.827s; FAILED (errors=2)

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_attach_preserves_concurrent_nic_xml_and_metadata', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_detach_preserves_concurrent_nic_xml_and_metadata', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_detach_rejects_same_disk_metadata_drift']
```

`task-5a2s-green59.log`: Ran 3 tests in 0.787s; FAILED (errors=1)

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_attach_preserves_concurrent_nic_xml_and_metadata', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_detach_preserves_concurrent_nic_xml_and_metadata', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_detach_rejects_same_disk_metadata_drift']
```

`task-5a2s-red60.log`: Ran 4 tests in 0.943s; FAILED (errors=1)

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_attach_preserves_concurrent_nic_xml_and_metadata', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_detach_preserves_concurrent_nic_xml_and_metadata', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_detach_rejects_same_disk_metadata_drift', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_independent_offloaded_tagged_detaches_merge_metadata']
```

`task-5a2s-green60.log`: Ran 4 tests in 0.894s; OK

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_attach_preserves_concurrent_nic_xml_and_metadata', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_detach_preserves_concurrent_nic_xml_and_metadata', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_detach_rejects_same_disk_metadata_drift', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_independent_offloaded_tagged_detaches_merge_metadata']
```

RED59: both new successful tagged attach/detach peers failed at whole-metadata comparisons; same-target drift refusal passed. GREEN59: detach correction passed; attach fixture needed the actual invocation from the owned factory (driver method has no scope keyword). RED60: the corrected three hosted cases passed; paired offloaded detaches reproduced the remaining whole-metadata finish conflict. GREEN60: all four passed.

## Final checkpoint3 verification and self-review

`task-5a2s-metadata-replay.log`: Ran 5 tests in 1.014s; OK

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_detach_replay_preserves_later_nic_metadata', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_attach_replay_preserves_later_nic_metadata', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_attach_finish_rejects_same_disk_metadata_drift', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_managed_detach_keeps_full_metadata_preimage', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_historical_attach_keeps_full_metadata_preimage']
```

`task-5a2s-snapshot-existing.log`: Ran 34 tests in 0.697s; FAILED (failures=1, errors=25)

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtVolumeSnapshotTestCase', 'nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_volume_snapshot_create', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_volume_snapshot_create_shelving', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_volume_snapshot_create_shelved_offloaded', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_volume_snapshot_delete', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_volume_snapshot_delete_shelving', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_volume_snapshot_delete_shelved_offloaded', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_volume_snapshot_delete_intermediary_commit']
```

`task-5a2s-snapshot-existing-green.log`: Ran 39 tests in 1.122s; FAILED (errors=1)

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtVolumeSnapshotTestCase', 'nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_volume_snapshot_create', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_volume_snapshot_create_shelving', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_volume_snapshot_create_shelved_offloaded', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_volume_snapshot_delete', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_volume_snapshot_delete_shelving', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_volume_snapshot_delete_shelved_offloaded', 'nova.tests.unit.compute.test_api.ComputeAPIUnitTestCase.test_volume_snapshot_delete_intermediary_commit', 'nova.tests.unit.compute.test_compute.ComputeVolumeTestCase.test_volume_snapshot_create', 'nova.tests.unit.compute.test_compute.ComputeVolumeTestCase.test_volume_snapshot_delete', 'nova.tests.unit.compute.test_compute.ComputeVolumeTestCase.test_volume_snapshot_create_instance_not_running', 'nova.tests.unit.compute.test_compute.ComputeVolumeTestCase.test_volume_snapshot_delete_instance_not_running', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_rebase_with_qemu_img']
```

`task-5a2s-snapshot-existing-extra.log`: Ran 2 tests in 0.349s; OK

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.virt.libvirt.test_driver.LibvirtDriverTestCase.test_rebase_with_qemu_img', 'nova.tests.unit.volume.test_cinder.LunCinderApiTestCase.test_snapshot_callback_once_preserves_body_and_has_one_loss_send']
```

`task-5a2s-snapshot-existing-refresh.log`: Ran 3 tests in 0.197s; OK

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.virt.test_block_device.TestDriverBlockDevice.test_refresh_connection', 'nova.tests.unit.virt.test_block_device.TestDriverBlockDeviceNewFlow.test_refresh_connection', 'nova.tests.unit.virt.test_block_device.TestDriverBlockDeviceNewFlow.test_refresh_connection_preserve_multiattach']
```

`task-5a2s-checkpoint3-integration.log`: Ran 207 tests in 22.346s; OK

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest', 'nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest', 'nova.tests.unit.virt.libvirt.test_device_mutation.OrdinaryDescriptorTest']
```

All test commands above ran with PYTHONDONTWRITEBYTECODE=1 through the documented subprocess supervisor, timeout30s except snapshot-existing, snapshot-existing-green and checkpoint3-integration at60s. Initial existing regressions:25 errors were missing no-topology fixtures at new managed guards, plus the expected OVO fingerprint failure. The fixture correction mocks only topology absence in those unmanaged NoDB peers. The next run passed38 actual tests; its one extra qemu-img selector named the wrong class and failed loader resolution. The corrected LibvirtDriverTestCase selector passed separately, without rerunning the38 unchanged successes. Existing refresh3/3 passed. Metadata replay5/5 passed; unmanaged exact writer replay after unrelated append retains that entry and the same receipt, selected disk drift still fails, managed/historical full metadata preimages remain strict.

Final integration207/207 passed after the metadata/proof changes. Subsequent edits were formatting/comments/report only, including explicit AST-equivalence checks during automated wrapping; no native behavior was changed after that run. Style used existing cached tooling only, no installs. Full-package34 Python files pass flake8 E/F/W with the repository ignore set, parse with ast.parse, and git diff --check from the approved base passes:

```text
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages
COMMAND ['.venv/bin/python', '-m', 'flake8', '--select=E,F,W', '--ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731', 'nova/api/openstack/compute/assisted_volume_snapshots.py', 'nova/api/openstack/compute/volumes.py', 'nova/compute/api.py', 'nova/compute/device_mutation.py', 'nova/compute/device_mutation_contract.py', 'nova/compute/device_mutation_repository.py', 'nova/compute/manager.py', 'nova/compute/storage_contract.py', 'nova/compute/storage_mutation.py', 'nova/compute/storage_snapshot.py', 'nova/compute/storage_snapshot_contract.py', 'nova/compute/storage_update.py', 'nova/compute/storage_update_contract.py', 'nova/db/main/device_mutation.py', 'nova/objects/device_mutation.py', 'nova/privsep/libvirt.py', 'nova/privsep/lun_hotplug.py', 'nova/tests/unit/compute/test_api.py', 'nova/tests/unit/compute/test_compute_mgr.py', 'nova/tests/unit/compute/test_device_mutation_v2.py', 'nova/tests/unit/compute/test_storage_snapshot.py', 'nova/tests/unit/compute/test_storage_swap.py', 'nova/tests/unit/objects/test_objects.py', 'nova/tests/unit/privsep/test_storage_probe.py', 'nova/tests/unit/virt/libvirt/test_device_mutation.py', 'nova/tests/unit/virt/libvirt/test_driver.py', 'nova/tests/unit/virt/test_block_device.py', 'nova/tests/unit/volume/test_cinder.py', 'nova/virt/block_device.py', 'nova/virt/libvirt/device_mutation.py', 'nova/virt/libvirt/driver.py', 'nova/virt/libvirt/storage_adapters.py', 'nova/virt/libvirt/storage_snapshot.py', 'nova/volume/cinder.py']
flake8 exit 0
AST parsed 34 files
COMMAND ['git', 'diff', '--check', 'e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6']
diff check exit 0
```

Initial style output is retained in task-5a2s-checkpoint3-style-initial.log and task-5a2s-checkpoint3-style.log; final changed-path style is task-5a2s-checkpoint3-style-final.log, exit0. The package-static log above supersedes them for final status.

Self-review checked every checkpoint3 production path and the retained checkpoint1/2 findings: snapshot IDs/backing inputs and support gates before effects; one winning dispatch; native-thread event accounting without RPC in callbacks; no fallback after ambiguous quiesce/job/status/refresh; exact modern/legacy refreshed CI, unchanged BDM fields, owner/host/binding/revision checks and atomic local/finish rollback; target_v1 schema separation, target-only XML and metadata verification with historical/managed full proofs; no saved-row scope reconstruction, public selector activation, new library dependency or generic ORM writer. The new fixed snapshot writer changes only connection_info plus its own receipt in one transaction. Final full-package independent review remains the next acceptance step, covering the entire approved base→checkpoint3 range.

## Combined review-fix round from2c18fc2 — completed, re-review pending

S1: retain every initial mapping-selected device identity (absent, multipath and crypt), bind selected and resolved paths, and compare the first as well as subsequent raw header observations before open/format. S2: actual controller maps prerequisite missing URI volume to404 and missing body candidate to400; pure attribute validation precedes encryption reads, policy stays first, native-LUKS refusal still precedes attribute writes and admission.

task-5a2s-fix-S1-red.log: Ran 4 tests in 0.485s; FAILED (failures=4)

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks_mapping_to_first_header_drift_blocks_all_sends', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks_custom_multipath_first_header_drift_blocks_secret', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_external_luks_mapping_to_first_header_drift_blocks_all_sends', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_external_luks_custom_multipath_first_header_drift_blocks_open']
```

task-5a2s-fix-S1-green.log: Ran 10 tests in 0.901s; OK

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks_mapping_to_first_header_drift_blocks_all_sends', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks_custom_multipath_first_header_drift_blocks_secret', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_external_luks_mapping_to_first_header_drift_blocks_all_sends', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_external_luks_custom_multipath_first_header_drift_blocks_open', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_zero_regions_formats_once_then_creates_secret', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_header_opens_without_format', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_identity_drift_blocks_format_and_secret', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_zero_regions_preserve_initial_format_success', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_existing_header_success_never_formats', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_existing_mapping_never_reads_decrypted_header']
```

task-5a2s-fix-S2-red.log: Ran 4 tests in 0.358s; FAILED (errors=3)

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_missing_old_encryption_is_http404_before_effects', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_missing_candidate_encryption_is_http400_before_effects', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_attribute_validation_precedes_encryption_reads', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_policy_denial_precedes_encryption_reads']
```

task-5a2s-fix-S2-green.log: Ran 7 tests in 0.549s; OK

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_missing_old_encryption_is_http404_before_effects', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_missing_candidate_encryption_is_http400_before_effects', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_attribute_validation_precedes_encryption_reads', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_policy_denial_precedes_encryption_reads', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_native_luks_swap_refuses_before_combined_attribute_save', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_put_keeps_one_token_from_attributes_through_cast', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_put_old_receiver_is_bad_request_before_attributes']
```

### Final review-fix result and evidence boundaries

S1: initial mapping identity is retained for absent/multipath/crypt observations;
all raw probes must match it, including the first header observation and the
open after a known successful format. Selected custom link and resolved raw
path share that immutable invocation identity. Existing crypt mapping opens
reobserve the exact initial mapping without probing decrypted data. Mapping or
header drift poisons the scope and blocks subsequent open/format/link/secret
sends. A separate post-format drift test has one already-known format, then
zero reopen/link; it is not mislabeled zero-format. Stable existing/new native
LUKS1 and external LUKS2, custom multipath, and strict close positives remain.
No generic crypto framework or privileged probe semantics were changed.

S2: actual combined controller tests prove missing URI encryption metadata is
HTTP404 and missing body candidate is HTTP400, with unchanged BDM/admission.
Both raw Cinder NotFound and Nova VolumeNotFound are mapped by the controller’s
purpose-specific lookup. Policy remains before lookups; immutable-attribute
validation now precedes the read-only encryption prerequisite. Native-LUKS
refusal still occurs before admission or attribute effects; accepted combined
requests still use one token and attributes-first order before swap effects.

S3: the original unencrypted swap test did not prove encrypted composition;
that earlier report claim was too broad. The new selector
`StorageSwapTest.test_real_external_luks2_swap_opens_new_and_closes_old_after_pivot`
uses the actual producer, OVO/conductor/DB, manager, owned LibvirtDriver,
Guest/block-copy/pivot/configuration, installed generic FC connector and LinuxSCSI
removal bodies, and installed Luks2Encryptor attach/detach. Encryption lookup,
connect/disconnect and volume configuration helpers are not replaced for this
branch. Native connection/Guest calls, FC hardware-observation readers,
privileged device/mapping/header observations, process/filesystem operations,
key lookup and Cinder transport have deterministic peers; no real syscall,
SAN, cryptsetup, Linux mapping or hypervisor behavior was qualified. It proves
new existing-header open/link before copy, exact source switch/redefine, old
mapping close only after verified switch, exact original custom-link decoding,
physical-removal proof/unlink, one Cinder chain and exact BDM finish. The test
does not claim every encryption/protocol combination or native runtime support.

Caller-timeout evidence is now direct final-compute integration, not the earlier
reserve/repository-only evidence. An actual API call dispatches the final
receiver on an eventlet worker; the actual claimed/DISPATCHED manager+BDM helper
pauses at its native peer. A bounded transport timeout returns to the API caller
while that helper remains active. The test observes retained BDM/admission,
first-LUN refusal and duplicate delivery with zero additional effects, then
releases the original helper to one successful terminal result. Later duplicate
delivery returns that same result. No cleanup/revocation, cancellation or saved
row reconstruction occurs. Event waits have3-second bounds and the subprocess
has30-second bound; this is caller transport loss, not a native-effect timeout.
No production change was needed for this invariant.

The first S3 fixture runs failed on missing old/new flavor fields, then a raw
symlink-source expectation (os-brick links the resolved raw device), then a
missing host capability field. These are fixture corrections, retained in the
raw logs; none was counted as a production defect fixed. The composed path then
passed; its final fixture additionally models the old encrypted custom link and
strict unlink, with distinct old/new device identities. No stranded run was
repeated. The later40-test covering run includes that final composition.

`task-5a2s-fix-S3-composition.log`: Ran 1 test in 0.256s; FAILED (errors=1)

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_external_luks2_swap_opens_new_and_closes_old_after_pivot']
```

`task-5a2s-fix-S3-composition-b.log`: Ran 1 test in 0.646s; FAILED (errors=1)

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_external_luks2_swap_opens_new_and_closes_old_after_pivot']
```

`task-5a2s-fix-S3-composition-c.log`: Ran 1 test in 0.617s; FAILED (errors=1)

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_external_luks2_swap_opens_new_and_closes_old_after_pivot']
```

`task-5a2s-fix-S3-composition-d.log`: Ran 1 test in 0.605s; OK

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_external_luks2_swap_opens_new_and_closes_old_after_pivot']
```

`task-5a2s-fix-S3-composition-final.log`: Ran 1 test in 0.564s; OK

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_external_luks2_swap_opens_new_and_closes_old_after_pivot']
```

`task-5a2s-fix-caller-timeout.log`: Ran 1 test in 0.333s; OK

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_final_claimed_helper_finishes_once_after_caller_transport_timeout']
```

`task-5a2s-fix-S1-reopen-red.log`: Ran 1 test in 0.286s; FAILED (failures=1)

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_external_luks_after_format_identity_drift_blocks_reopen_and_link']
```

`task-5a2s-fix-covering.log`: Ran 39 tests in 2.846s; OK

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks_mapping_to_first_header_drift_blocks_all_sends', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks_custom_multipath_first_header_drift_blocks_secret', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_external_luks_mapping_to_first_header_drift_blocks_all_sends', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_external_luks_custom_multipath_first_header_drift_blocks_open', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_zero_regions_formats_once_then_creates_secret', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_header_opens_without_format', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_identity_drift_blocks_format_and_secret', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_zero_regions_preserve_initial_format_success', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_existing_header_success_never_formats', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_existing_mapping_never_reads_decrypted_header', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks_custom_multipath_preserves_initial_format', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_external_luks_custom_multipath_preserves_initial_format', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_external_luks_after_format_identity_drift_blocks_reopen_and_link', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_final_claimed_helper_finishes_once_after_caller_transport_timeout', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_mapping_io_failure_is_not_absence', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_existing_crypt_mapping_is_not_blank_raw_device', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_close_preserves_successful_detach', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_wrong_device_close_never_settles', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_missing_old_encryption_is_http404_before_effects', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_missing_candidate_encryption_is_http400_before_effects', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_attribute_validation_precedes_encryption_reads', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_policy_denial_precedes_encryption_reads', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_native_luks_swap_refuses_before_combined_attribute_save', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_put_keeps_one_token_from_attributes_through_cast', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_put_old_receiver_is_bad_request_before_attributes', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_external_luks2_swap_opens_new_and_closes_old_after_pivot', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_copy_pivot_redefine_and_exact_finish', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_copy_loss_cannot_redefine_or_disconnect', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_readonly_swap_preserves_exact_native_mode', 'nova.tests.unit.api.openstack.compute.test_volumes.VolumeAttachTestsV21.test_swap_volume_with_nonexistent_uri', 'nova.tests.unit.api.openstack.compute.test_volumes.VolumeAttachTestsV21.test_swap_volume_with_nonexistent_dest_in_body', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_swap', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_with_changed_device', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_with_changed_attachment_id', 'nova.tests.unit.privsep.test_storage_probe.HeaderProbeTest', 'nova.tests.unit.privsep.test_storage_probe.MappingProbeTest']
```

`task-5a2s-fix-S1-existing-red.log`: Ran 1 test in 0.282s; FAILED (failures=1)

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_existing_luks_mapping_drift_blocks_open_without_raw_probe']
```

`task-5a2s-fix-covering-final.log`: Ran 40 tests in 2.886s; OK

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks_mapping_to_first_header_drift_blocks_all_sends', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks_custom_multipath_first_header_drift_blocks_secret', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_external_luks_mapping_to_first_header_drift_blocks_all_sends', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_external_luks_custom_multipath_first_header_drift_blocks_open', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_zero_regions_formats_once_then_creates_secret', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_header_opens_without_format', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_identity_drift_blocks_format_and_secret', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_zero_regions_preserve_initial_format_success', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_existing_header_success_never_formats', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_existing_mapping_never_reads_decrypted_header', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks_custom_multipath_preserves_initial_format', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_external_luks_custom_multipath_preserves_initial_format', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_external_luks_after_format_identity_drift_blocks_reopen_and_link', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_final_claimed_helper_finishes_once_after_caller_transport_timeout', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_mapping_io_failure_is_not_absence', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_native_luks1_existing_crypt_mapping_is_not_blank_raw_device', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_close_preserves_successful_detach', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_luks2_wrong_device_close_never_settles', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_missing_old_encryption_is_http404_before_effects', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_missing_candidate_encryption_is_http400_before_effects', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_attribute_validation_precedes_encryption_reads', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_policy_denial_precedes_encryption_reads', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_native_luks_swap_refuses_before_combined_attribute_save', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_put_keeps_one_token_from_attributes_through_cast', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_combined_put_old_receiver_is_bad_request_before_attributes', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_external_luks2_swap_opens_new_and_closes_old_after_pivot', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_copy_pivot_redefine_and_exact_finish', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_real_swap_copy_loss_cannot_redefine_or_disconnect', 'nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_readonly_swap_preserves_exact_native_mode', 'nova.tests.unit.api.openstack.compute.test_volumes.VolumeAttachTestsV21.test_swap_volume_with_nonexistent_uri', 'nova.tests.unit.api.openstack.compute.test_volumes.VolumeAttachTestsV21.test_swap_volume_with_nonexistent_dest_in_body', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_swap', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_with_changed_device', 'nova.tests.unit.api.openstack.compute.test_volumes.UpdateVolumeAttachTests.test_update_volume_with_changed_attachment_id', 'nova.tests.unit.privsep.test_storage_probe.HeaderProbeTest', 'nova.tests.unit.privsep.test_storage_probe.MappingProbeTest', 'nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_existing_luks_mapping_drift_blocks_open_without_raw_probe']
```

All new runs used the existing `.venv`, PYTHONDONTWRITEBYTECODE=1 and the
same subprocess supervisor. Timeout30s applies except the two covering runs
at60s. Final **40 tests/2.886s/OK/exit0** covers the exact changed encryption
seams, mapping/header reader contract, controller mapping/order, encrypted swap,
caller-timeout integration and named affected existing API regressions. No
unchanged207/685 or full repository suite was rerun. No dependencies changed.

### S4 — warning inventory, not pristine output

Raw logs are retained unchanged. No warning was suppressed and no dependency
was modified. The final40-test log contains these known messages:

| Classification | Count | Meaning |
| --- | ---: | --- |
| macOS capabilities shim notice | 1 | Local runner only; native syscalls fail closed |
| missing storage_client import shim notice | 1 | VSBD cannot run in this environment |
| pbr/distutils deprecation | 1 | Existing dependency warning |
| SQLAlchemy Inspector.from_engine deprecation | 2 | Existing API/cell migration fixture sites |
| oslo.concurrency eventlet deprecation | 30 | Existing lockutils dependency warning repeated across tests |

Failed intermediate logs also expose the existing oslo.policy JSON/redundant
rule fixture warnings and the installed LUKS helper’s deliberate negative-probe
warning. The latter reports the controlled zero-region exception seam; it does
not mean the cryptsetup isLuks binary was executed or its exit alone authorized
format. Expected defect/fixture traces are separately identified above.
Classification of warning/notice lines across every new raw fix log found
**zero unclassified lines**; that is a bounded output inventory, not a claim
that output is pristine or a blanket waiver of future warnings.

```text
Raw logs retained unchanged; no warnings suppressed.
task-5a2s-fix-S1-existing-red.log: {'macOS capability shim': 1, 'storage_client import shim': 1, 'pbr distutils deprecation': 1, 'SQLAlchemy inspector deprecation': 2, 'oslo.concurrency eventlet deprecation': 1, 'oslo.policy JSON fixture deprecation': 2, 'oslo.policy redundant fixture rules': 1}
task-5a2s-fix-S1-green.log: {'macOS capability shim': 1, 'storage_client import shim': 1, 'pbr distutils deprecation': 1, 'SQLAlchemy inspector deprecation': 2, 'oslo.concurrency eventlet deprecation': 10}
task-5a2s-fix-S1-red.log: {'macOS capability shim': 1, 'storage_client import shim': 1, 'pbr distutils deprecation': 1, 'SQLAlchemy inspector deprecation': 2, 'oslo.concurrency eventlet deprecation': 4, 'oslo.policy JSON fixture deprecation': 8, 'oslo.policy redundant fixture rules': 4, 'installed LUKS deliberate negative probe log': 1}
task-5a2s-fix-S1-reopen-red.log: {'macOS capability shim': 1, 'storage_client import shim': 1, 'pbr distutils deprecation': 1, 'SQLAlchemy inspector deprecation': 2, 'oslo.concurrency eventlet deprecation': 1, 'oslo.policy JSON fixture deprecation': 2, 'oslo.policy redundant fixture rules': 1, 'installed LUKS deliberate negative probe log': 1}
task-5a2s-fix-S2-green.log: {'macOS capability shim': 1, 'storage_client import shim': 1, 'pbr distutils deprecation': 1, 'SQLAlchemy inspector deprecation': 2, 'oslo.concurrency eventlet deprecation': 7}
task-5a2s-fix-S2-red.log: {'macOS capability shim': 1, 'storage_client import shim': 1, 'pbr distutils deprecation': 1, 'SQLAlchemy inspector deprecation': 2, 'oslo.concurrency eventlet deprecation': 4, 'oslo.policy JSON fixture deprecation': 6, 'oslo.policy redundant fixture rules': 3}
task-5a2s-fix-S3-composition-b.log: {'macOS capability shim': 1, 'storage_client import shim': 1, 'pbr distutils deprecation': 1, 'SQLAlchemy inspector deprecation': 2, 'oslo.concurrency eventlet deprecation': 1, 'oslo.policy JSON fixture deprecation': 2, 'oslo.policy redundant fixture rules': 1}
task-5a2s-fix-S3-composition-c.log: {'macOS capability shim': 1, 'storage_client import shim': 1, 'pbr distutils deprecation': 1, 'SQLAlchemy inspector deprecation': 2, 'oslo.concurrency eventlet deprecation': 1, 'oslo.policy JSON fixture deprecation': 2, 'oslo.policy redundant fixture rules': 1}
task-5a2s-fix-S3-composition-d.log: {'macOS capability shim': 1, 'storage_client import shim': 1, 'pbr distutils deprecation': 1, 'SQLAlchemy inspector deprecation': 2, 'oslo.concurrency eventlet deprecation': 1}
task-5a2s-fix-S3-composition-final.log: {'macOS capability shim': 1, 'storage_client import shim': 1, 'pbr distutils deprecation': 1, 'SQLAlchemy inspector deprecation': 2, 'oslo.concurrency eventlet deprecation': 1}
task-5a2s-fix-S3-composition.log: {'macOS capability shim': 1, 'storage_client import shim': 1, 'pbr distutils deprecation': 1, 'SQLAlchemy inspector deprecation': 2, 'oslo.concurrency eventlet deprecation': 1, 'oslo.policy JSON fixture deprecation': 2, 'oslo.policy redundant fixture rules': 1}
task-5a2s-fix-caller-timeout.log: {'macOS capability shim': 1, 'storage_client import shim': 1, 'pbr distutils deprecation': 1, 'SQLAlchemy inspector deprecation': 2, 'oslo.concurrency eventlet deprecation': 1}
task-5a2s-fix-covering-final.log: {'macOS capability shim': 1, 'storage_client import shim': 1, 'pbr distutils deprecation': 1, 'SQLAlchemy inspector deprecation': 2, 'oslo.concurrency eventlet deprecation': 30}
task-5a2s-fix-covering.log: {'macOS capability shim': 1, 'storage_client import shim': 1, 'pbr distutils deprecation': 1, 'SQLAlchemy inspector deprecation': 2, 'oslo.concurrency eventlet deprecation': 29}
Unclassified warning/notice lines: 0
```

Changed production files are limited to the encryption executor/mapping seam,
combined update ordering and controller metadata error mapping. New tests are
limited to existing storage conductor and swap test modules. Self-review checked
that no provider fallback, retry, cleanup, public selector, wire advertisement,
downstream LUN integration or generic writer was introduced. Review scope
remains the targeted2c18fc2→fix commit; all previously documented runtime/wire,
NIC, LUN connector and activation limits remain in force.

Final changed-file verification (raw `task-5a2s-fix-static-final.log`):

```text
COMMAND ['.venv/bin/python', '-m', 'flake8', '--select=E,F,W', '--ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731', 'nova/api/openstack/compute/volumes.py', 'nova/compute/storage_update.py', 'nova/tests/unit/compute/test_device_mutation_v2.py', 'nova/tests/unit/compute/test_storage_swap.py', 'nova/virt/libvirt/storage_adapters.py']
flake8 exit 0
AST parsed 5 files
COMMAND ['git', 'diff', '--check', '2c18fc2']
diff check exit 0
```

The initial static pass found only an extra report EOF blank line; it was
removed before the clean final diff check. The cached flake8 environment used
`PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages`;
no dependency was installed or changed. AST parsing used the local Python
parser on the same five changed Python files. The scoped review-fix commit is
the commit containing this updated report. Independent targeted re-review
remains pending.
