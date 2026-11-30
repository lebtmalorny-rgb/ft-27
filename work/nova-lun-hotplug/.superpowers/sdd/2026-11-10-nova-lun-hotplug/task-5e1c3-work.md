# Task5e1c3 work checkpoint

BASE 0344133394b3096985c511b830b2ca34db2693ef; sole writer.

Chosen finite chain: PreparedGuest -> lun_firmware -> firmware_protocol Unix
client -> firmware_observer -> InstanceDeviceMutation.startup_firmware_inputs
via authenticated existing conductor object RPC -> startup._locked Instance
barrier -> protected accepted topology/boot and operation owner. Requests contain
bindings only; observer derives paths. Missing-domain is explicit; an actual
libvirt lookup corroborates existing-domain boot and never fabricates a domain.

Host evidence: firmware_host consumes lifetime pre-start supervisor provenance,
qualified package/build manifest, read-only config/local-files NSS mount view,
actual proc/root/mount/user/LSM/security evidence and exact descriptor selection.
Fixed tools/lun-firmware-observer helper drops all UID/GID variants/groups/caps
then uses Linux openat2(O_PATH, NO_SYMLINKS|NO_MAGICLINKS), statx mount identity,
faccessat2(EMPTY_PATH|EACCESS), statx attributes and immutable role hashing.
No native execution here. Supervisor and observer entry points, fixed socket
ownership and build/install manifest stay inside this clone; disabled by default.

Consumer revalidates fresh authenticated nonce reply and protected authority,
then compares stable resource projection (excluding nonce/timestamps and mutable
NVRAM content timestamps). Actual guest config preserves accepted firmware
attributes/features/SMM; no independently cached selection establishes authority.

TDD: recorder begins with first test; external socket/libvirt/kernel/process
peers faked. Focused red/green then one affected selection. Cached Python3.11,
macOS symbol shim and synchronous tpool remain explicit source-only limits.
Linux compilation/runtime and actual host qualification UNRUN.

Progress: required brief/handoff/decisions/profile/boundary section2 read;
source BASE verified clean before edits.

Milestone 1: component red/green recorded for protocol (5), real protected
DB/OVO lookup (3), protected binding/roles/projection (4), helper consumer ABI
(3), config/NSS/group/descriptor parsers (4). These are overlapping component
selections, not whole-task acceptance. Raw logs/argv/cwd/env/exit in
validation/task-5e1c3. OVO method added, version1.17, final hash/check pending.

C helper source added (Linux build/runtime UNRUN). The explicit native ABI now
requires Linux6.8 headers/syscalls statmount and STATX_MNT_ID_UNIQUE as well as
openat2/faccessat2. statmount reports MOUNT_ATTR_IDMAP; mountinfo alone cannot
prove absence. Native regular resource mounts initially ext4/xfs. Official
kernel v6.8 namespace.c and mount.h checked for this precise ABI seam.

Still in progress: actual runtime/provenance/supervisor, authenticated client
and server full control flow, actual PreparedGuest serialization and fresh
revalidation, packaging, full required failure matrix, one affected cover,
changed-path checks, report and local commit. No task acceptance claimed.


## Milestone 2

Real provider and client/server implemented. Actual PreparedGuest stateful and
stateless source positives now exercise DB/OVO -> Unix framing/authentication ->
Runtime/Observer -> fake external kernel process -> one builder -> final XML.
Fresh nonces differ every call; phase revisions advance without false resource
drift. Actual native permission refusal precedes first VIF/backend/create effect.
SMM corrected to a single state=on element; firmware fields and explicit emulator
preserved by config serialization/roundtrip. No cached get_loader selection.

Root-authorized cell seam implemented: serving-cell proof from fresh real
InstanceMapping/HostMapping + actual serving manager/engine; API reads precede
writer TX. File-firmware startup/resume admission captures source_cell_uuid;
fixed guest_inputs/prepare_guest/check/connection/dispatch/confirm/unknown/finish
wrappers restore verified cell and check exact writer bind/current record.
Strict _locked check retained. Firmware lookup independently verifies mapping.
Remote full startup with SQL disabled on compute now passes through actual
ConductorWire handlers and real cell/API DB. Incoming context cell_uuid is not
authority. BIOS/no-file admission remains outside new cell capture.

Raw logs include all test-fixture failures and corrections: import ordering,
DB fixture declaration, scoped uname/path peers and Linux SO_PEERCRED constant.
A shell typo `.venv/python-does-not-exist` exited127 before a test run; no actual
test/native/socket command ran in that mistaken invocation. All tests use recorder.
Runtime provenance tests now include whole descriptor directory pinning,
actual daemon hostname, and correctly distinguish library loading at first
controlled initialization from later incarnation drift.

