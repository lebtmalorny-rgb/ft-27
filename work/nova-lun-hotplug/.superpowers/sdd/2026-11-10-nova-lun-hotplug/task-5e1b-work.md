# Task 5e1b execution checkpoints

BASE 294ff14ec84b56dedd286ebf203aaf5d45b34603; branch feature/lun-hotplug.
Sole source/test writer, no children. Required brief/handoff/preparation/decisions
and implementer/TDD instructions read. Initial worktree clean.

## Contract checkpoint

Actual force_stop producer must precede task/progress/action writes; local stop
uses fixed protected snapshot and handoff. New stop wire needs RPC/service/OVO
floors. LocalPowerSession inherits startup read interface but invokes only own
fixed actions. Stop phases: domain, sealed original serial endpoints, typed CPU,
existing share umount children, one atomic DB finish. The native target stays the
original Guest, fresh live XML ID and raw state distinguish QEMU replacement
and shutdown in progress. No generic success boolean or legacy poweroff fallback.
Deployment writer exclusion/version/queue drainage remains Task7 qualification.

Focused red/green then one covering selection; raw logs retained in validation/.
No native/sysfs/cloud/power actions or dependency/install changes authorized.

## Stop path checkpoint

Actual clean/nonclean/already-off/old-RPC cases green4/4 after correcting test
fixture router/launch date/service publication and using a fixed stop-specific
grant validator (generic v2 _grant deliberately remains refusing). Boundary
matrix now21 cases; old-service75 RED exposed missing actual body floor and is
corrected to76 with OVO1.13/RPC6.11. Generic start/reboot grants remain refused.
Serial endpoints are sealed before send, release is post-stop. No retry/fallback
after sent shutdown. DB atomic finish retains topology/BDM/attachment rows.
Raw iteration logs task-5e1b-{red,green}-*.log retain all fixture failures.

## Child validation RED

8 focused tests: 2 expected assertion failures (ordinary backend source changed
but frontend snapshot hash did not; malformed timing used legacy default) and
3 positive CPU errors (serialized NUMA change-tracking flags differ between DB
and freshly loaded OVO). NFS umount, retained shared reference and pending
receipt reconstruction already pass through actual manager/driver/mount helpers.
Correcting full normalized backend fingerprint, strict timing parsing and exact
NUMA data normalization; no physical CPU assertion from legacy None.

## Provider-default correction (root approved)

Do not guess omitted on_lockfailure=poweroff. libvirt10 domain_conf.c17275-17279
parses VIR_DOMAIN_LOCK_FAILURE_DEFAULT and omits it at XML formatting25931.
Fixed receipt value stock_default_no_respawn identifies the selected stock
nop/lockd/sanlock default family without claiming which manager is deployed or
what exact action occurred. Explicit restart still refuses. Every positive still
requires raw SHUTOFF/inactive and joined invocation; pause/nonoff is not success.
Root explicitly approved this bounded rule, retaining Task7 vendor/hook/writer
qualification. This is not a caller Boolean or deployed evidence.

Source evidence (read-only web lookup):
- https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/conf/domain_conf.c
- https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/locking/lock_driver_nop.c
- https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/locking/lock_driver_lockd.c (591-595 ignores action)
- https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/locking/lock_daemon.c (350+ owner release/kill, no guest restart)
- https://libvirt.org/kbase/locking-sanlock.html (default lock loss kills domains)
- https://libvirt.org/formatdomain.html#events-configuration (default delegated to manager)
Raw tagged sanlock source fetch failed with web cache miss through raw GitHub,
GitHub blob, refs/tags and GitLab URLs. No source claim from those failed reads;
this limit remains in final report. No further fetch needed, as root directed.

Native policy RED2 demonstrated wrong omitted-default receipt and timeout budget
starting after shutdown return. Both fixed: budget starts before send, return
outside budget stays UNKNOWN. CPU fixture accidental privsep-start attempts
were intercepted by existing UnHelperfulClientChannel before any helper/sysfs
write; use existing PrivsepFixture plus fake filesystem only. DeviceBusy test
also needed its required file_path argument. These raw test failures retained.

## Ordinary siblings / scope decision

Root approved stop-only distinction: no new ordinary backend-to-CI observer or
config builder required because stop neither connects/rebuilds/uses a new
ordinary backend nor disconnects it. Require full frontend identity set, exact
BDM UUID/target/device/category, complete live/config backend fingerprints and
immutable final BDM/attachment/CI; keep strict existing managed-LUN identity proof.
Do not impose block-only startup connection validation on RBD/NFS/encrypted
siblings. Actual start/rebuild regeneration remains separate mandatory work.

