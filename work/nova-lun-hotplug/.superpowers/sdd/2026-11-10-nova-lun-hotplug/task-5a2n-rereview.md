# Task5a2n targeted re-review

Base: `80a1f2122998fa861490a4c28eaf59e8089a8d4d`  
Head: `7d5e9099a8019b0e2effe20a0fc4a7badbd2b672`

## Spec compliance

**❌ Issues found: one Important I3 closure defect remains at the saved-rule parsing boundary.** I1, I2, M1/M2, remote bridge lifetime/configuration transfer and the per-callback guard are closed by this fix batch. The gateway=True route now executes, but its filter merger cannot read the canonical saved representation of its own rules, so the sequential/interleaved filtering requirement is still not met.

**Task quality: Needs fixes.** The remaining change is bounded to the supported interface ACCEPT/DROP/REJECT save/restore contract and its peers; it does not call for a general firewall parser, another full package review, or wider rule-family support.

## Strengths and closure evidence

| Finding / root resolution | Assessment and evidence |
| --- | --- |
| I1 tenant/admin projection | **Closed.** Receiver performs the tenant-visible read before explicitly selecting `admin=True` and sealing the service-auth projection (`nova/compute/network_mutation.py:585–593`). Scoped unbind revalidates with its admin port client (`nova/network/neutron.py:691`). Actual API/receiver/manager/conductor positives now use a non-admin user-token context and distinct port views for attach and detach; denial precedes admission/admin reads and admin drift refuses before protected effects (`nova/tests/unit/compute/test_network_mutation.py:2020`, `:2035`, `:2054`, `:2065`). Exact effect-time comparison is retained. |
| I2 legacy TAP/MidoNet inner errors | **Closed for the selected scope.** `_LegacyProcess` turns `ProcessExecutionError` into a non-fallback exception after the inherited strict single-attempt execution; `_legacy_helpers` qualifies the finite original bodies/wrappers and rebinds only their private process namespace (`nova/privsep/network_mutation.py:415`, `:425`). The fixed `legacy_tap` entrypoint validates typed arguments and retains successful command ordering (`:469`). Real selected driver calls now use it (`nova/virt/libvirt/vif.py:671`, `:723`, `:831`, `:849`). Actual process-seam tests cover failed create/enable/MTU/delete, no later commands or tunctl, successful plug/unplug/MAC/MTU and unchanged unscoped fallback (`nova/tests/unit/virt/libvirt/test_network_adapters.py:178`, `:279`). |
| I3 real gateway=True caller | **Partly closed.** The original default-gateway refusal is removed, and the actual plugin test uses `has_traffic_filtering=False` and checks installed gateway ACCEPT plus egress DROP rules (`nova/privsep/network_mutation.py:312`, `:331`; `nova/tests/unit/virt/libvirt/test_network_adapters.py:223`). The remaining saved-form defect is R1 below. |
| Remote bridge lock lifetime and daemon config | **Closed at the specified source/peer gate.** Caller-side bridge/VLAN entrypoints send explicit copied filter configuration; the fixed remote entrypoint encloses actual bridge and dependent filter work in the existing named external lock and rejects the former bridge-family shortcut (`nova/privsep/network_mutation.py:190`, `:250`, `:504`). The paused remote body test uses an absent daemon manager and proves a later helper cannot overtake, then verifies caller poison remains (`nova/tests/unit/privsep/test_network_mutation.py:342`). The VLAN test checks VLAN then bridge→iptables lock ordering and caller namespace/configuration (`:467`). These are deterministic peers, not a running daemon qualification. |
| Per-callback guard | **Closed.** The transaction checks the scope immediately before each callback and before vswitchd acknowledgement (`nova/virt/libvirt/network_adapters.py:132–136`). The new test poisons in the first callback and asserts that the second callback and ACK are not entered (`nova/tests/unit/virt/libvirt/test_network_adapters.py:264`); the existing original-native-thread success/order test remains. |
| M1 style | **Closed.** The diff removes the unused import/spacing defects and wraps the affected code/tests without an identified semantic regression. Existing `task-5a2n-fix-static-final.log:1–6` records the exact prior cached E/F/W policy over all 29 package Python paths, STYLE EXIT 0, AST29 and DIFF EXIT 0. No blanket new ignores or dependency installation is introduced. |
| M2 new warning noise | **Closed.** Tests use real keystoneauth Session objects with deterministic request peers, assert the SDK warning at its cached extraction boundary, and capture/assert the expected LinuxBridge deprecation locally (`nova/tests/unit/network/test_mutation_adapters.py:22`; `nova/tests/unit/virt/libvirt/test_network_adapters.py:41`, `:223`). Covering output has no deprecated keystoneclient-session, SDK60 or unclassified LinuxBridge warning. Inherited warnings remain classified below. |

