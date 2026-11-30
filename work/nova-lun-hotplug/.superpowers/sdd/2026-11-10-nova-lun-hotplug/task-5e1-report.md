# Task5e1 implementation checkpoint — incomplete, not accepted

BASE: `1fe710bb5484e12afa41972f48d04e196bdafcef`.
Branch: `feature/lun-hotplug`.
Status: implementation confidence escalation to root. No local commit created.
All source edits listed below remain a draft in the working tree. No actual
API/RPC/native positive power route has been exposed. This is not a Task5e1
completion report or acceptance claim.

## Implemented and checked small foundation

Corrected existing `lifecycle_stop` placeholder task from `stopping` to the
actual Nova `POWERING_OFF` value `powering-off`, at both admission and receiver
state validation. Existing backstop/revocation test updated first.

Draft finite admission supports version2 stop/start/soft/hard requests through a
new `InstanceDeviceMutation.local_power_admit` classmethod and the existing
journal `begin`. Captures source vm/task/host/node/image/power state, original
admission counter, full saved topology, volume bindings, current boot rows and
latest succeeded PVS policy receipt in protected `action_receipts.local_power`.
All capture and initial task write remain within the admitting transaction.
The existing barrier has already advanced its counter; the saved source counter
is that resulting value minus one. No external I/O is performed there.

Four focused tests passed for this admission draft: stopped-start qualification
and read-only replay, distinct immutable soft/hard request, lifecycle-first and
LUN-first exclusion, task-write backstop. These use the real DB and OVO locally;
they do NOT yet demonstrate remote conductor serialization for the new method.

## Exact unfinished boundary

Root approved the intended `LocalPowerSession(lun_startup.Session)` shared
consumer direction, with explicit topology/bindings/source-binding accessors,
purpose-specific lifecycle OVO/DB actions and fixed source snapshot. No such
session or effect consumer has been implemented yet. The first accessor test
was written and observed RED; its implementation is pending.

The author escalated inability to confidently implement the complete actual
helper graph as one coherent unit. The concrete graph requiring a bound design:

* `LibvirtDriver._hard_reboot` calls `destroy`, which enters `_destroy` and
  `cleanup`/`_cleanup`; ordinary cleanup disconnects volumes, and `_destroy`
  retries after domain ID changes. A local invocation cannot inherit either
  behavior without exact source-domain/worker and resource accounting.
* `_create_guest_with_network` timeout/error branches can power off a created
  guest and enter `_cleanup`. They must preserve sticky uncertainty before any
  further power/storage effect, including after delayed native completion.
* `_get_guest_config` is not entirely a read-only preflight: console generation
  can call `serial_console.acquire_port` before final managed compatibility
  validation. Its use as preflight therefore needs an explicit bounded seam.
* Same-host firmware origin equality currently is not actual local loader/NVRAM
  access/ownership readiness. No new readiness producer was implemented.

This is a request to root to narrow the next source slice or reassign the full
actual-body implementation, not a request for user authorization or a change to
the mandatory matrix. All required positive rows remain required.

## Root-resolved soft fallback semantics

Root supplied primary-source analysis of libvirt shutdown and the selected QEMU
path. A successfully sent but unobserved ACPI/agent shutdown is UNKNOWN and must
not allow hard fallback. Native worker return and elapsed wait do not settle the
guest shutdown effect.

A qualifying positive fallback is a protected fresh KVM/x86 domain XML with ACPI
disabled and no configured QEMU guest-agent channel, before any shutdown send.
This is an explicit no-effect unsupported decision under the same admitted
request, not a mocked False, arbitrary libvirt error or a globally changed
Guest.shutdown implementation. Preserve existing default method selection when
ACPI or guest agent may exist. Actual on_poweroff semantics matter to successful
soft reboot proof. None of this native implementation is written yet.

Root references:
https://libvirt.org/formatdomain.html#hypervisor-features
https://libvirt.org/html/libvirt-libvirt-domain.html#virDomainShutdown
https://libvirt.org/html/libvirt-libvirt-domain.html#virDomainShutdownFlags
https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_driver.c

## TDD and exact executed evidence

