# Task5a — durable mutation admission, first implementation briefs

Status: READ-ONLY PREPARATION. Task4b is the sole source writer. No source,
tests, suites, dependencies, child agents, commits or remote actions were used
for this preparation. Inspected HEAD `64a5151644bb31ba661baf81e8c8678c8d821d34`;
read final Task4a report including review fixes and Task6 preparation, especially
no-inflight revocation, phase_results and hidden ordinary retries. Implementation
requires the fresh independently reviewed Task4b base and explicit release.

Task5a is split into **5a1 foundation** and **5a2 actual wiring**. This is one
logical acceptance unit from task-5-preparation.md, not a new eight-task plan.
Neither foundation alone nor mocked admission proves ordinary/LUN exclusion.
Task5b-h and every accepted lifecycle/adoption/migration/HA obligation remain.
No activation gate may be relaxed after only5a1 or only selected5a2 entrypoints.

Read in order:

1. [task-5a1-brief.md](task-5a1-brief.md): exact cell schema, internal instance
   CAS, OVO/phase/owner methods, local writes, cancellation and separate-session
   foundation tests.
2. [task-5a2-brief.md](task-5a2-brief.md): API/compute/native wiring, named PVS
   operations, retries/cleanup, late-event handling and real integration tests.

## Controller decisions incorporated

- Sparse per-invocation ordinary records preserve unmanaged concurrency;
  existing instance task states still govern lifecycle admission. First LUN
  admission must see every previously admitted ordinary mutation.
- Use an internal monotonically increasing instance admission-generation column
  and a real compare-and-increment UPDATE. No no-op UPDATE or sqlite
  SELECT FOR UPDATE assumption. This generation serializes admission; it is
  not every active ordinary token's owner generation.
- Every native effect obtains a single durable send grant. Atomic logical
  revocation only works with no unresolved grant. Lost responses and native
  UNKNOWN retain records; show/reconcile offers concrete cancellation and
  completed-receipt positives, never SQL-only clearing or fabricated settlement.
- Protect outputs needed later in append-only phase_results committed with
  confirmation. Ordinary records share Task6 evidence semantics without being
  inserted into VolumeHotplugOperation or becoming a generic workflow system.
- Token-aware Cinder/Neutron/libvirt effects must not inherit hidden retry or
  unconditional cleanup. Preserve unrelated shared-client/legacy behavior.
- Completed HA keeps its existing operational fencing policy. Nova does not
  call fence(); cached Ironic data cannot authorize UNKNOWN takeover.

## Specific review choices before source release

The briefs choose service71/RPC6.7 and new InstanceDeviceMutation OVO1.0 for
the new distinct guard contract, conditional on those slots remaining free at
the reviewed4b base. The instance generation stays DB-internal. These are
explicit versioned choices, not a silent extension of service70's protection.

A small admin-only `nova-manage device_mutation` surface is approved for5a2
for show/reconcile/cancel of these internal ordinary tokens, taking exact
cell/instance/token and expected revision. It does not change Task4a public
ordinary responses or tenant operation GET. No generic
tenant recovery API or native evidence payload is proposed.

Controller also approved these bounded integration choices:

- Event handlers already receive completed external changes. The brief retains
  a trusted pending-event row and retries admission later, instead of dropping
  VIF-deleted/volume-extended events on guard conflict. It uses this same table
  and existing compute periodic framework, not a separate scheduler platform.
- Task5a2 must run successful ordinary managed hotplug through atomic descriptor
  finalization. This necessarily implements the small completion hook shared
  with5b;5b still owns complete startup/bypass integration and its independent
  acceptance. Deferring that hook would let5a2 release stale topology.

Keep5a2 bounded by whole-helper unresolved grants plus narrow token-scoped retry/
cleanup controls wherever complete successful helper semantics support them.
Do not require a separately recoverable phase for every native subcall. Do not
build unused share/PCI/boot-order writers in5a1; add exact validators with their
real5a2 consumers. This retains all acceptance obligations.

Remote native request settlement still has no universal provider. A blocked
uncertain token with a safe reason is an intentional supported state, not a
claim of full recovery. Every positive cancellation/finalization case in the
brief must work without manual SQL, and all unresolved work remains visible.
