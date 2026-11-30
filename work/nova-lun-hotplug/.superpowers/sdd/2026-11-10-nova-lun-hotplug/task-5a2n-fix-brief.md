# Task5a2n — combined review fix batch

Base: `80a1f2122998fa861490a4c28eaf59e8089a8d4d`.
Read the complete `task-5a2n-review.md`, original brief and current report.
Root releases the existing network implementer as the sole source/test writer.
No source changes from other tasks until this package is independently accepted.
Implement, run covering tests, self-review, make scoped local commits and append
exact RED/GREEN commands/output to `task-5a2n-report.md`. Reports/logs stay ignored.
No dependencies, native/cloud/power, public activation, push or merge.

## Findings to resolve together

1. I1: preserve tenant policy/eligibility ordering, but seal the authoritative
   exact pre-dispatch port/resource projection using the same explicit admin
   authentication as the actual resource consumers. Context elevation with the
   original user token is insufficient. Preserve exact effect-time comparisons.
   Real API/receiver/manager/conductor positives must use distinct tenant/admin
   views for QoS attach AND detach; include changed admin projection rejection
   and policy denial with zero protected effects.
2. I2: close suppressed internal process statuses and fallback behavior in the
   actual selected legacy Nova TAP/MidoNet helpers, not only the outer exception.
   Use a finite typed Nova privileged adapter; qualify/reuse actual helper bodies
   where suitable, strict single attempt, no generic command or arbitrary code.
   A failed or ambiguous first mutating command cannot fall through to tunctl or
   bind/enable/delete/cleanup. Any fallback needs positively known no-send input,
   not any ProcessExecutionError. Preserve ordinary successful selected behavior.
   Tests at actual process/syscall seam: create/MTU/enable/removal, no later
   mutation after failure, successful plug/unplug, original unscoped isolation.
3. I3: root resolves support in favor of the actual installed LinuxBridge
   filtered plug, including its default gateway=True semantics. Implement the
   exact installed gateway rules plus egress filtering and the selected
   DROP/REJECT configuration; preserve current non-target rules/order under
   the existing strict merge contract. Unknown config/state must fail before
   writes. Exercise actual plugin with has_traffic_filtering=False, not only
   direct False calls; include sequential/interleaved gateway/non-gateway
   snapshots, both-family preflight, unchanged unscoped plugin and failure.
4. Remote bridge lifetime (review explicit uncertainty): root inspected
   helper_module and installed ensure_bridge. Current nova-lock_bridge wraps a
   compute-side remote _ensure_bridge_privileged call and can be released while
   the remote effect still runs. This must be closed in this package, not left
   to activation. Preserve the SAME named external bridge lock for the entire
   actually executing remote critical section, including its dependent filter
   step as applicable. Use a fixed typed boundary; do not nest the same external
   lock on caller and daemon or infer settlement from caller worker count.
   Preserve existing VLAN/bridge/iptables lock order and qualified wrappers.
   Test paused actual remote helper body, caller timeout, second owned helper
   cannot overtake, original completion cannot authorize outer continuation,
   and normal concurrent/unscoped behavior. Deterministic remote peer remains
   explicitly separate from a real privileged daemon qualification.
5. OVS callback uncertainty: root confirmed inherited Transaction.post_commit
   loops without intervening checks. Selected AddCommand callbacks inspected
   only resolve local results, so no new physical defect is claimed. Nevertheless
   close the retained-control boundary with per-callback checks in the existing
   native transaction/delegation, preserving callback order and strict vswitchd
   acknowledgement. No generic callback framework or copied library module.
   One focused test poisons between callbacks and proves later callback/ACK is
   not entered; retain the existing real selected success test. Correct prior
   report wording so it describes what the actual checks establish.
6. M1: fix all 176 introduced E/F/W findings using the existing policy. No
   blanket ignores or installed formatter/dependency changes. Run changed-path
   style once after semantic fixes, not repeated full Nova checks.
7. M2: use representative SDK session fixtures; capture/assert expected new
   SDK/LinuxBridge deprecations at their narrow test boundary. Do not globally
   silence warnings. Preserve/classify inherited pbr/SQLAlchemy/Eventlet/import
   shims separately and retain raw validation logs.

## Verification and handoff

Verify each semantic regression RED then GREEN. Covering modules:
- nova.tests.unit.compute.test_network_mutation
- nova.tests.unit.network.test_mutation_adapters
- nova.tests.unit.privsep.test_network_mutation
- nova.tests.unit.virt.libvirt.test_network_adapters
- nova.tests.unit.virt.libvirt.test_network_mutation
- nova.tests.unit.compute.test_device_mutation_contract
- object-version test if any OVO signature changes
Use selected existing legacy/network tests only if their changed paths warrant
it. One final covering selection after all fixes; no broad foundation reruns.
Use existing bounded runner, bytecode disabled, no synchronous tpool for native
worker proofs. Report exact commands/output, style/AST/diff evidence, final HEAD,
clean/scoped status and all remaining limits. Source-backed disagreements with
review must be explained before changing scope; no user mechanism question.

Other reviewer cross-task items remain owned by final5a2z (public routes, versions,
all-writer drain), Task5c/native runtime qualification and later lifecycle/HA.
They are not claims of completion for this network package. No source release
for PVS until independent targeted re-review closes the combined fix batch.

## Remote process configuration clarification

The privileged daemon must not be assumed to share the compute process
bridge_net._IPTABLES_MANAGER or process-derived binary_name. Carry bounded
immutable qualified filter configuration explicitly in the fixed remote
bridge request, as the filter helper already does. No serialized manager or
new generic entrypoint. Test remote manager absent/different and caller
namespace preserved; same-process peers otherwise hide this boundary.
