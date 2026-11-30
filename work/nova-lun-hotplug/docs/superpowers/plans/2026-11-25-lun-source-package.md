# Reproducible LUN source package plan

> Execute inline in the existing worktree; use an isolated extracted tree for package verification. No source refactoring, activation, deployment or mutation of existing git metadata.

**Goal:** Deliver an offline, reviewable source package reproducing checkpoint2193 on explicit Nova PVS and os-brick bases, then prove clean application, source equivalence and focused tests outside the development tree.

**Architecture:** Bundle exact base source archives, ordered component patches, manifests/checksums and a stdlib application script that refuses an existing destination. Separate shared admission/compatibility prerequisites from LUN runtime, tools, and tests/docs; all runtime patches form one candidate, not independently runnable stages. Include current required dependencies rather than silently dropping shared guards. The result is a candidate for the present coupled implementation, not proof of a minimal standalone LUN-only implementation or upstream Epoxy compatibility.

**Stack:** Python3 stdlib, read-only git archive/diff, git apply in a clean extracted directory, existing Python3.11 test/build dependencies.

**Spec:** `/Users/dmitry/Desktop/cinder/docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md`; delivery scope audit and checkpoint2193.

## Constraints and review focus

- Nova base `fab4aa5258919dc40dc08a003fc5bbfeb884c179` is local PVS19.10; companion base `eb1854e64363ebf9f6e435b3702182c693b7bf5a`. HEAD alone does not include the tested dirty/untracked source.
- Allowlist code under `nova/`, `os_brick/`, two LUN tools and three product guides. Exclude development ledgers, validation history, caches, environments and unrelated working files. Include only explicitly identified test harness support.
- Keep source unchanged. Snapshot selected file hashes/modes before packaging and compare again at completion. Never derive the package only from committed diffs or by deleting files named ordinary/NFS.
- Verify checksums before output, reject existing destinations, validate archive member/link paths, apply all patches in order and compare the whole resulting source tree including file modes/symlinks.
- Prove test imports originate from the reconstructed trees; using existing dependency site-packages is not a clean Linux dependency install.
- False feature gates remain. Any wheel build is a structural package check, not Rocky9.8/SAN/libvirt/HA qualification. Do not call the shared layer optional or the entire feature production-ready.

## Steps

- [x] Inventory allowlisted base-to-current changes including untracked runtime files; write source manifests and component composition.
- [x] Create base archives, ordered patches, apply/verify utility and offline instructions under `delivery/lun-hotplug/lun-hotplug-2193/`.
- [x] Exercise checksum corruption and existing-destination refusal; extract/apply into a fresh `/private/tmp` tree and verify exact source/modes and local project import roots.
- [x] Run core494, lifecycle/target/adoption213 and client37 from the reconstructed tree; check companion additions and build project wheels when the installed offline build dependencies permit it. Record failures and limitations rather than alter runtime code to fit packaging.
- [x] Review artifact scope and runtime dependencies, save checksums/tarball, source-preservation and final evidence; update current status and delivery report.

Ruling: source components still depend on shared storage3/network1/pvs1 admission and compatibility helpers. Packaging that required layer is necessary for reproducibility; claiming an independent minimal core would be false. Further reduction is a separate source change, not a packaging filter. This turn creates no new backend functionality.

Completed through2211: source409+23paths, clean application and refusal checks2195; final tests2205/2206/2208/2209 total885executions; three wheels2207 with complete runtime-file comparison;2210 source preservation/static checks;2211 applies the final shipped archive and compares complete trees again. Intermediate packaging failures are retained in logs and explained in VALIDATION.json. Source unchanged throughout packaging. Independent minimal feature separation and target Rocky/SAN/libvirt/migration/HA acceptance remain open outside this bounded package plan.
