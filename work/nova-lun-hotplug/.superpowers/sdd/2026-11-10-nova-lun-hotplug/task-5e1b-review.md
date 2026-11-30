### Spec Compliance

- ❌ Issues found. The clean-stop deadline can be exceeded before the first off observation and still produce a confirmed result (`nova/virt/libvirt/local_power.py:225`). The stop fingerprint includes a documented output-only QGA channel state which changes across running-to-inactive XML (`nova/virt/libvirt/local_power.py:148`). Required actual ordinary encrypted/NFS sibling positives are absent (`nova/tests/unit/compute/test_lun_stop.py:811`). See I1–I3.
- Review scope: exact BASE `294ff14ec84b56dedd286ebf203aaf5d45b34603` through HEAD `70cad6746569474e36eb00e7bc50685004168352`; all 2,448 lines of `.superpowers/sdd/review-294ff14..70cad67.diff` read once to EOF in bounded chunks. Brief, decisions, boundary preparation, accepted 5e1a handoff/report and complete implementer report were read. This is one task review, not whole-branch acceptance.
- ⚠ Deployment qualification remains outstanding: the fixed source profile and local lock do not establish installed/vendor compatibility, all-writer exclusion, queue drainage, daemon-restart exclusion, or physical I/O/cache durability (`nova/virt/libvirt/local_power.py:5`; `task-5e1b-report.md:110`). This is an explicit required Task7 gate, not an inferred code defect or evidence of deployed exclusion.
- ⚠ First-LUN admission ordering, original source-generation enforcement, defaults, and other lifecycle/restore/detach invariants span unchanged predecessor code. The diff consumes those contracts but does not independently re-prove them (`nova/compute/lun_local_power.py:33`; `nova/db/main/local_power.py:125`; `task-5e1a-final-handoff.md:18`). Root must retain the accepted predecessor evidence and the later whole-branch/runtime gate.

### Strengths

- `nova/compute/lun_local_power.py:28` probes actual wire/driver support before admission/action writes, uses the private finite admission contract, and carries exact token/handoff generation. `nova/compute/rpcapi.py:1475` retains cast/call selection and rejects downgrade rather than dropping authority.
- `nova/compute/lun_local_power.py:85` validates the receipt, holds external UUID exclusion, claims once, and returns already-owned/closed history without replay. Actual decorated manager and direct driver gates are present (`nova/compute/manager.py:3448`; `nova/virt/libvirt/driver.py:4718`).
- `nova/db/main/local_power.py:188` persists the next fixed intent before execution. `nova/db/main/local_power.py:245` verifies all typed phase results and commits share status, VM/power/task state and terminal receipt atomically. The mixed-share rollback test exercises the real writer (`nova/tests/unit/compute/test_lun_stop.py:681`).
- `nova/virt/libvirt/local_power.py:210` selects one shutdown/destroy or an already-off no-send path and does not call legacy recursive destroy/storage cleanup. Serial, CPU and shares follow the domain result, with typed best-effort CPU results (`nova/virt/libvirt/cpu/api.py:175`) rather than treating legacy None as success.
- `nova/tests/unit/compute/test_lun_stop.py:575` and `:605` exercise committed dispatch/finish reply loss through SQL-disabled conductor; `:867` checks that conductor RPC is outside native subcalls. `:829` directly protects against unowned lazy NUMA migration. These are meaningful boundary tests, not success-only power_off mocks.

### Issues

#### Critical (Must Fix)

- None established in this bounded review.

#### Important (Should Fix)

- **I1 — First off evidence may arrive after the clean deadline and still authorize completion.** `nova/virt/libvirt/local_power.py:225–234`: the deadline is checked before `_scope(scope)` and `scope.native_call(self.observe)`, but `contract.off(current)` immediately breaks the loop without another monotonic check. Either the owner/conductor check or the native observation can block past the deadline. The result then becomes `clean_observed_off`, allowing serial/CPU/share work and final STOPPED even though timely clean completion was never observed. This violates the brief's timeout→UNKNOWN rule. The existing late-shutdown-return test (`nova/tests/unit/compute/test_lun_stop.py:726`) covers a delayed send return, not a delayed observation/authority read.
  - Focused evidence: executing the exact `Stop.run` AST from the reviewed diff with a five-second timeout and the first off witness arriving at time ten returned `clean_observed_off`. The probe used only fake clock/scope/native peers and performed no DB/native/network operations; exact command is under Checks.
  - Required correction: check the clean deadline after the potentially blocking authority/observation boundary and before accepting the off witness. On expiry retain DISPATCHED/UNKNOWN and perform no later children. Add actual stop-path tests for delayed owner/read-only native observation, asserting one shutdown, zero destroy, no serial/CPU/umount/finish and no replay on duplicate.

