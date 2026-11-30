# LUN core corrections implementation plan

Execution: inline in the existing feature worktree; no new agents, branch changes or publication. This is a bounded correction of the two failures identified by the user-approved scope audit.

Goal: reject a new detach without a managed allocation before durable admission; restore the consumed-policy test to the current supported service fixture.

Design: mirror the existing public managed-volume condition inside the DB writer after replay and instance/topology barriers, before task-state acquisition. Leave replay ahead of this condition so a completed detach remains queryable after its allocation is removed. Do not broaden placeholder deletion or change finish/UNKNOWN handling. Remove the obsolete service downgrade from the test; its setup already uses the current service version. No API/OVO/RPC version change is needed for this internal admission validation.

Spec: `/Users/dmitry/Desktop/cinder/docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md`; audit: `/Users/dmitry/Desktop/cinder/delivery/lun-hotplug/SCOPE-AUDIT-2026-11-25.md`.

- [x] Add failing DB admission tests for absent and empty topology; update the old executor rejection case to check rejection before any effects or state. Add real attached-topology controls for another volume, malformed detach and terminal replay.
- [x] Record RED before changing production code; retain earlier2151/2152 evidence of the stale service fixture.
- [x] Add the smallest managed-allocation condition in `nova/db/main/lun_hotplug.py:admit`; remove the test-only service downgrade in `nova/tests/unit/compute/test_lun_hotplug.py`.
- [x] Run the targeted cases and the original core/API/Cinder/CLI selection; inspect any newly reached failure at its source, without expanding backend support.
- [x] Review the incremental diff against saved before files, run focused static checks, update status and preserve exact commands/logs.

Review focus: missing allocation must leave no journal/task/topology changes; another allocation must survive unchanged; malformed managed requests must retain live LUN/BDM/Cinder state; successful detach replay must work without allocation; consumed boot policy must not reapply after detach. No Rocky/SAN/libvirt/HA readiness claim follows from local tests.

Result:2156 RED4 admission failures+obsolete service error (two control tests passed);2157 GREEN7;2158 full486 found three history fixture errors; corrected only their managed setup and real BDM-removal fixture in `nova/tests/unit/api/openstack/compute/test_lun_hotplug.py`.2161 GREEN34 HTTP. Final2162 GREEN486/92.960s,2159 CLI37/37,2163 static/scope checks GREEN. Source change limited to four files (one production and three tests); all1950 other Python files from audit unchanged. This plan is complete; independent core extraction and runtime acceptance are separate remaining work.
