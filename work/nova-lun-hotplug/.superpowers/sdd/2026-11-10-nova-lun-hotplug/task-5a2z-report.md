# Task5a2z — final dispatch, core LUN connector and ordinary administration

Status: implemented and locally verified; submitted for independent full closure review. This is not acceptance of all Task5, feature activation, or deployment qualification. Source base is `4a4736572f8a77619e748218c58cd3a89d29f2aa` on `feature/lun-hotplug`, consuming accepted storage5f39d99, network4302e7a and PVS4a47365. Local commit is recorded at the end after final verification. No dependency installation/change, cloud/host mutation, power action, push/merge, child implementer, or force-tracked SDD evidence occurred.

## Result and final contract

Production selectors now choose a fixed `execute_device_mutation` wire under the explicit default-false persistent `[compute] device_mutation_enabled` gate. RPC is **6.7**, compute service **71**, `InstanceDeviceMutation` VERSION/MIN_VERSION **1.7**, fingerprint **1.7-e8998af42a94d2b610ae95e55b40d105**. Supported independent contracts remain storage1/2/3, network1, PVS1. The previous public slots70/6.6 and PVS OVO1.6 were rechecked against the accepted base before changing them. There is no lossy token downgrade or old RPC fallback.

Only `reserve_bdm` and `interface_attach` use call; fixed final storage, NIC detach/fixed-IP, swap, snapshots and share steps use cast. A packet carries the instance, token UUID, positive exact-int generation and fixed step. Receiver reloads journal input, validates VM/project/current and admitted compute host, and selects one fixed accepted consumer. Trusted event wake carries only token UUID, reloads admin/host-bound event input and cannot fabricate a handoff. Actual tests serialize JSON/OVO and disable compute SQL access; conductor remoting remains the local test peer, not a live message broker.

First LUN admission requires both the local API gate and compute qualification of storage3/network1/PVS1. Qualification checks the selected libvirt driver and installed adapter signatures/version contracts, Neutron/VIF, Manila and the separate PVS extension adapter. A service number alone never qualifies a host. `enable_lun_hotplug=False` retains ordinary typed work, saved reads and supported detach/disposition. Already admitted typed receivers retain their contracts if the persistent gate is accidentally false. Direct legacy entries refuse before effects when activated, or when an unclosed token/topology remains. Both gates stay false for production until later integration/qualification gates close.

The rollout documentation requires all API/conductor/compute writers upgraded, pre-upgrade queued work drained/settled, host-shared `lock_path`, and the persistent gate retained while work/topology exists. A version check cannot manufacture receipt authority for an old queued request.

## Native ownership and actual core consumer

`nova/compute/mutation_native.py:NativeControl` is finite native-only control: original-native mutex, started/settled state, registered worker count, sticky uncertainty, `check_native`, `native_call`, `worker`, `mark_incomplete`, helper lifetime and settlement. No repository/OVO/RPC is reachable inside these mutex sections. Ordinary `_AttachInvocation` retains record/grant, creator-native-thread RPC, serialized cooperative RPC section and typed local writers/confirmation. No per-command RPC queue was introduced.

Core `_ConnectionInvocation` is created only after the winning journal dispatch for connect/disconnect. It binds immutable operation/VM/project/host/executor/generation/phase/revision/native intents, owner, exact dispatch tuple and native owner thread. Fresh authority checks stay on that creator thread before send and after helper/observation. Connect checks current BDM/Cinder connection authority; disconnect checks exact detach prerequisites. The dispatch remains held through the actual helper, worker settlement and confirmation. Restart never reconstructs a capability from DISPATCHED/UNKNOWN.

`NativeAdapter.execute_connection` now calls accepted `storage_adapters.volume_driver(host, scope, connection_info)` instead of cached legacy `_get_volume_driver`; scope is mandatory and connection intent remains exact. The factory consumes finite native controls, not a fake ordinary token. PVS extension remains at its separate accepted fixed factory seam.

Successful real FC/iSCSI single/multipath connect and disconnect reach installed os-brick bodies with deterministic syscall/discovery/domain peers. Reply loss, late native worker, lost worker result, owner/revision/CI drift and cancellation preserve guard/resources and prevent replay/compensation. Settled helper return alone is insufficient. Disconnect requires saved preimage, matching identity, domain non-use and physical absence before Cinder deletion. The shared adapter now accepts **literal `True` only** from `connection_devices_absent`: `False` and `None` are failed evidence, not successful absence. A raised failure remains an uncertain native call and poisons the scope; false/None return instead raises the explicit proof conflict, with outer failed helper retaining the guard. The ordinary disconnect regression is included in the completed storage212 selection.

