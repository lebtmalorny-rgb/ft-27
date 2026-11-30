# Task5a2i review

## Spec Compliance

- ❌ Issues found: the invocation scope is not safe across native threads under normal Nova eventlet patching (`nova/compute/device_mutation.py:50`), and the new canonical snapshot cannot round-trip USB device addresses (`nova/virt/libvirt/device_mutation.py:39`, `:194`). Both contradict this common unit's worker/canonical-descriptor contract; fixes are required before approval.
- ✅ Scope otherwise matches the authorized internal package: flow2 request/reservation semantics, OVO1.1 refusal, real reservation helper, retained-grant BDM checkpoint, actual explicit/finally save seam and atomic descriptor finish. Public storage/NIC/PVS/admin orchestration and service71/RPC6.7 are correctly absent. Evidence: `nova/compute/device_mutation_contract.py:65`, `nova/objects/device_mutation.py:17`, `nova/compute/manager.py:8076`, `nova/db/main/device_mutation.py:593`, `nova/virt/block_device.py:42`, `nova/db/main/device_mutation.py:737`.
- ⚠️ Cross-task check for controller: storage must still establish the UUID-lock orchestration, trusted CI-to-source/attachment mapping, actual live/config observations, nested native retry/cleanup control, and settled worker completion before confirm. The pure verifier accepts an explicit trusted source; the common DB validates hash/resource linkage rather than deriving native truth (`nova/virt/libvirt/device_mutation.py:134`, `nova/compute/device_mutation_contract.py:282`, `nova/db/main/device_mutation.py:549`). Those dependencies are not findings of missing implementation in this unit.
- ⚠️ The ordinary read-only disk boundary is accurately disclosed: `disk_attach` requires readonly exactly for CD-ROM and rejects ordinary disk XML carrying `<readonly/>` (`nova/virt/libvirt/device_mutation.py:151`). Storage must resolve or explicitly qualify this boundary before claiming complete old disk semantics. Existing public helper behavior is not switched to this primitive here.

## Strengths

- Immutable dispatch authority is retained through a bounded one-checkpoint chain, with explicit R/R+1 linkage, full receipt hash, exact output identities and parent receipt linkage; arbitrary later CAS cannot satisfy it (`nova/compute/device_mutation_contract.py:244`, `nova/db/main/device_mutation.py:425`, `:444`). The writer rechecks current owner/state/resource/preimage and atomically commits only CI/size plus receipt; exact replay checks current BDM output (`nova/db/main/device_mutation.py:593`).
- Receipt observation cannot create another scope or restart its helper. Lost dispatch and checkpoint reply tests distinguish no execution from sticky uncertainty; errors preserve a committed checkpoint and skip destructive modern-helper cleanup (`nova/compute/device_mutation.py:27`, `:87`, `nova/tests/unit/compute/test_device_mutation_v2.py:247`, `:393`, `nova/virt/block_device.py:709`, `:738`).
- Reservation preserves real legacy candidate selection/defaults, including ignored libvirt requested names, while flow2 retains the original request separately. The authoritative API return host is carried only through flow2 handoff and checked on return (`nova/compute/manager.py:8076`, `nova/compute/device_mutation.py:203`, `nova/db/main/device_mutation.py:327`, `nova/tests/unit/compute/test_device_mutation_v2.py:330`).
- Actual conductor/object compatibility is tested, and the real save seam intercepts both explicit and finally saves without a global OVO monkeypatch (`nova/tests/unit/compute/test_device_mutation_v2.py:230`, `nova/virt/block_device.py:42`, `:825`).
- Managed finish validates the current BDM/local receipt and baseline before changing only the added descriptor and topology revision. Rollback and exact terminal replay coverage are substantive (`nova/db/main/device_mutation.py:549`, `:737`, `nova/tests/unit/db/main/test_device_mutation_v2.py:273`). No native call was added within a DB transaction in the reviewed changes.

## Issues

### Critical

- None identified in this task-scoped review.

### Important

1. **Native-thread contention breaks the invocation scope lock.** `nova/compute/device_mutation.py:50` constructs `threading.RLock`, but Nova normally patches threading (`nova/monkey_patch.py:48`). This becomes an eventlet lock; it cannot hand ownership between the compute greenlet and an original native thread. A focused reproduction using the actual `_AttachInvocation` and normal runner bootstrap holds the scope lock, starts an original `threading.Thread` reading `scope.snapshot`, then releases the lock. Eventlet raises `greenlet.error: Cannot switch to a different thread`; the native worker remains blocked. This can strand worker accounting/local writes and prevents reliable settlement. The supplied worker test uses only `eventlet.GreenPool` (`nova/tests/unit/compute/test_device_mutation_v2.py:274`), so it does not answer this case. Provide synchronization/marshalling explicitly safe for the supported green/native worker boundary, retaining once-only authority; merely substituting a blocking OS lock around yielding conductor RPC can deadlock greenlet execution. Add a focused contention test spanning the actual worker boundary. This is a defect in the promised common scope, not a request to implement downstream native adapters.

