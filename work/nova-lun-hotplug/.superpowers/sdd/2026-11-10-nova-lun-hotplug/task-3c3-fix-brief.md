# Task3c3 fix round1 — same-domain backing overlap

Read task-3c3-review.md and task-3c3-brief.md first. Start from7bee4da.
Resolve Important I1 completely; keep Minor existing warnings disclosed.
Reviewer reproduction: /tmp/review_lun_detach_source_overlap.py and .log.

Before accepting a detach snapshot and before transport/resource cleanup,
prove no surviving disk in either domain scope still refers to the departing
physical LUN. A known frontend rebound before entry is not a trusted baseline.
Exact source equality, path aliases, whole device vs multipath slave, and
relevant unresolved identity must not bypass the check. Preserve resources
and guard after any dispatch uncertainty. This is bounded read-only same-domain
proof, not host-wide/other-domain inventory, mount discovery or SAN mutation.

Design the narrow identity observer carefully: an inspect_device failure does
not prove a different disk. Unknown relevant backing must reject. Support
ordinary Nova local file/network/block disks to the extent their independence
can actually be established; do not silently assume path strings identify
physical devices. Explicit conservative unsupported layouts are acceptable,
but shared attach admission must prevent creating a new LUN that cannot be
detached on the unchanged supported VM. Check candidate overlap before QEMU
disk attach once its whole-device identity is available. Do not relax the
reviewed immutable identity, phase ordering or dispatch boundary guards.

Use TDD for the concrete reviewer case and equivalence/unknown cases, plus
positive unrelated supported disks and post-dispatch ambiguity preserving
resources. Extend existing compute/native/privsep tests as appropriate:
nova/tests/unit/compute/test_lun_hotplug.py,
nova/tests/unit/virt/libvirt/test_lun_hotplug.py,
nova/tests/unit/privsep/test_lun_hotplug.py.
Run focused RED/GREEN while iterating, then one directly affected combined
selection. Existing macOS runner/optional sync-tpool limits remain disclosed;
no native cloud/SAN claim. Do not repeat unrelated713-suite without reason.

One implementer only, no child agents. Preserve unrelated work; no remote
actions, dependency setup or power operations. If the proof needs an
architectural choice beyond the bounded observer, escalate with specific
alternatives before adding broad machinery. Commit scoped files. Append
design/signatures/limitations, exact commands/results/logs and self-review to
task-3c3-report.md. Return only status, commits, test summary and concerns.

## Clarified proof boundary

The observer covers same-domain explicit QEMU sources/image backing/data chains
and targeted primary-device stat/sysfs dependencies. It does not establish
host-wide mount/filesystem/journal ownership; st_dev is not proof of every
filesystem dependency. A dedicated LUN must not simultaneously be used/mounted
by the host. Hidden filesystem external log/journal/realtime dependencies are
a qualification/deployment prerequisite, not a claim proved by this observer.
Do not expand this fix into filesystem-specific discovery or mount inventory.
Support complete explicit qcow2 chains terminated by empty backingStore;
opaque/incomplete image chains remain unknown. Describe actual supported XML
and physical dependency boundaries precisely, including scoped source-path
agreement limitations. Primary reference checked 2026-11-12:
https://libvirt.org/kbase/backing_chains.html .

The new long-read observer exposed an attach mutation-boundary BDM attachment
binding drift. Include the narrow fix in this unit: re-read exact protected
BDM/attachment/CI/WWID after new observations, then finish with the existing
committed dispatch guard before native send. Meaningful RED/GREEN is required.