All commands ran from `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug` with
the existing cached Python3.11 runner. No installs/network/native actions.

1. RED stop task:

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.db.main.test_device_mutation.DeviceMutationTest.test_lifecycle_stop_task_and_backstop > validation/task-5e1-red-stop-task.log 2>&1
```

Exit1: `Ran 1 test in 0.328s`, `FAILED (failures=1)`;
`MismatchError: 'powering-off' != 'stopping'`.

2. GREEN same command, output `validation/task-5e1-green-stop-task.log`.
Exit0: `Ran 1 test in 0.346s`, `OK`.

3. Appropriate stop-foundation covering selection:

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.db.main.test_device_mutation nova.tests.unit.compute.test_device_mutation_conductor > validation/task-5e1-stop-foundation-cover.log 2>&1
```

Exit0: `Ran 67 tests in 3.521s`, `OK`. This run preceded the subsequent
version2 local-power draft. It is not covering evidence for those draft edits.

4. At that stop-only state:

```sh
.venv/bin/python -m flake8 --isolated --select=E,F,W --ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/db/main/device_mutation.py nova/tests/unit/db/main/test_device_mutation.py
git diff --check
```

Both exit0, no diagnostic output. In-memory `compile(Path(path).read_text(),
path, 'exec')` on those two files printed `compile2: OK`. These checks are
explicitly not evidence for the later admission draft.

5. RED new finite admission:

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_local_power > validation/task-5e1-red-admission.log 2>&1
```

Exit1: `Ran 4 tests in 0.382s`, `FAILED (failures=4)`; expected missing OVO
`local_power_admit`, asserted before invocation to expose missing feature.

6. GREEN same command, output `validation/task-5e1-green-admission.log`.
Exit0: `Ran 4 tests in 0.440s`, `OK`.

7. RED shared accessor:

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_local_power.LocalPowerAdmissionTest.test_shared_startup_accessors_preserve_existing_request_contract > validation/task-5e1-red-accessors.log 2>&1
```

Exit1: `Ran 1 test in 0.245s`, `FAILED (failures=1)`; expected missing
Session.topology. No GREEN yet. Current working tree therefore contains this
known failing test and is not commit-ready.

Warnings: macOS capabilities shim (native syscalls explicitly unavailable),
missing import-only storage_client shim, existing pbr/distutils deprecation,
SQLAlchemy Inspector.from_engine migration deprecations and repeated Eventlet
support deprecation. RED failure logs also include existing policy JSON/default
rule warnings. No native or asynchronous scheduling proof is claimed.

## Manifest and self-review

Modified:

* `nova/db/main/device_mutation.py`: stop task correction plus draft local kinds,
  snapshot capture, state dispatch and whole-instance exclusion.
* `nova/compute/device_mutation_contract.py`: draft fixed request/handoff routing;
  generic native intent rejected for version2 local power.
* `nova/objects/device_mutation.py`: draft local_power_admit classmethod.
* `nova/tests/unit/db/main/test_device_mutation.py`: existing stop assertion.

New untracked source/test files:

* `nova/compute/local_power_contract.py`
* `nova/db/main/local_power.py`
* `nova/tests/unit/compute/test_lun_local_power.py`

Artifacts: this report, `task-5e1-work.md`, six raw validation logs named above.
No commits, no push/merge/deploy/activation, default flags unchanged.

Known draft defects requiring correction before retaining admission implementation:
OVO/service/RPC contract versions and strict old-peer tests are not extended;
new hard-reboot state allowlist must align actual Nova paused/suspended states;
generic revoke/finish/reconcile must explicitly reject/handle new lifecycle
kinds; shared accessor test intentionally remains RED; changed-path style and
full draft verification are pending. Source may be retained as a draft or
reverted by its next author; no partial source acceptance is requested.

Actual producer/receiver/body matrix: stop/start/soft/hard API integration,
wire authority, actual receiver claim, native settlement, source-run binding,
future policy application including clear, firmware readiness, shares,
metadata/task transitions, final atomic boot publication, compatibility version
checks and required full success/failure tests remain UNIMPLEMENTED. Task5e1,
whole5e and later5f/g/h/6/7 remain incomplete.