- **I2 — A documented runtime-only QGA state is included in the immutable stop fingerprint.** `nova/virt/libvirt/local_power.py:148–151`, `:230–234` and `:197–201` reuse `_devices_digest` for both live/persistent XML and require the resulting layout hash to remain exactly equal after stop. The unchanged normalizer copies channel target attributes verbatim (`nova/virt/libvirt/lun_hotplug.py:107–150`); it removes generated aliases, runtime interface target and PTY fields, but not `<channel><target state=...>`. Thus an otherwise accepted active QGA channel with `state='connected'` or `state='disconnected'` loses that output-only state in inactive XML, changing the before/after hash and rejecting a normal successful stop. Ordinary QGA support must not become an accidental managed-stop prohibition.
  - Primary semantics: root independently verified the official [libvirt channel documentation](https://libvirt.org/formatdomain.html#channel), lines 4892–4895 in its current fetched text: virtio channel target `state` is output-only in active XML since libvirt 1.2.11, with connected/disconnected values; `org.qemu.guest_agent.0` identifies QGA. This primary excerpt was supplied to the reviewer; the reviewer made no network call. Local Nova's persistent QGA XML fixture has target type/name without state (`nova/tests/unit/virt/libvirt/test_config.py:2104–2116`). The cited behavior predates the pinned libvirt10 profile.
  - Required correction: use narrowly qualified stop normalization/comparison for this output-only channel target state. Keep target name/type/address, persistent channel configuration, source identity and disk/backend fingerprints exact. Do not broadly omit channel sources: automatic source-path generation, if supported, needs its own provenance/equivalence proof. Add a real stop consumer positive where active QGA state is present and disappears after raw SHUTOFF/inactive; keep negative controls for changed persistent channel identity/source and ordinary disk backend.

- **I3 — Mandatory ordinary encrypted/NFS disk sibling positives are missing from the actual stop path.** `nova/tests/unit/compute/test_lun_stop.py:811` supplies the RBD sibling positive, but the complete new test file has no ordinary encrypted-volume or NFS-backed-volume stop positive. The NFS share unmount case at `:493` concerns ShareMapping/mount cleanup and cannot stand in for an ordinary disk/BDM. The report explicitly leaves NFS/encryption compatibility to existing source/later qualification (`task-5e1b-report.md:65–76`). That does not satisfy the dispatch's mandatory ordinary-sibling positive requirement or demonstrate that the new stop-only full XML checks preserve those supported configurations (`task-5e1b-decisions.md:78–85`).
  - This is a missing mandatory positive-proof requirement, not a demonstrated encryption/NFS rejection in the implementation. The smallest closure is two bounded real-body fixtures: one ordinary encrypted disk and one NFS-backed volume beside the existing managed LUN, reusing the actual stop path and faking only external peers.
  - Required correction: add those actual API/RPC/decorated-manager/native stop positives. Assert unchanged BDM/attachment/CI/frontend/backend identity, exactly one appropriate power send, no reconnect/disconnect/rebuild, and final confirmed stop. Keep these distinct from runtime/SAN acceptance, which still belongs to Task7. No new ordinary backend-to-CI regeneration adapter is requested by this finding.

#### Minor (Nice to Have)

- **M1 — Reported validation output is not pristine.** `task-5e1b-report.md:158–164` records macOS capability and import-only storage_client shims, synchronous TPOOL, Eventlet/pbr/distutils/SQLAlchemy Inspector deprecations, JSON/redundant policy warnings in failing output, and expected DeviceBusy warnings. Preserve those warnings as explicit findings; do not relabel the runs warning-free. Where practical, assert/capture the intentionally exercised DeviceBusy warning and separately track legacy deprecations. Synchronous TPOOL and import/native shims are evidence limits, not asynchronous/native proof.

### Cross-task and validation findings for root

- ⚠ **Unresolved whole-branch validation failures, not proven new regressions:** `task-5e1b-report.md:122–150` reports 264 tests, 263 passing and one error in `LibvirtConnTestCase.test_destroy_timed_out`, plus an interrupted `ComputeTestCase.test_stop` terminate-cleanup deadlock. The report attributes them to unchanged delete authority/UUID-lock reentry, but no independent BASE execution was supplied or run. The code-quality verdict here does not declare those failures harmless; root must retain the exact failing selectors/logs as mandatory delete/final-gate work. Reassigning the work does not make the covering selection pass.
- ⚠ The reported 53-test stop run plus separate one-test and two-test controls cover the final 55 methods across runs, not a single 55-test execution (`task-5e1b-report.md:136–141`). The 15-path static result is supplied evidence (`:152–156`), not independently rerun evidence. No acceptance claim is made from the focused review probe.
- ⚠ Shared mount reconstruction, attachment preservation on all predecessor failure paths, actual backend lock scheduling/Galera, and native worker scheduling beyond synchronous fixtures require their existing cross-task evidence and later qualification (`nova/db/main/startup.py:478`; `task-5e1b-report.md:110–119`, `:158–164`). No source/database/git/tool suite was broadened to re-audit them.

### Checks performed and bounded outside-diff inspection

- Read complete supplied diff once, then used its hunk line counters only to locate final finding/reference lines. No git commands, suite reruns, static-check reruns, dependency installs, children, checkout/index/HEAD changes, or native/cloud/power/network actions were performed. Only this review report was written.
- **Named risk: apparent i686 acceptance might widen the required x86_64 profile.** Checked `NativeAdapter._ready_snapshots` (`nova/virt/libvirt/lun_hotplug.py:444`) and its snapshot validator (`nova/virt/libvirt/lun_topology.py:191–205`). The latter rejects any architecture other than x86_64 and is also called directly by the new observe method. The permissive preliminary test at `nova/virt/libvirt/local_power.py:62` does not create an i686 positive. No defect filed.
- **Named risk: reusing startup Session/Invocation might confer replay or unjoined-worker authority on the new local stop subclass.** Checked `nova/compute/lun_startup.py:28–42`, `:99–138` and `nova/compute/mutation_native.py:13–87`. These retain one-use invocation, persist-dispatch-before-helper, joined-worker confirmation, sticky uncertainty, and no compensation after unknown failure. The new subclass supplies its own fixed DB actions. This check is source evidence, not production tpool scheduling proof.
- **Named risk: ordinary sibling/backend comparison across the power transition may reject valid runtime-only XML changes or weaken persistent source proof.** Checked `_devices_digest`/`_normalized_device` in `nova/virt/libvirt/lun_hotplug.py:107–150`, `:268–281`, the relevant topology snapshot comparison, and the local QGA XML fixture `nova/tests/unit/virt/libvirt/test_config.py:2104–2116`. This produced I2. No disk/backend/source field omission is justified by that finding.
- **Named risk: typed CPU adapter may alter legacy target selection.** Compared the nearby ordinary `_power_down`/`power_down_for_instance` body in `nova/virt/libvirt/cpu/api.py:126–156` (cut off above the diff hunk) against the new adapter. Dedicated-set intersection and pinned/reserved CPU selection remain; typed returned/readback outcomes are explicit. This was the only changed-file outside-hunk read and its concrete purpose. No native sysfs access occurred.
- **Focused probe for I1 only:** cached `.venv/bin/python`, no files written, no Nova imports or services. Exact reviewed `Stop.run` function body was extracted from the package AST; only its external scope, time and native peers were replaced. Output: `{'timeout': 5, 'first_off_observed_at': 10, 'returned_mode': 'clean_observed_off'}`; exit 0 reproduces the defect.

```sh
.venv/bin/python - <<'PY'
import ast
from pathlib import Path
from types import SimpleNamespace
package = Path('.superpowers/sdd/review-294ff14..70cad67.diff').read_text()
section = package.split('+++ b/nova/virt/libvirt/local_power.py\n', 1)[1]
source = '\n'.join(line[1:] for line in section.splitlines() if line.startswith('+'))
stop = next(node for node in ast.parse(source).body if isinstance(node, ast.ClassDef) and node.name == 'Stop')
method = next(node for node in stop.body if isinstance(node, ast.FunctionDef) and node.name == 'run')
clock = SimpleNamespace(now=0)
def conflict():
    raise RuntimeError('conflict')
ns = {'time': SimpleNamespace(monotonic=lambda: clock.now), 'common': SimpleNamespace(conflict=conflict), 'contract': SimpleNamespace(off=lambda value: value['raw'] == 5)}
exec(compile(ast.Module(body=[method], type_ignores=[]), '<exact-diff-Stop.run>', 'exec'), ns)
before = dict(uuid='same', persistent=True, policy={}, layout_hash='same', live_id=41, raw=1)
after = dict(before, live_id=None, raw=5)
scopes = []
def check(scope):
    scopes.append(1)
    if len(scopes) == 2:
        clock.now = 10  # Authority/native observation boundary finishes late.
observations = iter([before, after])
self = SimpleNamespace(before=before, _scope=check, observe=lambda: next(observations), guest=SimpleNamespace(_domain=SimpleNamespace(shutdown=lambda: 0)))
scope = SimpleNamespace(intent=dict(before=before, decision='clean', timeout=5), grant={'phase':'stop_domain'}, native_call=lambda fn: fn())
result = ns['run'](self, scope)
print({'timeout': 5, 'first_off_observed_at': clock.now, 'returned_mode': result['mode']})
assert result['mode'] == 'clean_observed_off' and clock.now > 5
PY
```

### Assessment

- **Task quality: Needs fixes.** Fixed ownership, receipts, typed child results and atomic completion are well separated, but I1 permits an expressly forbidden late clean completion, and I2 rejects a documented ordinary QGA runtime transition. I3 leaves required ordinary sibling behavior unproved in the newly wired stop path.
- **Full report:** `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5e1b-review.md`.