RED layout2: extra untracked frontend failed expected refusal, actual unmanaged
legacy stop passed. GREEN layout2 passed after exact expected identity-set check.
RED ordinary3: two missing-target/category failures; existing network sibling
positive passed, showing no connector/rebuild/storage write. Add exact target,
category and bus binding without changing current sources.

Old native/ordinary run: first5 new native policy tests passed; existing test_stop
completed stop assertions, then hung in terminate cleanup nested UUID lock.
Interrupted with Ctrl-C exit130. Original selector NOT reported as passed;
raw stack/log retained. Root recorded delete cleanup as mandatory5e4/final gate.
Separate actual legacy stop and unchanged manager share/no-share/native controls
will supply scoped regression evidence. Denied ps attempt not retried.

## Final bounded NUMA and owner/native checks

Root approved fixed raw-NUMA stop_inputs under current owner. Current Topology1.3/
Cell1.6 pure primitive decode only when enabled and needed. Disabled legacy and
absent NUMA are no-op; enabled legacy refuses without DB migration. Actual loader
hook assertions and unchanged raw JSON pass. Six-case NUMA run had5 passes and
one new OVO fingerprint failure; corrected1.13-e6aa1e57e3a843285a72030d2abf46cc.
Ordinary category residual failure was legacy=True fixture normalizing disk;
legacy=False target/category/network checks pass. Green-fixtures3/3 passes.

One covering selection ran264/39.021s:263 passed,1 error. Public destroy timeout
NoDB test hits unchanged delete guard before body. NOT green; parent notified,
no scope expansion. All52 actual stop cases in covering passed. Exact argv/log
retained. Self-review owner/native RED1 found owner RPC nested in native subcall;
separate check_authority/current_bindings on owner and native-only observations
fixed it. Subsequent full stop53/53 passed19.358s. Additional missingID1/1 (already
guarded) and transient/crashed2/2 pass. MissingID log red prefix is not a failing
red test and no production change followed it. Final55 methods covered across
these focused runs, not a single55-case claim.

Earlier21 counts preserved: RED21=1fail2errors7.690s; GREEN-named21=1fail7.789s
(naive UTC equality fixture only); superseded by final stop53 pass. Child RED8=
2fail3errors3.175s; GREEN-named5=3errors2.188s. All raw failures and warnings remain
in evidence JSON/report. Full15-path E/F/W, compile and fullBASE/working diff pass.
No native host actions; first privsep fixture errors were intercepted before any
helper/sysfs; no denied process command retry. Report records deferred delete,
source/deployed profile and raw sanlock fetch limit. Independent review pending.

Local source/test commit: `70cad6746569474e36eb00e7bc50685004168352` (15 paths,1846 insertions,22 deletions).
Report and ignored evidence remain in existing task folder. No push/merge/activation.
Final53 pass and separate controls preserved; no broad suite repeated.

## Independent review fix wave

Fix BASE70cad6746569474e36eb00e7bc50685004168352. Read fix brief first and full
89-line review. I1 actual delayed owner/native reads reproduce late stop success;
I2 actual QGA output-state disappearance reproduces layout conflict. RED5:
2fail2errors2.394s (two true I1 failures, true I2 positive error, one negative
fixture expected DeviceMutationConflict instead of native LunHotplugConflict).

Scoped fixes: post-authority/native observation clean deadline check, no deadline
on children after timely witness; only live QGA virtio target connected/disconnected
state omitted from stop-specific digest. Persistent digest untouched; names/types/
addresses/sources and all disks/backends stay exact. No shared normalizer edit.
Focused10:9 pass1fixture error4.113s (native LUKS1 None secret mock). Corrected
fixture LUKS1 rerun1/1 pass0.910s. Actual NFS ordinary volume and external LUKS2
positives use actual driver-generated backend XML and SQL-disabled conductor stop,
assert complete BDM/CI/attachment/XML unchanged and no reconnect/rebuild/disconnect.
Explicit source/target negatives and late-child-after-timely-witness control pass.
One affected covering selection now running: stop/local-power/native normalizer/
topology tests. No previous264suite repeat or delete scope expansion.

Fix final covering211/211 passed26.913s, including65 actual stop cases. Full15-path
EFW/compile and working/full/fixBASE diff all pass; no264 repeat. Full correction
appendix and exact command/evidence/manifest JSON written. During artifact audit,
fixed original expanded-case argv extractor's doubled method suffix; rawlogs and
original results unchanged. Independent re-review pending; localfixcommit next.

Local fix commit `fb68b4649daec738b0373dcb435e03a02e07bfc7`:2 paths,240 insertions,2 deletions.
Final worktree clean; no push/merge/activation. Ready for independent re-review.
