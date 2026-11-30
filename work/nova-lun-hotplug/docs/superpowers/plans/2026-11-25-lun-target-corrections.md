# LUN target/adoption correction plan

Continue inline in the existing worktree under the original LUN design and scope audit. No new storage features, branch changes, agents or runtime deployment.

Goal: clear the ten reproduced target/adoption failures without weakening compute DB isolation, invocation ownership or native uncertainty handling.

Design: allow the two explicit startup invocation classes (source Invocation and TargetInvocation) through the startup driver wrapper; keep ordinary incoming binding validation unchanged for ordinary scopes. Select the executing owner's host for native local gates instead of the source admitted_host; source identity remains immutable and target dispatch still revalidates ownership. Repair adoption fixture writes through normal OVO/conductor transport. The single deliberately old-service fixture remains a narrowly scoped external DB seed, restored before exercising qualification. Refresh the exact current OVO/service version expectations, preserving refusal of old wire versions.

- [x] Add and observe RED for target native gate host selection; retain2170 as the ten-case baseline.
- [x] Apply small production corrections and fixture changes; rerun all target/adoption tests and investigate newly reached failures before broadening anything.
- [x] Verify source/target loss/guard behavior, startup and core LUN regressions, ordinary scoped storage wrappers and CLI as applicable.
- [x] Review bounded diff, static checks and source preservation; record results and remaining package/runtime boundaries.

Review focus: target local gates never lock source/None; source journal/BDM remain unchanged during target preparation; ordinary binding and closed invocation classification remain enforced; compute cannot use direct DB during adoption; old OVO versions still fail before execution. This does not establish migration/HA hardware acceptance or finish the independent minimal package.

Result through2186: ten target/adoption baseline failures resolved; final108 pass. Core494, ordinary432 and CLI37 pass (core/ordinary overlap3). Additional bounded startup103 has19 failures identical on saved pre-fix modules; explicitly OPEN, not absorbed into this correction or declared harmless. Static checks, five-file scope, four production function bodies and1952 unchanged source files verified. No runtime acceptance or independent minimal package.
