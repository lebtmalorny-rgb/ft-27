# Mandatory open regression — unmanaged delete nested UUID lock

IMPORTANT OPEN, not a passed test or a waived failure. Discovered during5e1b
stop controls, must close in actual5e4 deletion integration and before final
feature delivery. No source fix has been made at this checkpoint.

Raw validation/task-5e1b-green-native-ordinary.log: first5 new native-policy
cases passed, then existing nova.tests.unit.compute.test_compute.ComputeTestCase.
test_stop reached its explicit cleanup terminate_instance at test_compute.py2342
and hung. Author interrupted its own execution session with Ctrl-C, exit130.
Root read the actual preserved stack: terminate_instance→do_terminate_instance
(holds UUID synchronized lock)→_delete_instance→_complete_deletion→protected_boundary
→lun_startup.boundary→lockutils.lock→internal lock acquire. This is a concrete
nested same-UUID lock path in prior receiving guards, not a successful97/etc run.
No actual host/cloud power action occurred. Process-list diagnostic was denied;
no list/cleanup proof is claimed and denied diagnostic must not be retried.

5e1b may verify actual legacy stop independently with DB fixture teardown and
its selected power-off/share/clean/destroy controls. It must NOT relabel the
original test_stop selector as passed or claim delete readiness. No delete
production broadening by the stop author is authorized in the current unit.

5e4 must implement exact lifecycle parent/receiving authority without re-acquiring
an already-held nonreentrant UUID lock, preserving protection for untracked
managed calls and ordinary legacy deletion. Do not solve by globally disabling
guards or by falsely succeeding before deletion. Add actual nested call regression
with bounded non-hanging synchronization/failure diagnostics, and rerun the original
full test_stop selector (including terminate cleanup) after the source fix.
Include this issue in full5e matrix reconciliation and final whole-branch review;
close it with actual source/test evidence, not a future-note disappearance.