An in-process BaseException/KeyboardInterrupt is cancellation: best-effort UNKNOWN recording, original cancellation re-raised even if recording also fails. No cleanup/release follows either recording outcome. The renamed `LunExecutorTest.test_keyboard_interrupt_records_unknown_without_replay` asserts UNKNOWN. A separate real subprocess test, `LunOwnedConnectionTest.test_process_exit_retains_dispatched_without_reconstructed_scope`, uses task-owned temporary SQLite and deterministic native peers, calls `os._exit(73)` at the connect confirmation boundary, then opens the journal afresh and proves DISPATCHED/owner/BDM/topology retention and zero reconstructed native scope/send on restart. This bypasses cancellation/finally and is the process-death fixture for5b.

A deliberately injected custom BaseException inside an installed FC nested callback loop did **not** complete: `red3`, exit124 at60.021s. That bounded experiment remains inconclusive for upstream nested callback liveness. Completed enclosing-helper cancellation tests are not represented as proof of that different case. No additional platform work or blanket upstream compatibility claim is made.

## Ordinary administration

The existing privileged `nova-manage` surface now registers `device_mutation list/show/cancel/reconcile`; no second ordinary HTTP/client family exists. Explicit cell/VM/project binding is checked against available InstanceMapping and live instance, with retained saved-history binding when the live instance is absent. Normal privileged configured cell access is required. List query/results are bounded1..1000 (default100), UUID ordered, with scoped marker; normal discovery includes unclosed WAITING and retained revoked work, `--events` consumes accepted bounded event history. Pagination is not a stable snapshot; concurrent inserts before the marker require fresh discovery.

Safe output contains only IDs, kind, status, revision, reason code, owner and phase states. It excludes CI/XML/plans/results/secrets and raw exception text. Commands return0 success,1 failed lookup,2 conflict,3 missing cell,4 missing record,5 forbidden. Mutations require exact revision, complete expected owner and stable UUID action key; replay uses the original inputs, not a reread owner.

Cancel reuses accepted `revoke_no_inflight`, including no-effect ownerless WAITING. Confirmed allocated resources become retained revoked work, not implicit cleanup. Reconcile atomically closes only an all-confirmed typed receipt chain through existing `finish` invariant, or records an exact already-completed lost-reply acknowledgment. Partial, lifecycle, DISPATCHED and UNKNOWN records cannot be released/repaired. Action replay is hashed and transactionally recorded. Tests cover parser dispatch, saved projection, cell/project/role/revision/key errors, no-effect cancellation, retained resources, missing final finish, lost final reply and exact replay. Task6's packaged Keystone client remains for the distinct LUN recovery HTTP integration.

## Parent route matrix and fixed later boundaries

| Parent route | Final selected consumer and proof | Remaining boundary |
|---|---|---|
| Modern/legacy ordinary disk and CDROM attach/detach, offloaded forms | API storage selector → synchronous reserve/fixed async receiver → accepted storage scopes/BDM/Cinder adapters; public modern/CDROM run actual `LibvirtDriver.attach_volume`, fresh driver factory and real local metadata receipt. Offloaded fixed no-domain route remains local. | Linux/libvirt/Cinder deployment qualification remains. |
| Swap and BDM attributes | API selector → fixed `storage_update.receive`; actual public swap helper plus existing atomic attribute writer guards. Managed LUN swap prohibition remains. | No migration/lifecycle authorization inferred. |
| NIC attach/detach | Network selector → synchronous VIF result / async exact detach, accepted scoped Neutron/VIF/Placement paths; duplicate/delayed public wire with compute SQL disabled. | Backend deployment qualification remains. |
| Fixed IP add/remove | Same fixed network wire and accepted exact-port consumers/cache receipts. Existing network covering suite166 includes these cases. | No arbitrary multi-port retry authority added. |
| Boot order replace/reset | Accepted PVS local atomic replacement/receipt; production transport negotiates PVS qualification before admission, no fake native boot step. | Pending-power-cycle remains a result; no power action. |
| Share allow/deny | Controller ownership precedes mapping write; PVS selector → fixed async consumer, accepted Manila/mount controls; actual public allow integration and accepted deny cases. | Shared principal/NFS/CephX qualification and lifecycle mount parents remain later gates. |
| Deleted VIF / volume extended | Durable WAITING capture before old action/cache/BDM writes; typed saved-token wake and periodic processing; gate-off direct entries refuse retained work. | WAITING blocks only NEW first-LUN admission; active LUN may finish. Managed LUN capacity extension stays unsupported/held. |
| Volume snapshot create/delete | API production storage selector → fixed snapshot receivers and actual helper public-wire tests; accepted block-job/output invariants. | Existing offline merge rejection remains. |
| PCI/mdev resize/migration helpers, remove_volume_connection, rollback BDM, startup/periodic cleanup | Accepted direct-entry guards and protected contract remain; no ordinary token manufactured for lifecycle work. | Explicit5b–h ownership/admission/enumeration/cleanup/migration bodies are mandatory; this closure does not implement them. |
| Runtime SSH key and ordinary metadata/status reads | No device ownership invented for metadata-only operation. | Existing policy/state/read behavior remains. |

