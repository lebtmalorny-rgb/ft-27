# Task4a fix round1 — history policy on every projection

Read task-4a-review.md first, plus the original4a/full4 briefs. Base0a72f8f.
Resolve Important I1 and the closely related Minor M1 in one focused fix.
Keep existing M2 dependency/harness warning baseline disclosed.

I1: attachment GET/list must enforce the same operation-history authorization
as operation GET, including live project reader policy and deleted/soft-deleted
admin-only policy. Ordinary attachment visibility must remain unchanged:
suppress unauthorized latest_operation (null/absent according to the documented
2.108 shape) rather than exposing history or forbidding otherwise allowed
ordinary attachment reads. Avoid querying/projecting history when unauthorized.
Reuse one clear authorization/state rule across endpoints; do not duplicate
slightly different deleted-state definitions. Verify exact instance/project
scoping still holds. Add real-policy HTTP regressions for BOTH attachment
detail/list, tenant/admin soft-deleted cases, and a live-instance custom policy
that denies history while still allowing ordinary attachment reads.

M1: include the live journal-read failure point in safe503 availability
translation; preserve named not-found, relationship mismatch and authorization
semantics. Do not turn Forbidden/NotFound into503 or expose raw error text.

Reviewer repro: /tmp/nova_task4a_review_probe.py and
/tmp/nova-task4a-review-probes.log. Run meaningful focused RED/GREEN; then
affected HTTP/attachment/policy regression selections once. Naming/native/
conductor code is unchanged and unrelated1055/301 suites need not be repeated.
Covering modules: nova.tests.unit.api.openstack.compute.test_lun_hotplug,
nova.tests.unit.api.openstack.compute.test_volumes,
nova.tests.unit.policies.test_volumes (and any new dedicated policy tests).

You are sole source implementer, no children/remote actions/dependencies.
Commit scoped files. Append exact commands/results/logs, public response
semantics and self-review to task-4a-report.md; return status/commit/tests/
concerns. Independent re-review is required before4b source release.
