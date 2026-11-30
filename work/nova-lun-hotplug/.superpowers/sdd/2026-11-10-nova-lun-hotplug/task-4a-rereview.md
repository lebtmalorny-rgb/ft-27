### Spec Compliance

- ✅ Spec compliant for Task4a fix round 1 (`0a72f8fca250c7a3368e95f6096e8c03188a0109..64a5151644bb31ba661baf81e8c8678c8d821d34`). I1 and M1 are resolved within the requested scope; no new blocking findings.
- ✅ **I1 resolved:** one shared live/deleted-state definition and authorization rule selects live project history policy or deleted-history policy (`nova/api/openstack/compute/volume_hotplug.py:23-34`). Both operation GET and the attachment history helper use it; attachment denial returns before any journal read (`nova/api/openstack/compute/volume_hotplug.py:76`, `nova/api/openstack/compute/volumes.py:80-85`). The existing attachment projection consequently returns null history without rejecting otherwise permitted ordinary reads. Authorized reads retain exact instance/project/volume scoping at `volumes.py:85-86`.
- ✅ **M1 resolved:** the same safe availability wrapper covers instance lookup and live operation lookup, preserves non-500 Nova exceptions, and translates Nova 500, DB connection errors and messaging failures into fixed-text 503 (`nova/api/openstack/compute/volume_hotplug.py:37-46`, `:72-76`, `:94-99`). Policy authorization is outside that wrapper; named absence and instance/project mismatch still become 404 (`:49-55`, `:96-99`).
- ⚠️ Task4b client, Task5/6 lifecycle/adoption/recovery and native/SAN/HA qualification remain separate gates. This four-file fix changes neither executor/replay behavior nor DB/OVO contracts; it is not full-feature or runtime acceptance (`.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-4a-fix-brief.md:24-34`).

### Strengths

- The shared rule removes drift between operation and attachment endpoints without changing ordinary attachment visibility. Public documentation explicitly describes null history on denial and live-journal 503 (`nova/api/openstack/compute/volume_hotplug.py:23-34`, `nova/api/openstack/compute/volumes.py:80-86`, `doc/source/user/lun-hotplug.rst:93-103`).
- Real-policy HTTP regressions cover both list/detail, persisted soft-deleted/deleted state, tenant denial without journal access, admin visibility and exact read scope. A separate deleted-row guard and customized live-history denial for tenant/admin preserve ordinary 200 responses (`nova/tests/unit/api/openstack/compute/test_lun_hotplug.py:505-563`).
- Availability regressions independently cover Nova, DB connection and transport timeout failures; they assert fixed safe 503 bodies and unchanged journal revision. Named 404 and Forbidden 403 remain distinct, with authorization-before-read coverage (`nova/tests/unit/api/openstack/compute/test_lun_hotplug.py:565-606`).

### Issues

#### Critical (Must Fix)

- None identified in the fix diff.

#### Important (Should Fix)

- None identified; prior I1 is resolved at `nova/api/openstack/compute/volumes.py:81-82` through the shared policy/state rule.

#### Minor (Nice to Have)

- Prior **M2 remains disclosed**: retained final test output includes the existing eventlet/dependency/harness warning baseline (`.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-4a-validation/review-fix-final.log`, final external-probe output). No new functional issue follows from those warnings, and no dependency changes are required by this task review.

### Checks and evidence

- Read the fix brief and appended fix report; read the complete 376-line supplied diff once. Reused the previous Task4a review context. No external source inspection, git commands, source/index/HEAD mutations, child agents or test reruns were needed.
- Inspected the retained `review-fix-final.log` ending: **480 tests, 11.106s, OK**, including external reviewer-probe results; `review-fix-final.exit` and `review-fix-style.exit` both contain 0. This verifies retained local-run evidence, not a fresh reviewer execution. The added assertions directly cover the previously reproduced failures.
- No concrete unanswered behavioral doubt justified another focused probe. Scope remains local HTTP/policy and source-level review; earlier runtime limitations remain unchanged.

### Assessment

**Task quality:** Approved.

**Reasoning:** The fix consistently applies history authorization before every affected projection and closes the live-read error-mapping gap without broadening access or weakening 403/404 distinctions. I1/M1 no longer block the scoped Task4a gate; M2 and subsequent task/runtime gates remain explicit.
