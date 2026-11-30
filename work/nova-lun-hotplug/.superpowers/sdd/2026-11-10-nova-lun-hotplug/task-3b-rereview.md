### Spec Compliance

- ✅ Spec compliant for the scoped fix: the prior Important finding is resolved. The adapter now preserves the original Cinder-authorized target/LUN set separately from the observed subset and anchors it to BDM UUID, volume UUID and the protected connection-info hash. `nova/virt/libvirt/lun_hotplug.py:247`.
- ✅ Execution and observation validate current paths against the sealed full authorization plus saved WWID, without changing that intent or replaying the effect. Arrival of a previously authorized same-WWID path is therefore accepted; a new target/LUN or different WWID remains rejected. `nova/virt/libvirt/lun_hotplug.py:296`, `nova/virt/libvirt/lun_hotplug.py:349`.
- ⚠️ Task 3c still owns authoritative journal/BDM selection, reference/hash checks against durable protected state, dispatch and no-replay enforcement, and disconnect authorization. The new connection reference is origin evidence, not authority by itself. `nova/virt/libvirt/lun_hotplug.py:251`.

### Strengths

- The schema validates both path lists, their observed-subset relationship and the reference/hash shape; deep copies prevent later changes to caller connection data from broadening the intent. `nova/virt/libvirt/lun_hotplug.py:142`, `nova/virt/libvirt/lun_hotplug.py:247`.
- Added adapter tests cover late arrival before execution, recovery after attach, no second attach, immutable retained authorization, and unauthorized target/LUN/WWID rejection. The separate temporary-sysfs case exercises actual slave inspection rather than claiming the adapter's mocked privsep boundary is integration proof. `nova/tests/unit/virt/libvirt/test_lun_hotplug.py:363`, `nova/tests/unit/privsep/test_lun_hotplug.py:195`.

### Issues

- Critical: none identified in the scoped fix.
- Important: none remaining from this review.
- Minor: previously documented inherited warning/harness noise remains; this fix adds no new warning or logging behavior. No new minor findings.

### Assessment

**Task quality:** Approved for the Task 3b gate, including this fix.

**Reasoning:** The immutable policy now distinguishes authorized paths from observed evidence, resolving ordinary multipath recovery without weakening WWID/target/LUN checks or introducing effect replay. Native Linux/libvirt/SAN qualification and Task 3c workflow guarantees remain explicit separate gates.

### Review Checks

- Read `review-3eda2a7..d983931.diff` once and the appended implementation report. No outside-code exploration, git commands, source/index/HEAD changes, or test reruns.
- Implementer-reported evidence: RED 39 tests with one failure/two errors; GREEN 39/39 focused and 477/477 affected; style and diff checks clean. These runs were not independently repeated and do not establish native qualification.
