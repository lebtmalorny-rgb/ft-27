# CURRENT: local backing/cache graph; final regression GREEN

## Current continuation 23.11.2026

- Same Nova worktree /Users/dmitry/Desktop/cinder/work/nova-lun-hotplug, feature/lun-hotplug HEAD93c65ceaac3219aeb50f73fcd85bb6bff8150045, BASEfab4aa5258919dc40dc08a003fc5bbfeb884c179. Original whole D review parent dd627dafe4ce5a95b1f0db7a2f5c56847021f6b8. Actual PVS19.10 fork. Companion ../os-brick-lun-connector HEADeb1854e64363ebf9f6e435b3702182c693b7bf5a unchanged; both HEADs verified. Preserve large intentional dirty tree.
- OVO InstanceDeviceMutation VERSION/MIN1.21, Service83, compute RPC6.14/startreadiness2/guestplan3/targetv3 unchanged. Private local evidence changed v1->v2, old/truncated graphs refused. Feature enable_lun_hotplug=False, public incoming marker test-only.
- Local macOS Python3.11.15, actual temporary regular files+SQLite, simulated Linux kernel ABI/process/libvirt/Cinder leaves. No Rocky9.8/SAN/QEMU/Guest/HA/runtime restart qualification. No agents, native VM/cloud actions, commit/push/deployment.

## New implementation

- ordinary_local_file now separately observes a bounded plain local backing graph (max200), explicit raw/qcow2 formats, same positively identified ext4/XFS mount. Reuses regular-file pinning and bounded public qcow header parsing, not NFS ownership/control/graph. Parent/file/name/mount checks plus two complete walks, fresh inventories before effects/ACK. Cycles/hardlink cycles, protocol edges, missing/unknown formats, final symlinks, missing files and drift refuse. Encrypted/external-data/compression/cross-mount profiles remain refused.
- Relative backing paths retain raw concatenation including .. until filesystem resolution; symlink/.. must not be lexically normalized into another resource. Each resolved parent is pinned and rechecked. Source provenance: QEMU8.2 block.c path_combine/bdrv_get_full_backing_filename_from_filename, plus local Nova utils.py explicit backing_fmt.
- New ordinary_local_xml.py validates original explicit XML prefixes against native path/format. Omitted suffixes are completed only in a private comparison copy; explicit empty chain cannot hide a native edge. Exact raw header path or pinned canonical parent/name accepted; alternate aliases conservatively refused. No Guest XML mutation or synthetic runtime indices.
- ordinary_nfs_swap.current_users checks every local node for selected NFS mount/inode overlap; retains whole local graph and corroborated semantic baseline across both scopes and later inventories. Local roots/CDROM never become NFS users/references/removal authority.
- Tests: 16 actual-parent backing/cache cases covering relative/absolute paths, live explicit vs omitted config, running/stopped, managed LUN+CDROM, shared legacy NFS, alias/mount/XML refusal, late base replacement/disappearance, Cinder/confirm loss and fresh-registry no-replay. Root XML/base inode/data preserved. Native module now24 tests; new XML module12. Total41 added versus2111. Prior missing backing test renamed from hidden-chain refusal; missing file is now Conflict, not unsupported profile.

## Evidence

-2112 genuineRED1 actual parent relative ../_base/base root;2113 genuineRED2 native relative/symlink-parent edge cases.2114 GREEN35/2.596.2115 GREEN51/16.864. Final XML-preservation and lexical-alias assertions then added.2116 GREEN static60 compile/F-E9-W6/both tracked diff checks.
-2117 completed1553/379.483 with1 test-fixture error: new positive root XML capture searched original path in intentional root-cross-scope negative control, raising StopIteration before receiver. Limited success-only capture to not failure; production unchanged.2118 GREEN15/3.587 verifies original negative control, positive preservation and all12 local XML tests.
-2119 GREEN1553/380.436 full27modules, normal tpool.2120 GREEN84/28.911 exact supplemental startup/firmware/NFS with existing fake NOVA_UNIT_SYNC_TPOOL=1.2121 GREENstatic60 compile/F-E9-W6/both tracked diffs. Actual footers and commands.jsonl exit0 verified; same final source/tests frozen throughout. Runner completed exit0, no owned test sessions remain. Next evidence2122. NEVER select whole inherited LibvirtConnTestCase modules/classes.
- Prior completed checkpoint2111: full1512/357.614, supplemental84/29.424, static58. ROOT-CURRENT-through-2111.md retains CDROM, managed LUN, collector, publication/restoration/receipt details; original task ledger retains all rulings.

## Remaining

- Current bounded backing/cache slice verified; delivery STATUS.md refreshed, prior archived as STATUS-through-2111.md, immutable ROOT-CURRENT-through-2121.md saved. Whole5e1d2 remainsOPEN.
- Encrypted/external-data/default-mount and broader NFSv3/IPv6/DNS/security/RBD profiles, source-cell/late-field drift. Preserve original D/E collector/native/build/prelive/LXC/localdelete/namespaceANA/MDteardown/cryptoallwriters/PMEMTPMUEFI/SBDVSBD rows. Public activation/readiness only after exact participant-version checks.
- Then5e1eSOFT freshACPI noQGA;5e2rebuild/rescue;5e3shelve;5e4delete/restore/reclaim;5fcold;5glive;5hMasakari->Ironic+etcd;6admin;7ONE whole original D parent+companion review/package/checksums.

## Resume

- Continue existing authorized inline plan without redesign/repermission/branch reset/new goal. Plan docs/superpowers/plans/2026-11-10-nova-lun-hotplug.md; spec /Users/dmitry/Desktop/cinder/docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md; task-5e1d2-brief.md binding, task-5e1d2-work.md append-only. Existing skills executing-plans/TDD/verification apply; no per-task agents.
- Recorder python3 /private/tmp/lun-resume-run.py NUMBER env OS_TEST_TIMEOUT=45 PYTHONPATH=/Users/dmitry/Desktop/cinder/work/os-brick-lun-connector .venv/bin/python validation/run-unit.py IDs. Static /private/tmp/lun-scoped-continuation-static.py explicit60files. No source/test edits during suites.
- Memory registry relevant keyword now MEMORY.md441 (old419 is a heading), rollout01a1c0cf-1a3e-7781-ac43-dd584d7aeb1d. Cite once at final; no memory writes. Russian updates<=60s, waits<=55s.
