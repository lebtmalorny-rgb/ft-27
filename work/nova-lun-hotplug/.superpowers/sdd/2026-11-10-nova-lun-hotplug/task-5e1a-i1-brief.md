# Task5e1a I1 — preserve instance-before-topology lock ordering

SOURCE RELEASE to same lun_lifecycle_power_executor. Fix BASE
edb87093b54c99fc3b0ff5fe6124f48c74433b91. Full task BASE remains
1fe710bb5484e12afa41972f48d04e196bdafcef. Root read complete
 task-5e1a-review.md. Sole Important I1 blocks acceptance; M1 retains known
warnings/native/backend limits and is tracked, not a new feature defect.

Current local_power_before captures topology FOR UPDATE before Instance counter
CAS. Existing guard_instance_write/_locked take Instance lock then topology.
Acquire the Instance row lock before ANY topology lock/snapshot reads, while
capturing before original counter/task mutation. Preserve current authoritative
populated state, original counter CAS/predicates and rollback, Service→Instance→
topology/journal ordering, old generic branch semantics and no IO under DB TX.
A narrow conditional row-locking query for local_power_before is appropriate;
no retry blanket, snapshot after increment or generic callback engine.

Add focused RED→GREEN for actual lock-intent/order and original snapshot invariants.
Use actual DB/session/statement boundaries where possible; distinguish backend
FOR UPDATE compilation/observed ORM ordering from real concurrent-row scheduling.
Existing SQLite cannot prove target backend deadlock elimination. Preserve the
Task7 MySQL/MariaDB/PostgreSQL/Galera qualification, no installs/services/denied
network retry. Do not pretend a mock lock proves physical/backend serialization.

After focused iteration, cover exactly the affected modules
nova.tests.unit.compute.test_lun_local_power,
nova.tests.unit.db.main.test_device_mutation,
nova.tests.unit.compute.test_device_mutation_conductor;
add only any concrete extra affected selector warranted by final change. The
shared accessors and builder are unchanged; no automatic repeat of205. Run full
changed-path E/F/W/compile and fix+whole-task diff check. Same cached runner/profile.

Append full I1 correction report to task-5e1a-report.md with exact commands/raw
failures/results and limits, fix manifest/commit and self-review. Update checkpoint.
Local commit authorized; no children/native/cloud/power/deps/push/merge. Return
status/commit/test summary/report path. Root then same independent reviewer checks
complete fix plus I1, with no source acceptance until approved.5e1b remains held.
