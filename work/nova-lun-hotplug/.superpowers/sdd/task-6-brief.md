## Task 6: Administrative reconciliation and recovery

**Files:** operation controller/schema/policy, coordinator/repository recovery methods, tests.
**Interfaces:** admin `reconcile`, `resume`, `recover` actions require expected_revision and idempotency key. Reconcile read-only native observations can confirm proven effects and finish proven terminal state; cannot replay. Resume only unsubmitted phases after positive executor retirement and no pending native effects, never heartbeat inference. Recover attached/detached creates immutable linked new operation and atomically transfers guard; no simultaneous recovery. Old phases remain unchanged. Native late effect uncertainty blocks mutations until explicit, verifiable maintenance/fencing evidence; no user bool bypass. Keep live controllers. Original attach recovered detached records failed with confirmed compensation.
- [ ] Tests first: partial live/persistent recovery each direction, late old worker, stale revision, unauthorized admin, stopped source not proven fenced, repeated recovery key, controller partial state, missing attachment identity and reconcile without mutation.
- [ ] Implement read-only observations, guarded recovery planning and executor exclusion evidence; no SQL manual cleanup required.
- [ ] Run failure-injection matrix and commit.