The final public disk/CDROM tests exposed fresh embedded flavor dirty/default fields at receipt time. Storage attach now preloads flavor and establishes `obj_reset_changes(recursive=True)` immediately after the fresh read, before any effect, matching the accepted network receiver. The metadata allowed-field check remains strict. A deterministic guest peer supplies libvirt's allocated address after consuming the real generated disk config. Targeted ordinary independent/tagged/real-helper regressions pass after this change.

## 5b consumer handoff

Consume service71/RPC6.7/OVO1.7 and the finite native control above; direct untracked helpers remain guarded. Representative completed fixtures are `DeviceMutationV2ConductorTest.test_public_wire_complete_attach_and_duplicate`, `test_public_wire_cdrom_complete_attach`, `NetworkMutationTest` public interface fixtures (exact class/source names in command/log inventory), `test_public_wire_swap_real_helper`, and the real process-exit journal fixture above. Existing public snapshot/share/event fixtures demonstrate the same fixed transport composition. Use the new subprocess fixture for retained DISPATCHED; the older KeyboardInterrupt mechanism is now explicitly UNKNOWN cancellation.

Startup mount reconstruction must precede libvirt `_set_host_enabled` → host_up, not merely manager `_init_instance`;5b owns this and enumeration/admission/source-cleanup contracts.5b–h,6 and7 remain open mandatory gates. etcd and Masakari→Ironic are confirmed architectural context only, never fencing or effect-settlement proof. No attach/recovery path may automatically power/pause/reboot.

## Verification and provenance

All commands ran in `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug` with the existing `.venv`, bytecode disabled. `task-5a2z-run.py` invokes `validation/run-unit.py` with a60s subprocess bound. macOS capability shims fail native syscalls closed; VSBD/storage_client is import-only/unavailable. Native/cloud external effects use deterministic peers, real original-native threads where noted, and task-owned temporary DB/process only. `NOVA_UNIT_SYNC_TPOOL` was not enabled.

Completed final groups: storage212, network/PVS166, LUN surface164, wire/admin206, real core native+cancellation27, additional core guard5. These are780 selected cases across nonoverlapping final groups, not a whole-repository run. Supplementary green18 covers strengthened disk/CDROM + delayed/legacy attach4, final-attach-boundary covers4 selected independent/tagged/real-helper regressions, and final-direct-gate covers1 strengthened direct-event regression; these overlap and are not added to780.

`final-native` aggregate was interrupted at60.012s, exit124, last active `LunExecutorTest.test_reject_volume_project`. No per-test hang conclusion follows from an aggregate-duration bound. It is incomplete and excluded from accepted counts. `final-native-core` completed31 but failed the old misleading KeyboardInterrupt/DISPATCHED assertion; the renamed corrected test and separate process-exit fixture passed in final-native-complete, remaining5 guard cases passed in final-native-guards. Initial child-process fixture failures were context-manager setup errors corrected using an isolated enginefacade with the task SQLite database. Raw failed runs remain in the inventory.

