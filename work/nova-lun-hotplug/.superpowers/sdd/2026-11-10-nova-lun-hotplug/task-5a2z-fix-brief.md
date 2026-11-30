# Task5a2z M1 permanent regression

Read complete `task-5a2z-review.md`. Full scope is independently Approved with
no Critical/Important finding. Root chooses to close the single Minor coverage
gap before downstream source release. Fix base is
`fc9f4b55af5c145e4da0cf6d19e134c27e5bfe7d`.

You are sole source/test writer for this narrow correction only. Add a permanent
actual-core FC connect first-command reply-loss test to
`nova/tests/unit/compute/test_lun_owned_connection.py`, using the existing real
LunOwnedConnectionTest fixture. The reviewer report contains the exact passing
in-memory probe. Retain one command, UNKNOWN/needs_reconciliation, sticky
uncertainty/workers settled, BDM retained, no attachment delete, duplicate
without new factory/native send. Reuse the nearby iSCSI assertions sensibly;
no new production abstraction or behavior change is needed. This is missing
regression retention, not a product bug; do not fabricate a failing product RED.

Run the new FC case plus these three existing cases with the normal bounded
runner (no synchronous-tpool substitution):

- LunOwnedConnectionTest.test_iscsi_lost_reply_blocks_cleanup_and_replay
- LunOwnedConnectionTest.test_fc_core_disconnect_loss_retains_attachment
- LunOwnedConnectionTest.test_iscsi_core_disconnect_loss_retains_attachment

Run established E/F/W on the affected test file, compile and full fix-range
diff whitespace. No broad suite reruns, dependency/native/cloud/power actions,
children, push/merge or forced tracking of SDD artifacts. Make one scoped local
commit. Write `task-5a2z-fix-report.md` with exact command/output, test name,
commit, unchanged production scope and warnings. Return concise status, commit,
validation summary and path. Root will arrange targeted confirmation of M1;
Task5b remains unreleased until that handoff is closed.
