# Task5b review-fix batch — I1 and metadata positive control

You are the sole source/test writer for one bounded fix batch. Checkout
/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug, branch feature/lun-hotplug.
Exact fix base3570b02d281497399f7bf86ef7d82e1ef366cbd9. The server restart removed
the original implementer; all requirements/evidence are in saved files. Do not
re-implement accepted code or repeat the broad audit. Read task-5b-review.md,
then task-5b-report.md and relevant task-5b-brief.md constraints/root dispositions.
The fresh reviewer completed full3907da9..3570b02 review. Spec/quality need fixes.

## Complete findings batch

I1 Important: source snapshot publication can occur AFTER a different local
instance admission scanned visible source rows but BEFORE that admission commits
its intent. Existing source-row locks do not exclude an absent/new snapshot;
cleanup can claim/dispatch while the admission is invisible. Both then receive
native authority. The review records exact files/lines and transaction schedule.
Fix this actual publication interleaving for BOTH LUN and ordinary volume
admission, in addition to the existing-snapshot cases. Another plain query or
an unprotected pre-I/O check is not sufficient. Account for transaction read
views on supported cell DB backends, not only SQLite writer serialization.

M1 Minor but fix in this batch: add actual direct managed metadata-writer
positive coverage using real DB. Preserve canonical existing values and fill
only a missing saved machine value while current defaults differ. Existing
legacy tests stub Session and do not prove this requested behavior.

Environment/pre-existing warnings are a disclosed qualification item, not a
request to upgrade dependencies or mask warnings. Preserve exact classifications.

## Implementation boundaries and root resolution

Use the existing cell DB operation/owner protocol. It is acceptable to add a
short, deterministic host-scoped publication barrier using authoritative shared
DB state if needed to close I1: it must serialize only the relevant admission /
snapshot publication transactions, not the entire operation or native work.
Document its scope, lock ordering, failure behavior, and why the absent-row
window is impossible. Keep independent proven-disjoint native work concurrent;
no fleet-wide coordinator, global native host lock, manufactured ordinary token,
DB transaction over I/O, or reliance on etcd lease expiry. Do not weaken current
same-host UNKNOWN exclusion or qualified different-target-host reuse.

The exact implementation is yours to derive from the named source paths. Reuse
an appropriate existing authoritative DB anchor if it safely covers the
resource namespace; do not assume nullable host/node or stale service identity
can establish authority. A new schema or public contract is not the default:
if a concrete correctness constraint requires it, report the evidence to root
before broadening this bounded fix. Preserve OVO/conductor-only compute access,
typed receipt guards, deleted-row protection and all existing task boundaries.

## Required evidence

Write a regression for the exact interleaving from I1: independent admission
pauses after source scan/before publication while another source snapshot is
captured and cleanup attempts claim/dispatch; release admission and assert that
at most one effect-authority path wins, no leaked task/token and zero losing
native effects. Cover ordinary and LUN entries, existing-snapshot orders,
UNKNOWN/stale identity, proven-disjoint and other-host controls. Keep tests
bounded/deterministic, no repeated race loops or implementation-mirroring asserts.

Root just performed read-only local backend inventory: no mysqld/mariadbd/mysql/
mariadb/postgres/initdb/pg_ctl/psql in PATH; no MySQL/MariaDB/PostgreSQL Homebrew
opt entries. Existing environment is macOS Python3.11/SQLite. Earlier Docker
socket and network access were denied; do not repeat denied actions, install
packages/start system services, use remote DBs, or seek impossible escalation.
Do not claim SQLite reproduces concurrent row-writer semantics it cannot run.
If the required backend cannot be exercised locally, supply a runnable test for
that backend plus the strongest meaningful available real-DB/protocol regression
and a precise static exclusion argument. Record the unexecuted backend proof as
an explicit qualification gate; root/reviewer will assess it, not pretend pass.

Cover changes with test_lun_source_cleanup.py and test_lun_startup.py plus named
DB/LUN/ordinary admission or OVO/conductor regressions affected by the chosen fix.
Use validation/run-unit.py and current cached environment; no installs. Run RED
then GREEN when executable; distinguish a reproduced behavioral RED from fixture
failures and unexecuted backend cases. Do not rerun unrelated whole suites.
Run established E/F/W policy on every changed/new Python path with exact baseline
classification, compile/diff checks. No new ignores. Relevant test commands,
exit/count/skip results and output paths are mandatory before re-review.

Append full fix report to task-5b-report.md (exact design, new interfaces if any,
source lines, before/after tests, backend limitations and static results). Keep
raw logs ignored. Self-review then commit locally; no force-tracked internal
artifacts, dependency changes, native/cloud/power/deployment/push/merge or children.
Return DONE / DONE_WITH_CONCERNS / NEEDS_CONTEXT / BLOCKED, commit(s), one-line
verification and precise concerns. All5c/e/f/g/h/6/7 tasks remain mandatory and
unreleased; this batch does not absorb their full implementations.

Service-anchor side-effect guard: preserve updated_at, last_seen_up, report_count and administrator flags while acquiring the row lock. SQLAlchemy TimestampMixin may apply updated_at to a self-UPDATE unless explicitly preserved. The local DB servicegroup is_up uses last_seen_up/created_at, while updated_time exposes updated_at; do not claim a different liveness implementation. Add a real-row before/after service-state control and ensure lock acquisition still works.
