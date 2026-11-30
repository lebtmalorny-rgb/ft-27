# Task5e1c2 work checkpoint

BASE 32301989bb10fecb2c4fd1bded2bc4c8d186c570, branch feature/lun-hotplug.
Brief, c1/b handoffs, c decisions, complete materialization preparation and
boundary section1 read. Sole source writer; no child agents, installs or native
host actions. Existing isolation retained. TDD/verification skills read.

Plan: protect startup inputs and fixed guest plan; add constructor-free backend
projection and same-object PreparedGuest; wire prepare before startup VIF/share
work and materialize before actual resume; focused red/green, one affected
cover, changed-path E/F/W+compile+diff, full report, local commit for review.
No startup desired-policy consumption; no target/local-power grant widening.

## Implementation checkpoint 1

red1=3 expected missing API failures; green1=3 pass. Inputs captured/rechecked
under actual startup owner, read-only Flat cached/uncached raw/qcow2 projection.
red2 first fixture used an unusable mock backend (1error/1missing API fail);
corrected wrapping real backend: late invalid frontend invokes 2 constructors.
green2 now refuses incapable managed request before any constructor/input mutation.
red3 fixture initially missing serial import; corrected actual positive exposed
old VIF-before-input-capture order. Wired prepare before VIF/share and split
materialization; green3-attempt1 passes actual direct startup root+serial:
1 assembly, 1 constructor, 1 allocation, same-object create under resume grant.
Current working source not accepted. Remaining LUN/other entry/negative coverage,
strict complete plan/config/BDM validation and contract/version evidence.

## Implementation checkpoint 2

Actual initialize and manager resume localroot+serial+LUN pass; pending BDI boot
order is ignored and no boot publication written. Wrong plan/action/config,
unconfirmed resume, constructor/allocator partial failures retain uncertainty
and reject replay. Actual uncached/cached Flat materialization now tested with
real cache writer (temporary directories only), plus RBD config-drive Flat
selection read-only. Service78 + OVO1.15/MIN1.15; compute RPC remains6.12 (no new
compute RPC endpoint). Capturing the constantly incremented instance barrier
counter was incorrect and removed; immutable token/owner/admission identity
continues to bind plan. Raw local before-images must remain canonical JSON
strings through conductor so nested OVO primitives are not implicitly hydrated.
Conductor-positive exposed that wire issue; correction under focused test now.
Forked allocator check added without touching native process/allocator host.


Checkpoint 3: actual initialize/resume/direct startup localroot+serial+LUN
positives use one assembly and joined constructor/allocator/volume helpers.
Protected flavor/vCPU/NUMA travel as raw canonical strings so conductor does
not hydrate nested OVO objects. Compute SQL-disabled conductor test additionally
forbids conductor calls during native helper execution; red13 caught a lazy
boot-binding query and the existing-domain native observer is now separate.
Saved console target/model was previously omitted: capture and reconstruction
now retain it, topology OVO is1.3/min1.3. Historical console descriptors retain
existing-domain observation only; strict executable reconstruction needs complete
new capture. Firmware has fixed observe/validate local_file_dac_v1 c3 seams,
BIOS no-files is the actual c2 positive. No file-based ready shortcut.
All focused corrected positives pass; fingerprint red showed expected mutation
1.15 hash9b70557f0f610e08881857be9230b68f and topology1.3 unchanged field hash.
Preparing the ONE affected cover now; predecessor full suites not repeated.


Final author handoff: commit6857a839d4a093300106a9133ee980edda73b2ac with exact
accepted BASE parent; clean tracked worktree. ONE affected cover239:238pass,
1stale target version test. Target +localpower current global expectation fixes
pass2/2focused; no wholecover rerun. Final E/F/W, compile19, diffcheck pass.
Full report task-5e1c2-report.md records interfaces/body matrix/wire, versions,
all raw result table and manifests, initial command-recording gap, real native
limits, c3/d/e dependencies and5e4known gaps. Raw logs locally retained (ignored).
Author work stopped for fresh independent review, not self-accepted.


Correction batch (2026-11-15), source base6857a83. Read full review/fix brief.
I2 genuine red: actual PTY initialize failed in complete frontend restore.
Fixed finite PTY saved reconstruction without TCP slot; focused3/3 green.
I1 genuine red:3 complete first-plan root->eph0/swap/config substitutions were
accepted by actual seal, including SQL-disabled conductor variant.
Source authority issue: original ephemeral file index followed unordered DB BDM
list. Root approved finite source-observed local_disk_slot capture extension;
context must be explicit at source adapter, never conductor CONF/synthetic XML.
No children/native actions/c3 changes. Exact new argv/env/exit logged from first
new run in validation/task-5e1c2-fixes/commands.jsonl.


Correction final verification: I1 first-plan valid role substitutions refuse;
actual source-captured explicit2eph reordered DB/BDI and implicit inventory reach
real resume; PTY actual startup passes with no TCP allocation; M1 distinct admitted
negatives pass. Source association includes configured source context, pure
conductor/synthetic paths do not mint it. Version2/OVO1.16/topology1.4/service79.
One cover246:244pass+2fixture errors; focused correction2/2pass. Legacy TCP test
attempted10000 loopback binds, all EPERM; no successful bind/listener, no native
retry; external probe now fake and raw boundary retained. Existing read-only
observation namespace fixture aligned. Final E/F/W, in-memorycompile17, full
originalBASE diffcheck pass. Full correction appended to report; awaiting local
commit then independent full-unit review. No c3/source expansion beyond approved
local slot capture and role validation. No self-acceptance.

Correction committed38a0c7359228b0dad686930fd0b917ed3b345b24; tracked tree clean; final originalBASE..HEAD diffcheck exit0. Full report appended. Stopped author source work for independent review.


I3 correction checkpoint: genuine red2/5 after typed VIF fixture correction;
both-source and live-only substitutions previously returned True through real
driver_resume. Added source-aware actual snapshot plus explicit persisted-device
comparison in _existing_guest; logical restore remains context-free. Focused5/5
and one observer cover50/50 pass, including retained/historical/SQL-disabled
conductor native-observer controls, running/no-resume/mixed volumes and adoption.
E/F/W after2line wraps, in-memorycompile3, originalBASE diffcheck pass. Exact
argv/env/cwd/exit and raw outputs in validation/task-5e1c2-i3. No new native/socket
attempts; prior EPERM history remains disclosed. Full report appended; local
commit/final clean audit next. No c3, authority or version change; no acceptance.

I3 committed0344133394b3096985c511b830b2ca34db2693ef; tracked tree clean, originalBASE..HEAD diffcheck exit0. Full report appended with exact commit/audit commands. Author stopped for independent full-unit re-review; no self-acceptance.
