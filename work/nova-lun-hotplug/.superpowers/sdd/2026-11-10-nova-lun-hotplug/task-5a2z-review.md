# Task5a2z independent scoped review

Reviewed base `4a4736572f8a77619e748218c58cd3a89d29f2aa` to HEAD
`fc9f4b55af5c145e4da0cf6d19e134c27e5bfe7d`, using the supplied complete
37-file review package. This is a Task5a2z gate, not whole-branch acceptance,
feature activation, deployment qualification, or acceptance of later tasks.

## Verdicts

- **Spec compliance: Approved for this task scope.** The concrete wire,
  retained native execution and ordinary administrative disposition are
  implemented. One missing committed regression was investigated with the
  narrowly permitted reviewer probe below; it passed.
- **Quality: Approved with one Minor test-coverage follow-up.** No Critical or
  Important correctness finding was established in the reviewed range.

Root owns final scope acceptance and downstream release. Both feature gates
must remain false pending the mandatory integration and qualification work.

## Findings

### Minor M1: retain the FC connect reply-loss case in the committed suite

Evidence: `nova/tests/unit/compute/test_lun_owned_connection.py:187` covers
actual iSCSI connect reply loss; `:259` and the following test cover actual
FC/iSCSI disconnect loss. The new actual-core suite has no corresponding FC
connect first-command reply-loss test. The native handoff explicitly calls
for every protocol/direction. Ordinary shared-adapter coverage and the old
core factory peer are not that same composition.

A single focused reviewer probe used the existing real-core fixture with
`prepare_connector('fibre_channel', lost=True)`. It passed: exactly one native
attempt, `UNKNOWN`/`needs_reconciliation`, sticky uncertainty, zero outstanding
workers, BDM retained, no attachment deletion, and duplicate execution created
neither another scope nor another command. Therefore this is a durable
regression-coverage omission, not an observed FC safety failure or a blocker
on this source gate. Add that case to the maintained suite when addressing
review follow-ups.

## Spec checks and strengths

- `nova/compute/device_mutation_wire.py:124` resolves stored kind plus a fixed
  step to the accepted receiver. It validates token/generation and current,
  supplied and admitted host/project before dispatch. The transport accepts no
  arbitrary executable handler or native plan. RPC 6.7, service 71 and OVO 1.7
  are consistently advanced; lossy downgrade is refused.
- The RPC facade preserves reserve/NIC-attach call semantics and final
  storage/NIC-detach/PVS cast semantics. Snapshot selectors now reach the same
  production facade. The public disk/CDROM tests reach real libvirt attach
  and guarded metadata save rather than only a substituted attach helper.
- The independent default-false device gate selects ordinary production
  routing. Qualification includes installed adapter contracts and the PVS
  extension seam. First-LUN admission requires API and compute qualification;
  a service version alone is insufficient. Retained receivers remain usable
  with the gate off, while untracked entries reject retained tokens/topology.
- Trusted-event wake reloads host-bound saved event input and calls WAITING
  admission. It does not create ordinary handoff authority. Boot replacement
  remains local receipt-backed policy; no artificial native boot step exists.
- `nova/compute/lun_hotplug.py:364` constructs the connection scope only after
  winning dispatch and retains the exact dispatch through helper settlement,
  observation and confirmation. `_ConnectionInvocation` binds operation,
  instance/project/host, owner/generation, phase/revision and sealed intents.
  Durable authority checks remain on the owner native thread.
- `nova/compute/mutation_native.py:82` rejects unsettled or uncertain helper
  completion. Shared state uses short original-native mutex sections without
  RPC, lazy object loads or native I/O. Ordinary invocation retains its
  existing owner-thread RPC restriction and typed local receipts.
- Both core connect and disconnect use the owned FC/iSCSI factory. Exact
  connection intent, removal prerequisites, physical selected-device absence,
  domain absence and the later LUN transport-absence check are preserved.
  Literal `True` is now required from the physical-absence proof.
- Cancellation poisons live native authority, attempts durable UNKNOWN
  recording and preserves the original BaseException if recording fails.
  The actual subprocess exit fixture separately proves retained DISPATCHED;
  transport-waiter timeout does not cancel the still-running winner.
- `nova/db/main/device_mutation.py:1217` requires the complete CONFIRMED phase
  set and protected output hashes before ordinary reconciliation. Open work
  uses the existing transactional `finish` invariants. Already-succeeded lost
  replies require the saved completion to agree. Stable action inputs are
  hashed and replayed; UNKNOWN cannot be released by this surface.
- `nova/cmd/device_mutation.py` has explicit cell/instance/project/token
  binding, bounded query-side pagination, sanitized output and fixed errors.
  Cancel retains confirmed resources, and expected owner is an explicit retry
  input rather than being re-derived after revocation.

