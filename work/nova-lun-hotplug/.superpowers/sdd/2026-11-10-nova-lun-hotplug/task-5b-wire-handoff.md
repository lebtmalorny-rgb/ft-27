# Final5a2z predecessor for startup integration

Complete final5a2z is independently accepted through
`3907da947711f514b7fd375f9e8aba90bad868f7`: full production review atfc9f4b5
and targeted approval of permanent actual-core FC connect loss. No Important
finding remains. Root's5b source release is in `task-5b-brief.md`.

## Exact accepted source interfaces

- Service71, compute RPC6.7, InstanceDeviceMutation VERSION/MIN_VERSION1.7,
  hash `1.7-e8998af42a94d2b610ae95e55b40d105`; independent storage1/2/3,
  network1 and PVS1 support. Both `[compute] device_mutation_enabled` and
  NEW-LUN `enable_lun_hotplug` default false. Consume final wire qualification,
  not a service number as capability proof.
- `compute.device_mutation_wire.selected(service, attribute)` chooses the production
  facade; fixed packet validation and `receive` reload authoritative journal
  input. Manager exposes `require_device_mutation_contract`,
  `execute_device_mutation` and `wake_device_mutation_event`. Wake remains a
  saved-event hint, with no owner or fabricated ordinary handoff.
- `compute.storage_mutation.reject_untracked(context, instance_uuid)` rejects
  an untracked call when the device gate is active; with the gate off it still
  requires no protected ordinary work and no topology. This is a rejection
  backstop, not startup admission, and cannot authorize first-LUN races.
- `compute.mutation_native.NativeControl()` initializes only an original-native
  mutex and local lifetime/worker/uncertainty state. Its methods are
  `check_native`, `native_call`, `_run_native_helper`, `worker`,
  `mark_incomplete`, `require_settled`. It supplies no DB/RPC/owner/grant
  authority by itself. Ordinary `_AttachInvocation` retains its typed receipts
  and creator-thread RPC; core `_ConnectionInvocation` binds real LUN winning
  dispatch. Construct genuine startup authority under the new fixed5b journal
  contract, never fake either existing constructor from a saved record.
- Existing atomic descriptor completion remains in the accepted device
  mutation repository/OVO/DB finish paths. Managed topology stays exclusive;
  unmanaged target-specific merging is preserved. No competing finish routine.

## Concrete evidence to reuse

`task-5a2z-report.md` gives exact source/test names and command inventory:

- `DeviceMutationV2ConductorTest.test_public_wire_complete_attach_and_duplicate`
  and `test_public_wire_cdrom_complete_attach` use actual LibvirtDriver attach,
  fresh owned factory and serialized SQL-disabled compute receiver.
- Public swap, snapshots, interface attach/detach and PVS share/event tests
  exercise their fixed wire consumers. Use named fixtures from that report;
  no broad repeated predecessor validation.
- `LunOwnedConnectionTest.test_process_exit_retains_dispatched_without_reconstructed_scope`
  uses actual FC core execution, task-owned file SQLite and child os._exit(73)
  before confirmation. Reopening proves retained DISPATCHED and no new native
  scope/send. Reuse this for startup death evidence.
- `LunExecutorTest.test_keyboard_interrupt_records_unknown_without_replay`
  separately covers in-process cancellation. The older readiness suggestion
  of KeyboardInterrupt retaining DISPATCHED is superseded.

The ordinary attach receiver preloads flavor and resets recursive changes
immediately after its fresh authoritative load, before helper effects; network
already had that boundary. Strict metadata-only receipt fields remain intact.
Do not weaken them to accommodate fresh/lazy embedded-object dirty defaults.

## Startup-specific obligations remain yours

Use the complete5b brief and root dispositions for fixed classify/admit actions,
early metadata guard, real child mount owner and CURRENT/pending durable mount
enumeration before `_set_host_enabled → host_up`, including reconnect.
The PVS `restore_owned`, `restore_pending` and transactional mapping-status
subwriter are already concrete. Enumerate current ownership, not all historical
confirmed mounts; an empty singleton or ismount is not settlement.

Freeze the protected original-source cleanup envelope/consumer for later5e/f/g/h
producers before target ownership changes. No current-target BDI reconstruction
or arbitrary native-plan API. Follow the brief's local-use versus distinct-host
same-WWID distinction. Full user lifecycle, target orchestration, migration/HA
and recovery remain their assigned later tasks.

Retain the named qualification limitation: custom BaseException in a nested
installed FC callback exceeded60s; liveness remains inconclusive. Enclosing
cancellation, local worker counters and process-death tests do not establish
remote effect retirement. Source tests are not Linux/SAN/guest/HA acceptance.
