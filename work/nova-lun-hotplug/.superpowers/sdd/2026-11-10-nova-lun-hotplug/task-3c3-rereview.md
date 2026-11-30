# Task3c3 fix round1 re-review — 7bee4da..f40aa49

## Spec Compliance

- ✅ **Spec compliant within the explicitly approved proof boundary. Original Important I1 is resolved.** Entry and subsequent detach observations now compare the departing immutable WWID against every supported surviving explicit disk/image source in both scopes (`nova/virt/libvirt/lun_hotplug.py:224-252,479-537`). An unchanged pathname or frontend is no longer evidence of independence.
- ✅ Shared attach admission verifies the supported source set before external effects, then compares against the actual candidate WWID before QEMU disk attach (`nova/virt/libvirt/lun_hotplug.py:594-607,699-711`). Unsupported/unknown backing does not silently become disjoint evidence.
- ✅ The approved additional attach guard fix refreshes protected connection/Cinder authorization after the observer and checks the current BDM attachment, UUID, volume and CI hash against the sealed identity after the native RUNNING read; the existing plan guard still enforces saved WWID (`nova/compute/lun_hotplug.py:235-248,447-453`). Phase ordering and once-only dispatch are preserved.
- ⚠️ Approval is task-scoped source review. Mandatory Task3d conductor/OVO integration, public API/lifecycle/recovery tasks, whole-branch review and native qualification remain outstanding (`task-3c3-report.md:373-378`). No production compute, SAN/QEMU/guest, Linux privsep or HA readiness is established here.

## Strengths

- The privileged observer starts from actual stat device identity, follows partitions and every DM/MD slave, checks multipath map/slave agreement, requires normalized identifiable SCSI leaves and compares two complete bounded observations (`nova/privsep/lun_hotplug.py:400-477`). Alias, partition and multipath-slave cases cannot pass merely because path strings differ.
- Source parsing distinguishes raw images from qcow2 requiring an explicit complete bounded backing chain; unknown formats, dataStore/mirror layouts, missing sources and unresolved local dependencies fail closed (`nova/virt/libvirt/lun_hotplug.py:187-252`). Tests cover nested qcow2-to-raw backing and explicit empty terminal chains (`nova/tests/unit/virt/libvirt/test_lun_hotplug.py:122-170`).
- The committed I1 regression changes the known source in place, rather than depending on rejection of duplicate source XML (`nova/tests/unit/compute/test_lun_hotplug.py:1545-1560,1669-1670`). Additional tests cover either scope, physical overlap, unknown identity, post-dispatch retention and BDM drift during the new long read (`nova/tests/unit/virt/libvirt/test_lun_hotplug.py:79-103`; `nova/tests/unit/compute/test_lun_hotplug.py:1673-1752`).
- Synthetic dependency tests assert actual observer results and refusal for aliases, multipath slaves, partitions, files, unrelated SCSI storage, dependency cycles, orphan maps, snapshot drift and DM/MD dependency closure (`nova/tests/unit/privsep/test_lun_hotplug.py:93-186`).

## Issues

### Critical

- None identified in the fix delta.

### Important

- None identified in the fix delta. **I1 closed** within the clarified same-domain explicit-source and primary-device dependency scope.

### Minor

- **M1 carried forward, nonblocking:** `task-3c3-validation/fix-final-green.log:5-9` still contains existing pbr/distutils, SQLAlchemy and Eventlet deprecation warnings. The report discloses these; retain an explicit warning baseline or clean the harness/dependencies separately. This is not a newly introduced implementation regression.

## Qualification and compatibility boundaries

- The proof covers explicit disk sources/image chains and the primary block-device dependency closure obtained through stat/sysfs. It does **not** prove host-wide use exclusion, all filesystem members, hidden external journal/log/realtime dependencies or outstanding effect settlement (`nova/privsep/lun_hotplug.py:481-492`; `task-3c3-fix-brief.md:38-53`). A dedicated LUN must not also be mounted/used by the host. This prerequisite cannot be inferred from a MATCH observation.
- Local file/block support requires a resolvable closure ending in supported type-0 SCSI NAA/EUI WWIDs; non-SCSI/NVMe/virtio leaves, non-block-backed filesystems and unknown/T10 identities fail conservatively (`nova/privsep/lun_hotplug.py:33-51,455-462`). The common attach gate therefore narrows admission on those host-storage layouts; this is consistent with the brief's permitted explicit unsupported cases, not universal ordinary-disk support.
- Both scopes must expose sufficiently complete matching backend XML. Omitted/opaque qcow2 chains remain unsupported; RBD and empty CDROM sources are treated as the explicitly supported independent/empty cases (`nova/virt/libvirt/lun_hotplug.py:167-184,187-252`). No claim is made about undisclosed gateway mappings or arbitrary host/other-domain ownership.
- The topology-intent version stays 1 with additional required fields. An older plan lacking `wwid` or `departing_alias` returns UNKNOWN through the observer's exception boundary, rather than MATCH/absence (`nova/virt/libvirt/lun_hotplug.py:508-537`). Normal execution still does not resume/replay claimed effects; Task6 must handle older plans conservatively.

## Verification and review scope

- Read the fix brief, appended report and entire supplied delta once. Original task brief/review context was retained. No Git operations or source/test edits were performed; this report is the only repository write.
- Focused context checks were limited to named risks: (1) the new observer's existing normalization, bounded directory reader and multipath status helper, to verify bounded fail-closed/read-only dependencies; (2) the cut-off `execute_device` send tail and existing `connection()` binding helper, to verify the new long-read observer precedes the final callback and native send. No broad repository crawl.
- Inspected retained log tails and exit files: `fix-final-green.log` / `.exit` report **383 tests, OK, exit0**; `fix-native-final.log` / `.exit` report **51 tests, OK, exit0**. These suites were not rerun.
- No new focused reproduction was necessary: the delta contains the concrete corrected I1 regression and relevant equivalence/unknown/late-binding tests, and review did not identify an unanswered concrete failure hypothesis requiring execution. Local test evidence remains distinct from native qualification.

## Assessment

**Spec compliance: Approved within the stated boundary. Task quality: Approved.** The fix closes the proven unsafe cleanup path without weakening identity, phase or dispatch guards. Existing M1 warning noise and the mandatory later production/qualification gates remain explicit.