## Review method and evidence

Read the task review brief first, then the closure brief, native/admin/PVS
handoffs, parent route checklist and completed author report. Applied separate
spec-compliance and quality passes. Read the full supplied diff once in
contiguous bounded chunks, including all changed tests and documentation.
No source/test/index/HEAD/branch/dependency/native/cloud/power change occurred.
No child agent was used. This ignored review is the only file written.

Focused outside-diff reads were limited to these named risks:

1. New bounded `list_open` default silently truncating an execution/admission
   consumer: searched its compute/DB/OVO callsites; no such consumer found.
2. Administrative reconciliation bypassing typed invariant or using an
   incomplete phase chain: checked the fixed FLOWS/output contract and the
   existing `finish` branches. These use confirmed outputs and typed invariant
   checks, not an administrative SQL-release shortcut.
3. Fresh native authority or worker settlement being lost by extraction:
   checked the bounded `check_guard` function omitted from the diff context
   and the existing iSCSI worker wrapper. Guard reloads durable state; the
   wrapper retains progress settlement and sticky uncertainty.
4. Actual FC connect loss composition: inspected the small runner entry seam
   solely to run the one in-memory reviewer probe below without changing tests.

Root supplied verified clean exact HEAD/full-range whitespace check, raw
completed group tails and report provenance. These were not rerun: storage
212, network/PVS 166, LUN surface 164, wire/admin 206, native/cancellation 27,
additional guards 5 (780 selected cases); supplementary 4+4+1 overlap those
groups. Root also verified all 36 changed Python paths with the established
E/F/W selection (current 0, baseline 0) and compilation. No broader suite,
documentation build or Linux integration test is claimed.

The reviewer probe was run once under a 45-second subprocess limit, using
the existing validation runner's import setup with `unittest.main` suppressed,
then adding this method in memory to `LunOwnedConnectionTest`:

```python
def probe(self):
    self.prepare_connector('fibre_channel', lost=True)
    op = self.admit()
    self.assertEqual('needs_reconciliation', self.execute(op)['status'])
    self.assertEqual('UNKNOWN', self.operation(op)['phases']['connect'])
    self.assertEqual(1, len(self.commands))
    self.assertTrue(self.native_scopes[0].uncertain)
    self.assertEqual(0, self.native_scopes[0]._workers)
    self.assertNotIn('attachment_delete', self.events)
    self.assertIsNotNone(self.bdm())
    before = list(self.commands)
    self.execute(op)
    self.assertEqual(before, self.commands)
    self.assertEqual(1, self.factory.call_count)
```

Result: `Ran 1 test in 0.698s`, `OK`, child `PROBE_EXIT 0`. Bytecode disabled;
only existing deterministic native/cloud peers and temporary test databases
were used. This was not a rerun of any supplied suite or a native host test.

## Warnings and explicit uncertainties

- Completed-run noise reported by root/author consists of pbr/distutils,
  Inspector.from_engine and Eventlet deprecations. Root's nine-log scan found
  no ERROR/Traceback in completed logs. The reviewer probe showed the explicit
  macOS native-syscall/VSBD import-only notices and ordinary periodic-task INFO.
  These notices are qualification limits, not runtime acceptance.
- Interrupted aggregate runs, fixture failures and corrected earlier failures
  are not passes. The 60-second custom BaseException experiment inside an
  installed nested FC callback remains inconclusive for callback liveness.
  Enclosing-helper cancellation and real subprocess death do not answer that
  distinct question. It remains a named qualification risk for root to track.
- Later 5b–h remain mandatory: startup enumeration/admission and reconstruction
  before host-up, lifecycle owners/child intent/transactional receipts, native
  cleanup boundaries, same-cell migration target qualification and cross-cell
  refusal. This diff does not establish those bodies or their acceptance.
- Task6 must still complete the distinct LUN HTTP recovery and packaged
  Keystone client positive cases. Ordinary nova-manage dispositions are not
  remote UNKNOWN recovery or a substitute for that work.
- Task5c/7 must qualify real host/backend signatures and semantics, shared
  mount principals (including NFS exclusive-host and held CephX final-deny
  limitations), unsupported managed-LUN capacity extension and operator
  guidance. WAITING/admission/native-worker tests do not prove deployed HA.
- Real broker/conductor behavior, Linux/QEMU/libvirt, SAN, guest behavior,
  Cinder/Neutron/Manila and hardware fencing remain unqualified here. etcd or
  Masakari/Ironic architecture is not proof of effect settlement. No hotplug
  or recovery path gains permission to power, reboot, reset or pause guests.
