# Task5a2n — saved-rule normalization fix

Base `7d5e9099a8019b0e2effe20a0fc4a7badbd2b672`.
Read `task-5a2n-rereview.md` completely, then fix its one Important R1/I3 finding.
All other findings were closed; preserve that accepted behavior. Existing network
implementer is sole source/test writer. No children, public activation, native/
cloud/power action, dependency change, push or merge; reports/logs remain ignored.

Canonicalize only the selected finite interface ACCEPT/DROP/REJECT grammar for
comparison with actual saved state: equivalent long/short interface options and
implicit/explicit identical default IPv4 REJECT target. Preserve exact chain,
target/interface/action/group order and unknown-state refusal. A non-default
REJECT target, extra option/match, malformed group or unsupported dynamic IPv6
rule stays rejected before any restore. Do not build a generic firewall parser
or broaden the current selected dynamic IPv4 rule family. Both-family preflight
and explicit caller namespace, remote lock lifetime and current non-target state
preservation remain unchanged.

Test actual helper/installed rewrite with save peers that serialize realistic
short interface options and explicit default REJECT, rather than echoing restore
input. Meaningful RED then GREEN for both independent mismatches and their
combination; consecutive gateway/non-gateway DROP/REJECT operations preserve
other bridge rules and exact target replacement. Include named forward-interface
rules and rejecting non-default REJECT/extra matches/unsupported IPv6 owned state
before either restore. Preserve existing remote lifetime and unknown-state tests.

Covering tests: nova.tests.unit.privsep.test_network_mutation and
nova.tests.unit.virt.libvirt.test_network_adapters (actual plugin boundary).
One final covering selection after the fix; do not rerun the111-case full network
selection or unrelated legacy tests unless a new changed path warrants them.
Existing bounded validation runner, bytecode disabled, no synchronous tpool for
worker proofs. Run existing cached style policy and AST on newly changed paths,
diff-check. Append exact commands, output, RED/GREEN and selected qualification
limits to task-5a2n-report.md, then scoped local commit and clean status.
Return DONE/concerns, commit and concise evidence; targeted re-review will cover
only this correction. No mechanism or user approval question is needed.
