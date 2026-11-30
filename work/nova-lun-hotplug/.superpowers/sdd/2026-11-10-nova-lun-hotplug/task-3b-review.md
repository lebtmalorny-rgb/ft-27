### Spec Compliance

- ❌ Issues found: the native device intent loses the original authorized target/LUN set, so normal arrival of an already-authorized multipath path is treated as a different device. `nova/privsep/lun_hotplug.py:208`, `nova/virt/libvirt/lun_hotplug.py:200`, `nova/virt/libvirt/lun_hotplug.py:254`, `nova/virt/libvirt/lun_hotplug.py:281`.
- ⚠️ Task 3c gate: dispatch authority, durable protected BDM save/load, admission freshness, DISPATCHED/UNKNOWN no-replay, and permission to disconnect after live AND config absence remain coordinator responsibilities. The primitive contract exposes hashes/references and single calls but cannot establish these workflow properties alone. `nova/virt/libvirt/lun_hotplug.py:254`, `nova/virt/libvirt/lun_hotplug.py:350`, `nova/virt/libvirt/lun_hotplug.py:371`.
- ⚠️ Native qualification remains unverified: genuine Linux privsep/sysfs/DM ioctl, QEMU/libvirt behavior, transport races and SAN effects are represented by test doubles. `nova/tests/unit/privsep/test_lun_hotplug.py:139`, `nova/tests/unit/privsep/test_lun_hotplug.py:197`, `nova/tests/unit/virt/libvirt/test_lun_hotplug.py:153`.

### Strengths

- The adapter snapshots and hashes the same XML sent to the single native call, validates domain UUID/RUNNING/persistence, chooses exactly one LIVE or CONFIG flag, rejects controller detach, and has no retry, power or exception-cleanup call. `nova/virt/libvirt/lun_hotplug.py:166`, `nova/virt/libvirt/lun_hotplug.py:238`, `nova/virt/libvirt/lun_hotplug.py:254`.
- Strict XML observation distinguishes missing devices from unreadable state; bounded polling only observes. The adapter introduces no raw XML/connection logging. `nova/virt/libvirt/lun_hotplug.py:281`, `nova/virt/libvirt/lun_hotplug.py:335`.
- Whole-device inspection checks block numbers, partitions, SCSI type, transport target/LUN, WWID and every multipath slave; it rereads metadata and makes no block-data/sysfs writes. DM validation requests only active STATUS with NOFLUSH on a read-only control descriptor, not TABLE/key data. `nova/privsep/lun_hotplug.py:81`, `nova/privsep/lun_hotplug.py:92`, `nova/privsep/lun_hotplug.py:124`, `nova/privsep/lun_hotplug.py:163`.
- The canonical-machine helper extraction preserves the previous driver's copied-metadata logic. `nova/virt/libvirt/lun_topology.py:270`, `nova/virt/libvirt/driver.py:7635`.

### Issues

#### Critical (Must Fix)

- None identified in the scoped diff.

#### Important (Should Fix)

- **Preserve authorized paths separately from currently observed paths.** `nova/privsep/lun_hotplug.py:208` returns only the paths currently present among the verified slaves. `nova/virt/libvirt/lun_hotplug.py:200` has the original Cinder allowlist but does not preserve it in the returned device identity. `execute_device` (`:254`) and `observe_device` (`:281`) subsequently use that observed subset as the complete allowlist; `_scsi` (`nova/privsep/lun_hotplug.py:119`) rejects any additional target/LUN.

  Reproduction: Cinder authorizes A/LUN7 and B/LUN7; only A is initially visible; the sealed device identity therefore contains A. When B appears with the same verified WWID on the same genuine multipath device, validation with the original allowlist succeeds but validation using the sealed identity raises `LunHotplugConflict`. Before a native call this prevents an otherwise valid operation; after attach it makes observation return MISMATCH. Under the required no-replay contract, an operation already marked DISPATCHED cannot simply rebuild its intent and try again. A routine path recovery can therefore strand an attach/reconciliation operation even though the target policy and LUN identity never changed.

  Seal the original normalized Cinder-authorized path set separately from the observed evidence, anchored to the protected connection reference/hash. Revalidation must require each current slave to belong to that immutable authorized set and match the saved WWID. This accepts an already-authorized path without broadening an intent; an unlisted target/LUN or different WWID must still fail. Add focused cases for arrival before execution and after attach/observation, and retain negative unauthorized-target/LUN/WWID cases. A new operation for a genuine authorization change remains appropriate; it does not solve ordinary arrival of a path already authorized at the initial seal.

#### Minor (Nice to Have)

- Validation output is not pristine: the supplied report records existing pbr/distutils deprecation and explicit macOS harness notices. The focused review probe also emitted these. This is inherited environment/test noise rather than a new adapter logging defect; retain the qualification limits and clean the harness warning separately. `.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-3b-report.md` (TDD/verification section), `validation/run-unit.py:40`, `validation/run-unit.py:46`, `validation/run-unit.py:61`.

### Assessment

**Task quality:** Needs fixes.

**Reasoning:** Native-call isolation, read-error handling and genuine DM target inspection are carefully bounded, but the identity contract currently mistakes normal authorized multipath convergence for a target mismatch. Fix that contract before Task 3c depends on it.

### Review Checks

- Reviewed the supplied `dd45f57..3eda2a7` package. The initial tool output truncated its middle; retrieved only the omitted test/helper portion. No changed source file was separately opened, no git commands ran, and source/index/HEAD were not modified.
- Named outside-diff check: to reproduce authorized late-path rejection without rerunning passed suites, read only `validation/run-unit.py:1` for the established macOS test harness.
- Focused probe: `/tmp/test_lun_task3b_review.py`, `LateAllowedPathReview.test_late_authorized_path`; command: `PYTHONPATH=/tmp NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py test_lun_task3b_review.LateAllowedPathReview.test_late_authorized_path`. Result: 1 test passed, exit 0; proves full original allowlist accepts the added path while the saved subset raises Conflict. Initial probe execution failed only because this Nova TestCase requires callable-style assertRaises; fixed the temporary probe and reran that one test. No production/test source was edited.
- Supplied 34/34 focused and 472/472 affected results were not rerun and remain implementer-reported evidence, not native qualification.
