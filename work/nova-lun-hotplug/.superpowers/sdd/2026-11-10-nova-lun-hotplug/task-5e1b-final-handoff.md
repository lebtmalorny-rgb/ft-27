# Task5e1b current interfaces for the next unit

ACCEPTED in bounded source scope after full independent review and fix re-review.
Both verdicts approve; I1/I2/I3 closed, M1 warnings and named later gates retained.
Full BASE294ff14ec84b56dedd286ebf203aaf5d45b34603 to
fb68b4649daec738b0373dcb435e03a02e07bfc7 (70cad67 implementation + fb68b46 fixes).
This is actual stop only, not whole5e1 or runtime acceptance.

## Entry, ownership and versioned contracts

Service76 / computeRPC6.11 / InstanceDeviceMutation1.13 MIN1.13,
fingerprint e6aa1e57e3a843285a72030d2abf46cc. Other accepted contracts unchanged.
API.stop/force_stop selects protected existing state even when attach flags off,
probes actual body floor first, calls existing local_power_admit, records action,
hands off exact token/generation to compute, retains cast/call semantics.
Receiver holds external UUID lock, claims once and returns retained already-owned
history on duplicate. Actual decorated manager/driver reject untracked managed
stop; exception wrappers cannot clear the protected task.

nova/compute/lun_local_power.LocalPowerSession is a finite startup.Session subclass
with snapshot/topology/source_binding/bindings from action_receipts.local_power.
Own fixed OVO/DB actions are local_power_check, inputs_stop, prepare_stop,
dispatch, confirm, unknown, finish_stop. Stop-specific grants do not enable
generic v2 start/reboot/apply/finish. Future units add their real purpose-specific
consumers; never fabricate startup requests or bypass stop's exact kind checks.

The admission snapshot remains version1: source host/node/vm/task/power/image/
admissiongeneration, full topology, current volume BDM/attachment/CI bindings,
latest authoritative succeeded PVS policy/current selected binding and rows.
Historical policy attachment ID may differ, other selected identities exact;
actual current connection binding remains authoritative. This is not yet full
local BDM/NIC boot inventory or applied-policy tracking (c1 owns those).

## Stop outcomes and retained resources

Stop plan is fixed profile/before/timeout/retry/decision/serial/cpu/shares. One
shutdown with timely post-blocking-read off witness, one explicit/pre-send
qualified destroy, or qualified already-off no-send. RawSHUTOFF+inactive and
original persistent source continuity required. Late/exception/unjoined work
stays UNKNOWN/DISPATCHED; no hard fallback/retry/storage disconnect or guestcreate.
Stop-only live QGA state normalization removes only documented connected/
disconnected target state for named virtio QGA; persistent/source/backend digest
is unchanged. Automatic channel source equivalence is not invented.

Serial allocator release only original endpoints after confirmed stop; typed
CPU per-core returned/readback best-effort outcomes; actual scoped share umount
or retained-other-reference outcomes. Final locked writer checks every result,
uses existing typed share writer, sets STOPPED/Nova power4/taskNone/progress0
and terminal receipt atomically. Partial known/unknown outcomes retain history
and resources. Native observed off by deadline does not impose that deadline
on subsequent known serial/CPU/share work.

Complete ordinary retained-source frontend/backend/BDM checks are stop-only
proof, not new backend-to-CI regeneration authority. RBD, nativeLUKS1,
externalLUKS2 and NFS-volume positives use actual stop/config helpers with fake
external peers; actual newuse proof stays start/rebuild.

## Important shared implementation lessons

All conductor owner/current-binding checks run outside native subcalls; native
closures contain only native observations/effects. Actual Invocation preserves
one-use dispatch, registered worker joins and uncertainty. No TX across peers.
Fixed stop_inputs stores raw NUMA. Current Topology1.3/Cell1.6 pure decoding avoids
the ordinary lazy loader's legacy migration write. Disabled CPU is true no-op
without lazyload, absent NUMA no-op; enabled required legacy/unknown refuses
before power. c2's copied instance cannot lazily migrate NUMA during preparation.

## Evidence and mandatory open gates

Root read full implementation/correction reports and raw results. Original
covering264=263pass+1error; later53stop+separate1+2 controls; final correction211/
21126.913s includes65stop. Full15path E/F/W/compile/fix+full diffcheck0. These are
overlapping runs, not an aggregate total. Known warnings/shims remain explicit.
No deployed Linux/QEMU/SAN/native/HA acceptance; flags defaultfalse, no deployment.

Mandatory5e4/final: original ComputeTestCase.test_stop terminate cleanup deadlocks
on nested UUID lock; public destroy NoDB timeout selector hits delete guard.
No passing claim for those tests. See task-5e4-open-regressions.md.
Native sourceprofile libvirt10/QEMU8.2 and all-writer/queue/daemon exclusion plus
actual backend/Galera scheduling remain Task7 qualification, not lock/lease proof.
Remaining c1–c3,d/e,5e2–4/f/g/h,6/7 all required. Full source report is
task-5e1b-report.md; full original/fix reviews supply final dispositions.
