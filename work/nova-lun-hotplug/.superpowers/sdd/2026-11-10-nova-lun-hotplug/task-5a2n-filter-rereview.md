# Task5a2n — narrow R1/I3 re-review

Base: `7d5e9099a8019b0e2effe20a0fc4a7badbd2b672`  
Head: `4302e7a7ed7472605ede0d3691e01fa6c0ae3fc1`

## Spec compliance

**✅ Spec compliant for the released saved-rule correction. R1/I3 is closed.**

The comparison now recognizes only the requested interface-option aliases and the equivalent implicit/explicit default IPv4 REJECT target. Exact ordered candidate matching, unknown-state refusal, dynamic IPv4 scope and both-family preflight are retained (`nova/privsep/network_mutation.py:293`, `:355–380`). No unsupported rule family, generic firewall parser or new runtime claim is introduced.

## Strengths and evidence

- **Both independent mismatches are fixed at comparison time.** `_ipv4_rule_comparison` maps the two long interface option spellings to their short equivalents, and removes only the exact trailing default IPv4 REJECT argument. The same function is applied to saved lines and candidate rules (`nova/privsep/network_mutation.py:293`, `:365`, `:379`). Non-default REJECT options or extra tokens survive normalization and fail whole-group equality. Accepted non-target groups are still reconstructed from the original qualified candidates, preserving existing rewrite behavior rather than publishing arbitrary saved strings.
- **Scope checks remain before normalization.** Baseline recognition and the IPv4/filter-table restriction precede the new comparison transformation (`nova/privsep/network_mutation.py:355–365`). Dynamic IPv6 owned rules remain unsupported. The change does not alter the retained bridge/iptables locks, explicit caller configuration, staging of both families or restore ordering.
- **The process peers now model saved output.** `saved_filter` serializes short interface options and explicit default IPv4 REJECT instead of simply echoing restore input (`nova/tests/unit/privsep/test_network_mutation.py:19`). Existing independent-filter and paused-remote-lifetime peers use this representation too (`:158`, `:310`, `:381`, `:443`). The peer is deliberately bounded to the selected rule family; it is not presented as a complete iptables emulator.
- **Positive regressions distinguish aliases, REJECT and their combination.** The three tests at `nova/tests/unit/privsep/test_network_mutation.py:532`, `:535`, `:538` each run gateway/non-gateway starts with DROP/REJECT and named eth0/eth1 forward interfaces. The shared scenario executes four independent read/merge/restore cycles, checks preservation of the other bridge, target mode/action replacement and repeat without duplicate rules, and asserts both-family I/O ordering (`:480–530`).
- **Fail-closed negatives cover the boundary.** Non-default REJECT, an extra comment match, a malformed interface group, a REJECT-only option left on DROP and unsupported dynamic IPv6 REJECT all refuse with exactly two saves and no restore, preserving the kernel peer state (`nova/tests/unit/privsep/test_network_mutation.py:541–585`). These tests address permissive-normalization regressions rather than merely reproducing the implementation.

## Issues

### Critical

None found in this bounded change.

### Important

None found. The prior R1/I3 saved-state defect is closed; previously accepted I1/I2, remote bridge lifetime/configuration, callback and M1/M2 dispositions remain the review baseline.

### Minor

No new finding. The existing pbr/distutils deprecation remains visible and classified in `task-5a2n-filter-covering.log:5`. Capability/VSBD runner notices remain explicit environment limitations; there is no claim that the output is universally warning-free.

## Verification and review boundary

- Read the complete supplied 17,892-byte two-file diff and the fix brief/report section. No original package or whole-branch review was repeated.
- Inspected existing exact-command logs: RED has three expected comparison errors among four tests (`task-5a2n-filter-red.log:1`, `:122–124`); the same four selectors pass in 0.292s (`task-5a2n-filter-green.log:1`, `:16–18`); the requested two-module covering selection passes **31/31 in 0.612s** (`task-5a2n-filter-covering.log:1`, `:70–72`). This covering selection retains the actual plugin boundary and remote-lifetime tests.
- The existing final static log records the established cached style policy over the two changed Python paths, **STYLE EXIT 0**, **AST parsed 2** and **DIFF EXIT 0** (`task-5a2n-filter-static-final.log:1–6`). The implementer records that the post-test adjustments were comment/line wrapping with AST equivalence; no semantic change appears in those adjustments. Root separately verified the exact clean HEAD and raw commands.
- No new unanswered code doubt required a probe. No suites/style checks were rerun, no outside-diff source/dependency reads were needed, and no source/index/HEAD mutations occurred. Only this ignored review report was written.

## Remaining explicit gates

**⚠ These remain assigned future acceptance gates, not unresolved findings in this correction:** public selectors/RPC/service advertisement and all-writer routing/drain belong to final5a2z; real daemon/kernel/deployed iptables, native/QEMU/SAN/guest qualification belongs to Task5c/7; lifecycle/core native handoff/HA remain at their existing scoped gates. Deterministic saved-output/process peers do not establish those runtime outcomes. The previously approved narrow managed standalone direct-physical limitation is unchanged.

## Assessment

**Spec compliance: ✅ Approved for this correction.**  
**Task quality: Approved.**

The change closes the exact saved-form compatibility defect without weakening unknown-state rejection or widening the supported grammar. No further source fix is required by this narrow re-review.