Cached E/F/W check covers all36 changed/new Python paths against exact base4a47365 using the established PVS ignore list, no new ignores or packages. Final result: current0, baseline0, introduced0. The unrelated PVS baseline fs.py findings are outside changed paths, not waived findings in this closure. Builtin `compile` succeeds on36 paths and `git diff --check` succeeds. Formatting changes were checked for AST equivalence when applied; later semantic changes are intentional and covered separately. Config unrelated formatting was reverted. RST was manually reviewed; a docutils parse was unavailable (`ModuleNotFoundError`) and no documentation build is claimed.

Warnings in completed logs: installed pbr/distutils deprecation, Eventlet deprecation via oslo.concurrency, SQLAlchemy Inspector.from_engine migration deprecation. Policy JSON/redundant-rule warnings occur in diagnostic failure output; SDK deprecated paths are explicitly expected in relevant peer tests. These are not suppressed evidence of runtime support. Installed versions are recorded below. No pristine Linux/QEMU/SAN, distributed broker, live Cinder/Neutron/Manila, hardware or HA proof is claimed.

### Exact static command

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a2z-style.py
```

The script invokes `flake8 --isolated --select=E,F,W --ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731` on every changed/new Python path and their available base contents; raw files are `task-5a2z-style-current.log` and `task-5a2z-style-baseline.log`. Syntax/whitespace evidence is `task-5a2z-static-final.log`.

### Installed versions

```json
{
  "SQLAlchemy": "2.0.51",
  "debtcollector": "3.0.0",
  "eventlet": "0.39.0",
  "keystoneauth1": "5.10.0",
  "libvirt-python": "11.10.0",
  "openstacksdk": "4.4.1",
  "os-brick": "6.11.1",
  "os-vif": "4.1.0",
  "oslo.concurrency": "7.1.0",
  "oslo.messaging": "16.1.2",
  "oslo.versionedobjects": "3.6.0",
  "ovs": "3.5.0",
  "ovsdbapp": "2.11.0",
  "python-cinderclient": "9.7.0",
  "python-neutronclient": "11.4.1",
  "wrapt": "2.4.0"
}
```

### Complete run inventory

Each link contains full output, including exact failures/warnings. Commands below are the exact inner commands; each was launched through the bounded runner with the log label and `PYTHONDONTWRITEBYTECODE=1`. A failed or timed-out run is diagnostic evidence only, never counted as a completed passing group.

#### final-attach-boundary

[task-5a2z-final-attach-boundary.log](task-5a2z-final-attach-boundary.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_unmanaged_attach_allows_independent_nic_native_peer nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_independent_unmanaged_tokens_capture_after_preceding_completion nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_tagged_attach_preserves_concurrent_nic_xml_and_metadata nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_real_libvirt_attach_uses_owned_connector_and_guarded_save
```

```text
Ran 4 tests in 0.958s
OK
EXIT 0 ELAPSED 2.586
```

#### final-attach-libvirt-b

