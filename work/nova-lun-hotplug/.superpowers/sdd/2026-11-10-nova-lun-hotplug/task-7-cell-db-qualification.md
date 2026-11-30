# Cell DB qualification — routing and Galera boundary

This is a source-backed deployment qualification gap, not an executed cluster
failure or authorization to change a DB/proxy. Root checked official MariaDB
material while5c proceeded; no native DB, credentials or cloud was accessed.

The accepted5b publication barrier locks the current Service row with
self-assignment of report_count/updated_at. Its static mutual-exclusion proof
uses transactions contending on the same database lock authority. The four
unexecuted backend tests target one explicitly configured disposable database;
they do not establish a multi-node Galera routing/failover proof.

Galera executes transactions locally and performs write-set certification at
commit. The documented write-set uses changed rows and their primary keys.
This differs from assuming a distributed row lock before commit. [MariaDB
certification documentation](https://mariadb.com/docs/galera-cluster/galera-architecture/certification-based-replication).

A proxy's single endpoint does not itself prove that every writing transaction
uses one database node; MariaDB documents both single-writer routing and
round-robin connections. Do not infer the user's actual Kolla/ProxySQL/HAProxy
policy from generic defaults or a VIP address. [MariaDB load-balancing
documentation](https://mariadb.com/docs/galera-cluster/high-availability/load-balancing/load-balancing-in-mariadb-galera-cluster).

**Inference requiring qualification:** the current no-data-change Service
UPDATE must not be assumed to produce a common cross-node certification conflict.
No two-node reproduction or source-level proof of that specific wsrep behavior
was performed here. The accepted source verdict covers the reviewed transactional
protocol; it is not blanket Galera multi-primary approval. Do not describe this
as an observed production defect, but do not claim cluster-wide exclusion either.

Before enabling in a target deployment, establish the actual writer routing and
transaction affinity, including failover/old pooled connections. With a verified
single writable DB authority, execute the named backend tests and validate its
failover semantics. If independent writes can reach different Galera nodes,
execute the full I1 source-publication race and stale-view controls through two
separate endpoints, including no-op anchor certification, commit conflicts and
rollback-before-effect behavior. Current four skipped tests alone cannot qualify
that deployment. Any failing protocol case requires a reviewed code correction
before activation; do not introduce an untested schema/coordination change solely
from this note, or silently replace a required fix with documentation.

Retain default-disabled/source-only status until actual target qualification.
No requested task scope or completed5b source review is relabeled as hardware or
cluster acceptance. Final whole-branch review must see this explicit boundary.


## Accepted5d serving-cell qualification gate

Target receipt progression now requires authoritative API Instance/Host/Cell
mapping availability and exact fresh resolved SQLAlchemy database URL identity
against the actual serving writer, independently of UUID-only cache. It pins the
original serving manager and rechecks active bind inside writer; API reads occur
outside writer TX. Validate real conductor API DB access, configured URL/driver/
credential/query equality, expected alias refusal, same-UUID mapping changes with
warm caches, lost local cell marker over real RPC, and wrong-cell routing. Unit
SQLite/serializer tests are not real broker/MySQL/MariaDB/Postgres proof. This
does not provide a distributed API/cell transaction; operational cell mapping
changes must use maintenance/drain and qualification, not race active operations.
No URL/credential logging or deployment action is authorized by this gate.

## Additional local-power admission ordering gate

Task5e1a I1 review identified topology-before-instance inversion; its source fix
requests Instance FOR UPDATE before pre-counter/task snapshot and topology lock.
Focused local tests inspect actual SQLAlchemy statement order and compile the
observed requests for MySQL/PostgreSQL. This is not a concurrent backend result.
Before activation, include same-VM local_power_admit versus actual guarded
Instance update on independent real backend transactions, in both interleavings,
with deterministic barriers, unchanged publication snapshots and rollback/owner
checks. Verify target transaction isolation/routing and Galera behavior as above.
Do not reclassify SQLite/compiled SQL as that runtime evidence. No backend service
or denied Docker/network attempt was run for this fix.