## Issues

### Critical

None established.

### Important

**R1 / I3 — Normalize the supported saved rule representation before matching exact groups.**

- **Location:** `nova/privsep/network_mutation.py:331–337`, `:339–373`, especially the raw list equality at `:369`. The peers hide the difference at `nova/tests/unit/privsep/test_network_mutation.py:372` and `:434` by returning the last restore input verbatim as the next save output.
- `group_rules()` constructs candidates in installed helper input spelling. Non-gateway input uses `--in-interface`; every group includes a `--out-interface` rule. The actual iptables serializer prints interface options as `-i` / `-o`. The first-rule regex accepting `-i` does not solve this: the subsequent entire-group comparison still expects the original long spelling. Thus the first helper can restore successfully, but the next helper sees an ordinary existing group as unsupported. This affects both gateway and non-gateway modes and prevents preserving independently created bridge rules under normal save/restore behavior. The serializer's `print_iface` emits the short options in the [iptables source](https://android.googlesource.com/platform/external/iptables.git/%2B/7df66f1c13563cfbab75246b009ce36f69ee4487/iptables/iptables.c).
- **REJECT has a second independent mismatch.** A plain `-j REJECT` is saved with an explicit default target argument. IPv4 initializes port-unreachable and its save routine always emits `--reject-with icmp-port-unreachable`; IPv6 equivalently emits `--reject-with icmp6-port-unreachable`. Current candidates end at `-j REJECT`, so this default alone also causes refusal, even if interface spelling is left unchanged. Evidence: [IPv4 REJECT init/save source](https://android.googlesource.com/platform/external/iptables/%2B/refs/heads/android13-qpr2-s7-release/extensions/libipt_REJECT.c), [IPv6 REJECT init/save source](https://android.googlesource.com/platform/external/iptables.git/%2B/refs/heads/master/extensions/libip6t_REJECT.c). These primary source references establish serialization behavior, not deployed-host qualification.
- **IPv6 scope is unchanged.** The installed selected `_ensure_bridge_filtering` only adds these dynamic bridge rules to `manager.ipv4['filter']`; the existing merger rejects non-baseline owned state outside the IPv4 filter table. The IPv6 serializer also emits its explicit default, but the selected helper does not generate dynamic IPv6 REJECT groups. Do not use this finding to accept arbitrary IPv6 owned rules or expand the protocol/rule-family scope. Keep unknown-state refusal and both-family preflight.
- **Focused evidence:** a stdin-only probe used the actual fixed `bridge_filter` body, installed manager/rewrite and a process peer that normalized only interface aliases in save output. First invocation succeeded; second invocation raised `DeviceMutationUnsupported` for both `gateway=False` and `gateway=True`, with calls exactly save→restore→save and unchanged prior state (**1 test, 0.107s, OK reproducing the defect**). A separate probe expanded only the IPv4 default REJECT option, deliberately retaining original interface spelling. It independently reproduced refusal for both modes with `use_ipv6=True`, before either restore (**1 test, 0.109s, OK reproducing the defect**). It also confirmed that the generated IPv6 baseline contained no dynamic REJECT rule. No native commands, daemon or kernel were exercised.
- **Fix:** canonicalize only this finite supported grammar before comparing exact groups: equivalent interface option spellings and the semantically identical implicit/explicit default REJECT target for the applicable family. Preserve target/action/interface/order checks; reject non-default targets, extra matches/options or otherwise unknown state before any restore. Update the process peers to model save output rather than echo restore payloads, and cover consecutive gateway/non-gateway operations for DROP and REJECT, including both-family preflight. A generic command parser or broader firewall support is unnecessary.

### Minor

No remaining newly introduced Minor blocker. Baseline warning output remains explicit rather than hidden: covering log shows pbr/distutils, SQLAlchemy migration Inspector and Eventlet lock deprecations (`task-5a2n-fix-covering.log:5`, `:7`, `:9`); the selected legacy regression log additionally shows its unchanged VIFPortProfileOVSRepresentor PendingDeprecationWarning (`task-5a2n-fix-legacy-regression.log:7`). The macOS capability and import-only storage-client notices remain validation limits, not claims of native support.

## Outside-diff checks and validation limits

- Read the full supplied **3,872-line / 203,416-byte** combined fix diff once in bounded sequential chunks, all 14 changed paths. This was a targeted fix re-review against the original findings, not a repeated original-package or whole-branch review.
- **Named risk: relocated VLAN/bridge call/lock semantics.** Inspected only selected installed `vif_plug_linux_bridge/linux_net.py:53–97`; confirmed the original VLAN helper inputs/result and the bridge body/filter critical-section relationship. The new typed boundary retains the selected behavior while moving its required protection into the remote lifetime.
- **Named risk: candidate rules differ from saved state.** Inspected installed `vif_plug_linux_bridge/iptables.py:348–415` and `:541–559` to confirm the actual rewrite consumes save output and the exact gateway rule family. Consulted only primary iptables serializer/REJECT source for short option spelling and default target expansion. Direct current upstream page fetches were unavailable; the linked source mirrors supplied the concrete implementation evidence. No broad dependency or repository crawl was performed.
- **Focused probes:** only the two new concrete saved-state doubts above were executed through the existing `validation/run-unit.py` bootstrap, with bytecode disabled, deterministic process peers and no synchronous tpool setting. No covering suite or style run was repeated; no source/index/HEAD mutation occurred. Only this ignored re-review report was written.
- Existing raw logs were inspected: covering **111/111, 10.163s** (`task-5a2n-fix-covering.log:382–384`), selected unchanged legacy **7/7, 0.410s** (`task-5a2n-fix-legacy-regression.log:36–38`), and cached style/AST/diff checks above. Root independently verified clean HEAD and the literal commands. These passes are real local evidence; the save/restore peers' unnormalized roundtrip explains why they do not answer R1.

## Explicit remaining gates

- Public selector, RPC/service advertisement, all-writer routing and pre-upgrade drain remain mandatory **final5a2z** requirements; this fix does not activate them.
- Real daemon/kernel/installed deployment behavior and QEMU/SAN/guest qualification remain **Task5c/7**, not assertions from deterministic peers. R1 is a source-known parser defect that must be fixed before claiming this package's selected helper closure, rather than postponed as runtime acceptance.
- Lifecycle, core native helper handoff and HA stay at their expressly assigned future gates. The narrow pre-effect managed standalone direct-physical limitation remains approved; HW_VEB and unmanaged direct-physical positives remain in the covering selection.

## Assessment

**Spec compliance: ❌ I3 saved-state closure incomplete.**  
**Task quality: Needs fixes.**

The fix batch addresses the original authority, strict legacy error propagation, remote ownership, callback and hygiene findings well. One bounded filter-normalization correction and realistic saved-output regression evidence are still required; no additional task-wide redesign was identified.
