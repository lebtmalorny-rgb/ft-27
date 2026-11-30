# Task5e1c2 I3 — actual existing-domain local association checks

SOURCE RELEASE to same author from38a0c7359228b0dad686930fd0b917ed3b345b24.
Original complete-unit BASE remains32301989bb10fecb2c4fd1bded2bc4c8d186c570.
Read complete task-5e1c2-rereview.md first. Root read it and checked the concrete
_existing_guest / driver_resume call chains. I1/I2/M1 are closed; I3 is a valid
remaining c2 defect. No c3 release or change to later first-attach boot gate.

Existing-domain native observations must compare both actual XML scopes against
the persisted local_disk_slot association, not only against each other or their
own logically restored XML. _existing_guest already constructs NativeAdapter;
reuse its actual source context without a conductor/owner call inside native.
Explicitly compare source-aware actual descriptors with saved descriptors.
Simply passing context into before/after snapshots is insufficient: both actual
XML and restore can consistently describe the same wrong source. Historical
missing-field observation remains permitted, synthetic frontend never supplies
an observed witness, and no source witness is refreshed/published by observation.

TDD required with actual existing-domain startup/resume consumer and captured
multi-eph source associations: unchanged positive; both live/config consistently
swap eph0/eph1 versus persisted state; live/config-only source disagreement;
historical missing-witness observation compatibility. Negatives refuse before
first VIF/share/connect/power side effect through applicable actual entry points.
Exercise same observer within real resume invocation, including compute-SQL-
disabled conductor control proving no conductor operation inside native closure.
Preserve retained stopped-domain positive and ordinary already-running/no-resume
behavior. No relaxed guards or fake ready session replacing production control.

Use existing native doubles and exact argv/env/cwd/exit recorder from first run.
Do not retry any real socket/native operation. Scoped tests in test_lun_startup,
libvirt test_driver (new existing-domain regressions and actual conductor), plus
relevant test_lun_adoption existing-source control and captured topology controls.
Run one covering selection for this observer change; do not repeat entire246 or
unrelated predecessor/stop/whole Nova suites. Changed-path E/F/W, in-memory
compile, original BASE..HEAD diffcheck, local commit/clean handoff. No installs,
children, cloud/host power/security actions, push/merge/deploy or c3 edits.

Append cause/fix/exact test commands/raw results/limits/source manifest/commit to
task-5e1c2-report.md; update work checkpoint. Preserve original238/239, correction
244/246 plus focused corrections and all denied socket attempts as historical
evidence, not retroactive success. Root reads full appended report/raw before
same reviewer re-review of original BASE..final HEAD. No author acceptance.