2. **Canonical USB addresses are not serializable back into the address parser.** `nova/virt/libvirt/device_mutation.py:39` and `:194` turn `lun._semantic_address` directly into persisted descriptor attributes. For a valid USB `port="1"`, that helper's comparison representation contains the tuple string `"(1,)"` (`nova/virt/libvirt/lun_topology.py:135`); `_address` expects dotted numeric components (`nova/virt/libvirt/lun_topology.py:87`). Thus capture produces `{'bus': '0', 'port': '(1,)', 'type': 'usb'}`, and later `_same_device` or `validate_delta` rejects even an unchanged USB tablet when an unrelated PCI disk is added. USB ordinary disks likewise cannot complete. The new test covers a USB **controller's PCI address**, not a USB-addressed endpoint (`nova/tests/unit/virt/libvirt/test_device_mutation.py:119`). Introduce a canonical serialized address representation that round-trips USB ports (`1`, `1.2`, etc.) and use it consistently in snapshot, saved snapshot, port handling and delta validation; add endpoint and nested-port fixtures.

### Minor

- Verification output is not pristine: retained broad/final focused logs contain distutils, SQLAlchemy Inspector and oslo_concurrency eventlet deprecation warnings (`task-5a2i-regression-final.log:6`, `:8`, `:10`; `task-5a2i-green8.log:5`, `:7`, `:9`, all under this report directory). The implementer accurately discloses them as existing warnings. Track a baseline-aware runner/dependency cleanup; these are not presented as introduced source defects or a reason to rerun broad suites here.

## Checks and evidence

- Reviewed supplied `review-7a221ea..d84cb72.diff` completely in nonoverlapping ranges 1–430, 431–900, 901–1370, 1371–1840, 1841–2270 and 2271–2609. Base `7a221ea899e2dd735d7b1734e198238c8319ece9`, head `d84cb72a54626d92affae1e593faaee9d20100b5`. No git rederivation, suite rerun, source/index/HEAD change, dependencies, native storage or cloud action.
- Focused outside-diff integration check **canonical descriptor round-trip/occupancy**: inspected `nova/virt/libvirt/lun_topology.py:1–350`, including `_snapshot`, `_address`, `_semantic_address`, `_same_device` and controller handling. Addressed PCI/USB controllers are present in the device map, so no separate controller-address collision omission was found; USB tuple serialization yielded Important finding 2.
- Focused outside-diff integration check **scope synchronization under production patching**: inspected `nova/monkey_patch.py:24–78` and the bootstrap at `validation/run-unit.py:1–70`. Normal thread patching is enabled; the green/native contention reproduction yielded Important finding 1. No tpool synchronous shim was enabled.
- Focused reported-output check: searched only warning lines in the retained final regression and green8 logs. Did not rerun the reported 685/97 tests. Their results remain implementer-provided evidence; full Nova, native asynchronous libvirt/Cinder and MySQL/PostgreSQL acceptance are not claimed.
- Two new narrow pure/local reproductions ran with `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python`. The first direct import hit the existing macOS `prctl` import limitation; both successful reproductions then used the existing runner bootstrap below, with `unittest.main` patched out so **zero existing tests** ran. Only fail-closed macOS capabilities and import-only storage_client shims were used.

```python
import runpy
from unittest import mock
with mock.patch('unittest.main'):
    runpy.run_path('validation/run-unit.py')
```

- USB reproduction after that bootstrap: capture a minimal valid x86_64 KVM domain containing `<input type="tablet" bus="usb"><address type="usb" bus="0" port="1"/></input>` with config-only observations; pass a noncolliding PCI `disk:vdb` descriptor to `validate_delta`. Observed tuple-string port and `DeviceMutationConflict`; no DB/native action involved.
- Thread reproduction after that bootstrap:

```python
import eventlet
from eventlet import patcher
from nova.compute.device_mutation import _AttachInvocation
native = patcher.original('threading')
scope = _AttachInvocation(None, {'id': 'test'}, {}, {})
entered, finished = native.Event(), native.Event()
def read_snapshot():
    entered.set()
    scope.snapshot
    finished.set()
scope._lock.acquire()
thread = native.Thread(target=read_snapshot, daemon=True)
thread.start()
eventlet.sleep(0.05)
assert entered.is_set() and not finished.is_set()
scope._lock.release()
eventlet.sleep(0.2)
print(finished.is_set())  # False; hub logs cross-thread greenlet.error.
```

## Assessment

**Task quality: Needs fixes.** The bounded receipt and atomic completion design is sound in the reviewed diff, but the common scope and canonical address implementation each fail a concrete required case. Fix these two issues and narrowly re-review their regressions; keep the stated downstream/native qualification boundaries intact.