Remaining: supervisor entry/config/build/install artifacts, expanded failure
matrix, one affected covering selection, exact changed-path/OVO checks, report,
local commit. Linux compile/syscalls/libvirt runtime stay explicitly UNRUN.

## Milestone 3

Remote-cell chain passes actual ConductorWire full missing-domain startup;
protected admission capture comes from fresh mappings/actual serving writer,
not serialized context. Profile rejects templateFormat for libvirt10.0;
generic config roundtrip preserves fields without certifying newer profiles.
Actual domaincaps loader binding, NVRAM truncate-during-probe refusal and
existing-domain DAC/SMM checks have focused red/green. NVRAM raw format uses
explicit/default raw descriptor/source semantics, not a fabricated FV header.

Fixed supervisor entry, TLS authenticated dedicated conductor credentials,
root-owned fixed socket, Linux helper Makefile, service and disabled example
inputs are present; nothing installed/started. Source10.0/QEMU8.2/Linux6.8.

Current named consumer gap: retained inactive resume needs observation before
VIF/share/connect and fresh evidence before resume dispatch. Implementing a
private finite retained-firmware carrier in lun_firmware; Session checks it
outside native closure, driver checks only local carrier identity in closure.
Running observation must not become inactive create authority. Tests exercise
actual driver_resume + provider/client/OVO with external peers explicitly fake.
Initial retained fixture failures (missing emulator/managed controller in
captured original XML) are retained in raw logs; correcting fixtures before
production changes. No fake PreparedGuest or caller-ready result.

Remaining: retained focused red/green, provenance/principal/package scrutiny,
full negative matrix, ONE affected cover, changed-path/OVO checks, full report
and local commit. Linux native compile/runtime remains UNRUN.

## Milestone 4 / final verification

Retained inactive consumer is real: prepare_resume captures guest_inputs and
private _RetainedFirmware before VIF/share/connect; materialize_resume checks
freshly before restore_connections; Session._native checks before resume
DISPATCHED; native createWithFlags branch only checks local carrier identity and
ready state. Running→inactive has no create authority. Full SQL-disabled tests
assert conductor calls never enter an unsettled native closure.

NSS implementation now follows source name-first/+numeric IDs, resolves chosen
UID again for passwd primary GID/name, matches actual libc result against pinned
local files, and refuses known nscd sockets. Explicit pinned virtqemud.conf is
passed in fixed daemon argv. Profile requires explicit namespaces=['mount'] and
remember_owner instead of inventing runtime/build-conditioned defaults; configured
default confinement is correctly1, none-manager behavior remains source-qualified.
Custom user namespace maps now refuse using actual proc uid_map/gid_map producer.

Focused final firmware matrix28/28 passes. ONE affected cover344 ran45.286s:
342 pass,1 obsolete VERSION1.16 assertion,1 nonexistent historical selector.
Semantic admitted-late-frontend drift test was already included and passed.
No whole-cover rerun: corrected target/local-power1.17 assertions and new userns
runtime/remote/retained effects controls pass6/6. Raw cover failure retained.
All first-run and fixture failures retained, including wrong-engine fixture
initially selecting the same real SQLite manager; final negative asserts distinct
real cell0 engine before verifying refusal.

Changed-path E/F/W passed before final userns additions. Final refreshed EFW,
Python compile, diffcheck, manifest, report and local commit in progress.
Native Linux helper compilation/runtime, actual sockets/security/kernel/libvirt,
real broker RPC and Kolla/host deployment remain UNRUN. No live actions performed.


## Delivered for independent review

Local commit f5475f41769c4210d50b82d7705dff26c1f79104; tracked worktree clean.
Final refreshed EFW30 Python paths, Python compile30, staged diffcheck and36
source/package/test digests all pass. Full BASE..HEAD diffcheck exits0.
Report: task-5e1c3-report.md (complete producer/consumer, protocol/profile,
manifest, exact failures/corrections, tests/limits and next-owner gates).
Raw logs remain local ignored artifacts under validation/task-5e1c3, matching
previous accepted layout; ledger/selectors/results/manifests committed.
Root independent review pending; Linux/native and whole-feature acceptance
explicitly not claimed. No source work remains in this author unit.

## Review correction wave I1–I4 (source released)

Start f5475f41769c4210d50b82d7705dff26c1f79104; original BASE0344133 unchanged.
Read complete fix brief/review/original brief. I1 shared parser must preserve
ordinary SMM vocabulary without applying profile refusal. I2 root filesystem
inspection will use O_PATH first, metadata-only mutable snapshots and exact
verified-FD immutable reopen, with real fake-filesystem order assertions.
I4 maps retains kernel device/inode per object and compares against pins.

