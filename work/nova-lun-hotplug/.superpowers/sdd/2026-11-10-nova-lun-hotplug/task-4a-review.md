### Spec Compliance

- ❌ Issues found: tenant history is not consistently restricted to a live owning instance. Attachment GET/list expose `latest_operation` for a soft-deleted instance without the deleted-history authorization enforced by the operation endpoint (`nova/api/openstack/compute/volumes.py:79`, `:380`, `:429`; compare `nova/api/openstack/compute/volume_hotplug.py:46-53`). Important issue I1 below blocks Task4a acceptance.
- ✅ The reviewed API boundary uses PVS 2.108, POST 200/DELETE 202, prescribed operation-ID/Location headers, LUN-only schema branching and canonical requests (`nova/api/openstack/api_version_request.py:287`, `nova/api/openstack/compute/schemas/volumes.py:107-120`, `nova/api/openstack/compute/volumes.py:71-76`, `:475-491`, `:702-716`).
- ⚠️ Full feature acceptance is outside this task. Task4b client, Task5 lifecycle/adoption and Task6 recovery remain following units; unchanged physical-effect machinery and real native/SAN/HA behavior are not qualified by this diff (`.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-4a-brief.md:3-6`, `task-4a-report.md:267-271`).

### Strengths

- Exact scoped replay precedes mutable admission and does not redispatch; managed detach selects durable topology before the legacy path and ignores new-attach enable/capacity restrictions (`nova/compute/lun_hotplug_api.py:39-103`, `nova/api/openstack/compute/volumes.py:713-730`). The HTTP/conductor roundtrip checks unchanged physical event counts on replay and successful old-version detach with admission disabled (`nova/tests/unit/compute/test_lun_hotplug_conductor.py:230-308`).
- One explicit safe projection excludes protected native intents and raw payloads; its test seals nested connection secrets into the actual journal before GET (`nova/api/openstack/compute/views/lun_hotplug.py:8-20`, `nova/tests/unit/api/openstack/compute/test_lun_hotplug.py:391-421`).
- New repository reads are project/instance scoped and remotable; real conductor/OVO serialization tests exercise terminal history, compound results and cross-scope exclusion (`nova/db/main/lun_hotplug.py:319-343`, `nova/objects/lun_hotplug.py:127-141`, `nova/tests/unit/compute/test_lun_hotplug_conductor.py:199-228`).
- Capacity uses the owning compute's pure naming helper with a later executor recheck. The narrow `guest_format=None` correction is paired with real libvirt naming integration coverage (`nova/compute/manager.py:7342-7359`, `nova/compute/lun_hotplug.py:517`, `nova/tests/unit/compute/test_lun_hotplug_conductor.py:310-340`).

### Issues

#### Critical (Must Fix)

- None identified within the reviewed task scope.

#### Important (Should Fix)

- **I1 — Attachment projections bypass deleted-instance history authorization.** `nova/api/openstack/compute/volumes.py:79-82`, `:380-383`, `:429-430` retrieve and expose the latest journal operation using only ordinary attachment authorization. They never check `instance.deleted` / SOFT_DELETED / DELETED or enforce the new history policies. Ordinary instance lookup permits a persisted soft-deleted instance. A tenant therefore gets 403 from `/os-volume_hotplug_operations/{id}` but 200 with the same operation in `/os-volume_attachments`. This violates the binding live-owner/admin-after-deletion requirement even though the fields themselves are sanitized. Apply consistent history authorization to every operation projection, including attachment detail/list; preserve ordinary attachment visibility by suppressing unauthorized history or otherwise explicitly authorizing the history portion. Add real-policy HTTP cases for both attachment endpoints with soft-deleted instances and admin/tenant callers. Focused probe: `/tmp/nova_task4a_review_probe.py:9-21`; failure evidence `/tmp/nova-task4a-review-probes.log` shows the returned operation ID/status/timestamps in the tenant list response. The list is reproduced; detail has the same unguarded helper by source inspection.

#### Minor (Nice to Have)

- **M1 — Live operation read failures escape the 503 mapping.** `nova/api/openstack/compute/volume_hotplug.py:66-74`: `_cell_operation()` executes in the `else` suite, outside the preceding `try` handlers. A cell/journal failure after successful instance lookup therefore becomes a generic 500, while a similar failure during instance lookup becomes 503 and scatter failures are also 503. Include the live journal read in the safe unavailable-cell translation, preserving the named not-found and authorization behavior; cover this separate failure point. Focused fault-injection probe `/tmp/nova_task4a_review_probe.py:23-30` raises the same NovaException family already handled by this controller from `VolumeHotplugOperation.get_by_id` and observes 500 instead of 503. This remains an error rather than false 404, so it is secondary to I1.
- **M2 — Validation output is not pristine.** `.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-4a-validation/final-naming-regression.log:6-12` retains pbr/distutils, SQLAlchemy inspector and eventlet deprecation warnings, explicitly disclosed in `task-4a-report.md:235-238`. Treat the reported passes as warning-bearing local unit evidence. These existing harness/dependency warnings are not a new functional blocker and do not justify dependency changes during this review.

### Review checks and scope

- Read the complete supplied 2538-line review package for `830d2c7e0119ea909b267cb7e5a644eafa137f79..0a72f8fca250c7a3368e95f6096e8c03188a0109`; recovered output-truncated portions. Read Task4a/full4 briefs, preparation and Task3d/Task4a reports. No git commands, source edits, index mutations or child agents.
- Named external-context check **soft-deleted attachment history visibility**: inspected `nova/api/openstack/common.py:464-472`, `nova/compute/api.py:2973-3039`, `nova/db/main/api.py:1402-1445`, and ordinary attachment policies at `nova/policies/volumes_attachments.py:25-57`. The changed attachment index/show hunks began mid-function, so read their omitted lookup/authorization prefixes at `nova/api/openstack/compute/volumes.py:357-430` to establish that no earlier live-history guard exists. No broader codebase crawl.
- Named external-context check **review probe harness**: read `validation/run-unit.py:1-71` to reuse existing macOS capability/storage-client/synchronous-tpool limits with probes kept outside the checkout. Read only selected warning lines of the retained final validation log; did not rerun reported 1055/301 suites.
- New focused checks only: `NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp .venv/bin/python validation/run-unit.py nova_task4a_review_probe.Task4aReviewProbe.test_soft_deleted_attachment_history_is_admin_only nova_task4a_review_probe.Task4aReviewProbe.test_live_operation_cell_failure_is_503`. Result: **2 tests, 2 failures, exit 1, 0.425s**. Source `/tmp/nova_task4a_review_probe.py`; log `/tmp/nova-task4a-review-probes.log`. First probe uses the real DB/OVOs and real HTTP/policy pipeline, replacing cell routing with a real scoped Instance lookup; second injects the journal-read failure. Neither is native/runtime qualification.

### Assessment

**Task quality:** Needs fixes.

**Reasoning:** The API separation, safe projection, idempotency ordering and conductor-backed tests are strong, but the attachment history projection provides an alternate tenant read path after soft deletion. Fix I1 and review its focused regression coverage before accepting Task4a; M1 is a smaller error-classification gap.