[task-5a2z-final-attach-libvirt-b.log](task-5a2z-final-attach-libvirt-b.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_complete_attach_and_duplicate nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_cdrom_complete_attach
```

```text
Ran 2 tests in 0.536s
FAILED (errors=2)
EXIT 1 ELAPSED 2.051
```

#### final-attach-libvirt

[task-5a2z-final-attach-libvirt.log](task-5a2z-final-attach-libvirt.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_complete_attach_and_duplicate nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_cdrom_complete_attach
```

```text
Ran 2 tests in 0.312s
FAILED (errors=2)
EXIT 1 ELAPSED 1.833
```

#### final-direct-gate

[task-5a2z-final-direct-gate.log](task-5a2z-final-direct-gate.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_network_mutation.NetworkMutationTest.test_public_wire_interface_detach_is_delayed_and_idempotent
```

```text
Ran 1 test in 0.635s
OK
EXIT 0 ELAPSED 2.178
```

#### final-native-complete

[task-5a2z-final-native-complete.log](task-5a2z-final-native-complete.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_keyboard_interrupt_records_unknown_without_replay
```

```text
Ran 27 tests in 14.026s
OK
EXIT 0 ELAPSED 15.453
```

#### final-native-core

[task-5a2z-final-native-core.log](task-5a2z-final-native-core.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_restart_after_process_death_only_reads_durable_claim nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_detach_success_with_feature_disabled_retains_controller nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_success_uses_actual_adapter_bdm_and_translated_attachments nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_review_actual_mutation_has_no_database_transaction nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_review_first_wwid_cannot_be_rediscovered_after_connect nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_external_uuid_lock_excludes_a_separate_process
```

```text
Ran 31 tests in 13.904s
FAILED (failures=1)
EXIT 1 ELAPSED 15.485
```

#### final-native-guards

[task-5a2z-final-native-guards.log](task-5a2z-final-native-guards.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_detach_success_with_feature_disabled_retains_controller nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_success_uses_actual_adapter_bdm_and_translated_attachments nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_review_actual_mutation_has_no_database_transaction nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_review_first_wwid_cannot_be_rediscovered_after_connect nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_external_uuid_lock_excludes_a_separate_process
```

```text
Ran 5 tests in 2.083s
OK
EXIT 0 ELAPSED 3.439
```

#### final-native

[task-5a2z-final-native.log](task-5a2z-final-native.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection nova.tests.unit.compute.test_lun_hotplug nova.tests.unit.compute.test_lun_hotplug_conductor nova.tests.unit.compute.test_lun_hotplug_contract nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.api.openstack.compute.test_lun_hotplug
```

```text
EXIT 124 ELAPSED 60.012
```

#### final-network-pvs

[task-5a2z-final-network-pvs.log](task-5a2z-final-network-pvs.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_network_mutation nova.tests.unit.compute.test_pvs_mutation
```

```text
Ran 166 tests in 20.072s
OK
EXIT 0 ELAPSED 22.268
```

#### final-process

[task-5a2z-final-process.log](task-5a2z-final-process.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_process_exit_retains_dispatched_without_reconstructed_scope nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_keyboard_interrupt_records_unknown_without_replay
```

```text
Ran 2 tests in 2.560s
FAILED (failures=1)
EXIT 1 ELAPSED 3.925
```

#### final-storage

[task-5a2z-final-storage.log](task-5a2z-final-storage.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_v2 nova.tests.unit.compute.test_storage_snapshot nova.tests.unit.compute.test_storage_swap
```

```text
Ran 212 tests in 24.751s
OK
EXIT 0 ELAPSED 27.271
```

#### final-surface

[task-5a2z-final-surface.log](task-5a2z-final-surface.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_hotplug_conductor nova.tests.unit.compute.test_lun_hotplug_contract nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.api.openstack.compute.test_lun_hotplug
```

```text
Ran 164 tests in 42.668s
OK
EXIT 0 ELAPSED 44.601
```

#### final-wire-admin

[task-5a2z-final-wire-admin.log](task-5a2z-final-wire-admin.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_wire nova.tests.unit.cmd.test_device_mutation_manage nova.tests.unit.compute.test_device_mutation_conductor nova.tests.unit.compute.test_device_mutation_contract nova.tests.unit.db.main.test_device_mutation nova.tests.unit.db.main.test_device_mutation_concurrency nova.tests.unit.objects.test_device_mutation nova.tests.unit.objects.test_objects.TestObjectVersions nova.tests.unit.compute.test_rpcapi
```

```text
Ran 206 tests in 6.120s
OK
EXIT 0 ELAPSED 7.957
```

#### green1

[task-5a2z-green1.log](task-5a2z-green1.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection
```

```text
Ran 3 tests in 1.291s
OK
EXIT 0 ELAPSED 2.626
```

#### green10

[task-5a2z-green10.log](task-5a2z-green10.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_iscsi_multipath_disconnect nova.tests.unit.compute.test_storage_swap.StorageSwapTest.test_public_wire_swap_real_helper nova.tests.unit.objects.test_objects.TestObjectVersions nova.tests.unit.compute.test_rpcapi.ComputeRpcAPITestCase.test_execute_lun_hotplug nova.tests.unit.compute.test_rpcapi.ComputeRpcAPITestCase.test_preflight_lun_hotplug
```

```text
Ran 8 tests in 2.088s
FAILED (failures=1, errors=2)
EXIT 1 ELAPSED 3.601
```

#### green11

[task-5a2z-green11.log](task-5a2z-green11.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.cmd.test_device_mutation_manage nova.tests.unit.objects.test_objects.TestObjectVersions nova.tests.unit.compute.test_rpcapi.ComputeRpcAPITestCase.test_lun_execute_requires_67_without_fallback nova.tests.unit.compute.test_rpcapi.ComputeRpcAPITestCase.test_lun_preflight_requires_67_without_fallback
```

```text
Ran 14 tests in 0.703s
OK
EXIT 0 ELAPSED 1.979
```

#### green12

[task-5a2z-green12.log](task-5a2z-green12.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_ci_drift_before_send_refuses_native_effect nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_ci_drift_after_helper_cannot_confirm_connect nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_gate_off_direct_extension_refuses_retained_waiting
```

```text
Ran 3 tests in 0.880s
OK
EXIT 0 ELAPSED 2.351
```

#### green13

[task-5a2z-green13.log](task-5a2z-green13.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.api.openstack.compute.test_lun_hotplug.LunHotplugHTTPTest.test_local_rollout_gate_refuses_first_lun_even_if_compute_advertises nova.tests.unit.cmd.test_device_mutation_manage.DeviceMutationManageTest.test_reconcile_finalizes_complete_local_chain nova.tests.unit.cmd.test_device_mutation_manage.DeviceMutationManageTest.test_reconcile_lost_final_reply_is_exactly_once nova.tests.unit.compute.test_network_mutation.NetworkMutationTest.test_public_wire_interface_detach_is_delayed_and_idempotent
```

```text
Ran 4 tests in 0.864s
OK
EXIT 0 ELAPSED 2.531
```

#### green14

[task-5a2z-green14.log](task-5a2z-green14.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2Test.test_public_wire_actual_installed_volume_detach nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2Test.test_public_wire_legacy_attach nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2Test.test_public_wire_cdrom_complete_attach
```

```text
Ran 3 tests in 0.000s
FAILED (errors=3)
EXIT 1 ELAPSED 1.689
```

#### green14b

[task-5a2z-green14b.log](task-5a2z-green14b.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_actual_installed_volume_detach nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_legacy_attach nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_cdrom_complete_attach
```

```text
Ran 3 tests in 0.811s
FAILED (errors=2)
EXIT 1 ELAPSED 2.627
```

#### green14c

[task-5a2z-green14c.log](task-5a2z-green14c.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_actual_installed_volume_detach nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_cdrom_complete_attach
```

```text
Ran 2 tests in 0.760s
OK
EXIT 0 ELAPSED 2.567
```

#### green16

[task-5a2z-green16.log](task-5a2z-green16.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_complete_attach_and_duplicate nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_cdrom_complete_attach nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_actual_api_delayed_attach_receiver_finishes_once nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_legacy_attach
```

```text
Ran 4 tests in 0.697s
FAILED (failures=2)
EXIT 1 ELAPSED 2.198
```

#### green17

[task-5a2z-green17.log](task-5a2z-green17.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_complete_attach_and_duplicate nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_cdrom_complete_attach nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_actual_api_delayed_attach_receiver_finishes_once nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_legacy_attach
```

```text
Ran 4 tests in 0.721s
FAILED (errors=2)
EXIT 1 ELAPSED 2.210
```

#### green18

[task-5a2z-green18.log](task-5a2z-green18.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_complete_attach_and_duplicate nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_cdrom_complete_attach nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_actual_api_delayed_attach_receiver_finishes_once nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_legacy_attach
```

```text
Ran 4 tests in 0.793s
OK
EXIT 0 ELAPSED 2.640
```

#### green2

[task-5a2z-green2.log](task-5a2z-green2.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection
```

```text
Ran 8 tests in 2.959s
OK
EXIT 0 ELAPSED 4.315
```

#### green3

[task-5a2z-green3.log](task-5a2z-green3.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_installed_iscsi_multipath_joins_native_workers_before_success nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_late_iscsi_worker_records_settlement_after_another_worker_poison
```

```text
Ran 14 tests in 8.176s
OK
EXIT 0 ELAPSED 9.731
```

#### green4

[task-5a2z-green4.log](task-5a2z-green4.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_wire
```

```text
Ran 3 tests in 0.146s
OK
EXIT 0 ELAPSED 1.381
```

#### green5

[task-5a2z-green5.log](task-5a2z-green5.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_admin_reconcile_all_confirmed_boot_and_action_replay nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_bounded_open_discovery_and_typed_event_lookup nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_complete_attach_and_duplicate
```

```text
Ran 3 tests in 0.439s
OK
EXIT 0 ELAPSED 1.919
```

#### green6

[task-5a2z-green6.log](task-5a2z-green6.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.cmd.test_device_mutation_manage nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_admin_reconcile_all_confirmed_boot_and_action_replay
```

```text
Ran 5 tests in 0.421s
OK
EXIT 0 ELAPSED 1.931
```

#### green7

[task-5a2z-green7.log](task-5a2z-green7.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_network_mutation.NetworkMutationTest.test_public_wire_interface_attach_returns_vif nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_public_event_wake_uses_saved_scope_without_handoff nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_share_claims_are_per_share_and_boot_is_instance_wide
```

```text
Ran 3 tests in 0.748s
OK
EXIT 0 ELAPSED 2.255
```

#### green8

[task-5a2z-green8.log](task-5a2z-green8.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection nova.tests.unit.compute.test_lun_hotplug.LunExecutorTest.test_detach_success_with_feature_disabled_retains_controller
```

```text
Ran 16 tests in 7.844s
OK
EXIT 0 ELAPSED 9.417
```

#### green9

[task-5a2z-green9.log](task-5a2z-green9.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_disconnect_false_absence_retains_attachment nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_iscsi_multipath_disconnect nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_owner_drift_after_real_helper_blocks_confirmation nova.tests.unit.compute.test_network_mutation.NetworkMutationTest.test_public_wire_interface_detach_is_delayed_and_idempotent nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_public_wire_share_allow_delays_native_and_finishes_once nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_public_wire_snapshot_create nova.tests.unit.compute.test_storage_snapshot.StorageSnapshotTest.test_public_wire_snapshot_delete
```

```text
Ran 7 tests in 2.912s
FAILED (failures=1)
EXIT 1 ELAPSED 4.452
```

#### process-debug

[task-5a2z-process-debug.log](task-5a2z-process-debug.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_process_exit_retains_dispatched_without_reconstructed_scope
```

```text
Ran 1 test in 2.419s
FAILED (failures=1)
EXIT 1 ELAPSED 4.111
```

#### process-fixed

[task-5a2z-process-fixed.log](task-5a2z-process-fixed.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_process_exit_retains_dispatched_without_reconstructed_scope nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_late_worker_and_dropped_result_cannot_confirm
```

```text
Ran 2 tests in 2.588s
OK
EXIT 0 ELAPSED 3.935
```

#### red1

[task-5a2z-red1.log](task-5a2z-red1.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection
```

```text
Ran 3 tests in 0.598s
FAILED (errors=3)
EXIT 1 ELAPSED 2.252
```

#### red12

[task-5a2z-red12.log](task-5a2z-red12.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_ci_drift_before_send_refuses_native_effect nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_ci_drift_after_helper_cannot_confirm_connect nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_caller_timeout_keeps_original_live_winner nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_gate_off_direct_extension_refuses_retained_waiting
```

```text
Ran 4 tests in 1.263s
FAILED (failures=2, errors=1)
EXIT 1 ELAPSED 3.350
```

#### red13

[task-5a2z-red13.log](task-5a2z-red13.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.api.openstack.compute.test_lun_hotplug.LunHotplugHTTPTest.test_local_rollout_gate_refuses_first_lun_even_if_compute_advertises nova.tests.unit.cmd.test_device_mutation_manage.DeviceMutationManageTest.test_reconcile_finalizes_complete_local_chain nova.tests.unit.cmd.test_device_mutation_manage.DeviceMutationManageTest.test_reconcile_lost_final_reply_is_exactly_once nova.tests.unit.compute.test_lun_hotplug_contract
```

```text
Ran 13 tests in 0.804s
FAILED (failures=1, errors=2)
EXIT 1 ELAPSED 2.313
```

#### red15

[task-5a2z-red15.log](task-5a2z-red15.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_wire.DeviceMutationWireTest.test_pvs_advertisement_requires_extension_signature_contract
```

```text
Ran 1 test in 0.151s
FAILED (failures=1)
EXIT 1 ELAPSED 1.613
```

#### red16

[task-5a2z-red16.log](task-5a2z-red16.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_complete_attach_and_duplicate
```

```text
Ran 1 test in 0.378s
FAILED (failures=1)
EXIT 1 ELAPSED 2.207
```

#### red1b

[task-5a2z-red1b.log](task-5a2z-red1b.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection
```

```text
Ran 3 tests in 0.577s
FAILED (errors=3)
EXIT 1 ELAPSED 1.917
```

#### red1c

[task-5a2z-red1c.log](task-5a2z-red1c.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection
```

```text
Ran 3 tests in 1.068s
FAILED (failures=3)
EXIT 1 ELAPSED 2.581
```

#### red2

[task-5a2z-red2.log](task-5a2z-red2.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection
```

```text
Ran 8 tests in 3.045s
FAILED (failures=1)
EXIT 1 ELAPSED 4.390
```

#### red3

[task-5a2z-red3.log](task-5a2z-red3.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection
```

```text
EXIT 124 ELAPSED 60.021
```

#### red3b

[task-5a2z-red3b.log](task-5a2z-red3b.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection
```

```text
Ran 12 tests in 6.918s
FAILED (failures=1)
EXIT 1 ELAPSED 8.277
```

#### red4

[task-5a2z-red4.log](task-5a2z-red4.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_wire
```

```text
Ran 3 tests in 0.148s
FAILED (errors=3)
EXIT 1 ELAPSED 1.492
```

#### red4b

[task-5a2z-red4b.log](task-5a2z-red4b.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_wire
```

```text
Ran 3 tests in 0.146s
FAILED (failures=3)
EXIT 1 ELAPSED 1.374
```

#### red5

[task-5a2z-red5.log](task-5a2z-red5.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_admin_reconcile_all_confirmed_boot_and_action_replay nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_bounded_open_discovery_and_typed_event_lookup
```

```text
Ran 2 tests in 0.315s
FAILED (errors=2)
EXIT 1 ELAPSED 1.840
```

#### red5b

[task-5a2z-red5b.log](task-5a2z-red5b.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_admin_reconcile_all_confirmed_boot_and_action_replay nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_bounded_open_discovery_and_typed_event_lookup
```

```text
Ran 2 tests in 0.302s
FAILED (failures=1, errors=1)
EXIT 1 ELAPSED 1.770
```

#### red6

[task-5a2z-red6.log](task-5a2z-red6.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.cmd.test_device_mutation_manage
```

```text
Ran 4 tests in 0.303s
FAILED (errors=4)
EXIT 1 ELAPSED 1.554
```

#### red6b

[task-5a2z-red6b.log](task-5a2z-red6b.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.cmd.test_device_mutation_manage
```

```text
Ran 4 tests in 0.400s
FAILED (failures=4)
EXIT 1 ELAPSED 1.697
```

#### red7

[task-5a2z-red7.log](task-5a2z-red7.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_network_mutation.NetworkMutationTest.test_public_wire_interface_attach_returns_vif nova.tests.unit.compute.test_pvs_mutation.PvsMutationTest.test_public_event_wake_uses_saved_scope_without_handoff
```

```text
Ran 2 tests in 0.604s
FAILED (errors=1)
EXIT 1 ELAPSED 2.088
```

#### red8

[task-5a2z-red8.log](task-5a2z-red8.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_new_lun_requires_rollout_gate_before_effect nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_late_worker_and_dropped_result_cannot_confirm nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_cancellation_recording_failure_preserves_original
```

```text
Ran 3 tests in 1.118s
FAILED (failures=1)
EXIT 1 ELAPSED 2.478
```

#### red9

[task-5a2z-red9.log](task-5a2z-red9.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_owned_connection
```

```text
Ran 22 tests in 10.991s
FAILED (failures=3)
EXIT 1 ELAPSED 12.377
```

#### wire-attach

[task-5a2z-wire-attach.log](task-5a2z-wire-attach.log)

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_device_mutation_v2.DeviceMutationV2ConductorTest.test_public_wire_complete_attach_and_duplicate
```

```text
Ran 1 test in 0.340s
OK
EXIT 0 ELAPSED 1.817
```

## Local delivery

Commit: `fc9f4b55af5c145e4da0cf6d19e134c27e5bfe7d` (`Close typed device dispatch and owned LUN native execution`), direct parent `4a4736572f8a77619e748218c58cd3a89d29f2aa`.37 files changed,2382 insertions,155 deletions. `git diff --cached --check` passed before commit; `git status --short` is empty after commit. Report/logs remain ignored (`git check-ignore` confirmed). No push or merge. Ready for root's independent full closure review; later feature/deployment gates remain open.