I3 concrete proposal sent root before substantial implementation: finite
CPython3.11 source deployment; capture actually executing whole-module CodeType
at import, require SourceFileLoader/spec.origin/.py identity and mandatory pinned
membership, compile pinned source with fixed flags and compare actual retained
code object. Matching cached bytecode can pass only by actual code equivalence;
zip/sourceless/custom loaders refuse. Fixed source launcher captures its actual
__main__ code, service argv python -I -B; no generic importer/exec API. All code
identity rechecked for lifetime. Tests use real loaded source/code through fake
filesystem peers, including omission, wrong form, loaded/visible mismatch and
replacement. Awaiting root disposition while I1/I2/I4 proceed independently.

Correction tests use existing exact recorder with fix-* unique names from first
run. One affected correction cover only, no repeat344. Native/package/runtime
qualification remains UNRUN; no children or external effects.

### Correction checkpoint: I1/I2/I4 green, I3 approved

I1 ordinary SMM parser/device preservation5/5; I4 actual maps identity4/4;
I2 O_PATH/mutable-metadata/immutable-bound-reopen4/4 pass. Raw first fixture
failures and corrected behavioral reds remain in exact recorder. I2 observer
no-helper control still pending. No native filesystem operation run.
I3 root APPROVED fixed -I -B -S source launcher with finite source dependency
root, own module top-CodeType capture and finite startup-only sys.setprofile
<module> capture for named external Python parser dependencies. Capture keeps
actual frame globals/code, rejects missing/preloaded/ambiguous results, resets
hook in finally. Loader/origin/co_filename and pinned source compilation must
match actual executed code; frozen/builtin startup belongs to pinned CPython3.11.
Remaining: implement/validate I3 and packaging, one correction cover, changed-path
checks, append report/manifests, local correction commit for independent review.

### Correction checkpoint: all four source fixes, affected cover running

I3 now performs actual whole-module code/source equality for12 own modules plus
fixed launcher and14 finite external parser modules. Own modules retain their
executing top-level frame CodeType; launcher captures external module-call code
and globals only during finite bootstrap and removes hook in finally. Actual
SourceFileLoader/origin/spec/co_filename, exact CPython3.11 -I -B -S invocation,
optimization0 and source compilation are checked before daemon launch and every
current(); origins also remain fixed across the incarnation. Source absence,
loaded form/code mismatch and post-start replacement invalidate. Real finite
bootstrap import test and failure cleanup controls execute import/capture, not
an injected ready result. Host/startup fixtures execute real code against fake
process/bootstrap and filesystem peers; installed launcher remains UNRUN.

I1/I4 focused pass5/4; I3 code+host20 and provider/remote+retained11 pass. I2/I3
combined corrected integration10/10 includes actual Observer -> actual O_PATH
file_snapshot on special NVRAM -> refusal before helper, plus real finite
bootstrap imports/source comparison. Initial combined fixture missed fake nscd
stat paths and failed4 subcases; corrected peer now represents those absent
external sockets. No native filesystem/device/syscall was exercised.

Packaging now installs fixed launcher and a prequalified PYTHON_TREE at the
finite dependency root; generated console shim removed. Exact package12/parser14
set and argv are in tools/lun-firmware-observer/python-package.json and README.
No installed package/build/runtime qualification claimed. All feature flags off.

One correction affected cover is running under fix-affected-cover with explicit
45 selectors, including own firmware methods/dynamic failures, shared guest XML,
topology/contract and BIOS/stop controls. No inherited whole driver suite and no
344 repeat. Existing exact E/F/W config now passes37 paths; failed isolated lint
profile attempt retained, not accepted evidence. Finish cover, compile/manifest/
diff checks, complete appended report and local commit for independent review.

### Correction ready for local commit

ONE affected cover166/166,17.250s. Late exact sys.path snapshot follow-up had
real1-test red and9/9 focused green including remote missing/retained UEFI. No
cover rerun. Direct-script __main__/spec=None modeled and asserted in positive
source fixture; actual installed launcher UNRUN. Refreshed E/F/W37, compile37,
source digests43 and full BASE diffcheck all exit0. All failed fixture/lint
attempts remain in ledger/raw/result table; report appended with full exact
interfaces, finite12/14 package set, object-open/maps fixes and limitations.
No unresolved author source concern. Local commit next; independent acceptance
and all native/task7/c4/d/e/later gates remain open.

Correction committed178546211a6fac24e4c4fbe8e27b17b3c8c06c50 (29 files,
980 insertions/56 deletions). Tracked worktree clean; post-commit full
0344133394b3096985c511b830b2ca34db2693ef..HEAD diffcheck exits0. Full correction
report, raw logs, exact recorder and refreshed manifests available for root.
Ready for independent re-review; no self-acceptance or subsequent source changes.
