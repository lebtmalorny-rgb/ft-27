## Task 7: Verification, packaging and handoff

**Files:** operator documentation, release note, qualification matrix, validation reports and patch package in workspace.
- [ ] Run all added tests and directly affected regression suites, SQL migrations and object/service version hashes. Expected pass or explicitly recorded platform/dependency limitations, never fabricated success.
- [ ] Attempt Linux/libvirt/iSCSI integration only in isolated available local environment; if unavailable record exact blocker and keep production qualification false/default disabled. No remote deployment authorized.
- [ ] Fresh independent whole-branch review, address critical/important findings with failing regression tests then rerun relevant suite.
- [ ] Produce reproducible commits/patches/checksums, reviewable source and Russian administrator guide. Record scope actually implemented versus accepted spec, test environment provenance and outstanding real hardware qualification. Do not claim completion while required code remains.
