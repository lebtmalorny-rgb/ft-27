# c3 I1–I4 correction — SOURCE RELEASED to same author

Start exact f5475f41769c4210d50b82d7705dff26c1f79104; original unit BASE remains
0344133394b3096985c511b830b2ca34db2693ef. Same sole author, all reviewers idle.
Root read COMPLETE task-5e1c3-review.md and named current source branches; all
four Important findings are valid c3 gaps and must be fixed before acceptance.
Read the full review plus original c3 brief, preserving every existing boundary.
No c4/d/e expansion, arbitrary service API or native deployment is authorized.

## I1: ordinary SMM parsing compatibility

Keep qualified-profile SMM/TSEG refusal in the provider/managed validator.
The shared LibvirtConfigGuest parser must not reject valid ordinary SMM off,
omitted state or TSEG and cause Guest.get_all_devices to return an empty list.
Handle/preserve valid vocabulary or retain the safe prior inspection behavior;
never reinterpret off/TSEG as plain on. Keep single-element SMM serialization.
Use real shared parser and ordinary Guest device enumeration tests, managed
profile refusal controls and affected config roundtrip tests. Reviewer's direct
repro stopped at the known macOS prctl import issue, so it was NOT a passing or
behavioral reproduction; use the existing cached validation runner/shims.

## I2: no root data-open before regular-object proof

Current file_snapshot opens the final path O_RDONLY before fstat proves regular.
Use non-effectful O_PATH resolution and exact type/identity first. Mutable NVRAM
needs metadata only; no ordinary data-read open. Hash immutable content only
through a tightly bound internal mechanism for the already verified regular
object; prevent a substitution between validation and data open. Preserve full
ancestor/symlink/magic-path/profile identity checks and correct metadata/access
semantics; O_PATH does not support every descriptor API used by O_RDONLY.
No arbitrary caller FD/path/process operation or permissive unsupported fallback.
Meaningful fake filesystem controls must show FIFO/block/other special objects
refuse before an ordinary open/read/helper launch and without blocking server.
Also cover object substitution during immutable reopen and mutable metadata-only
positive. Do not create/open a real FIFO/device or run native probes here.

## I3: actual provider/parser package provenance is mandatory

The entry point and provider/protocol/parser code currently may be omitted from
profile.artifacts, yet readiness succeeds. Require finite package membership
and associate it with the actual running implementation/code form. A qualified
build/package manifest remains a deployment input; a README suggestion, source
repo digest list, module pathname alone or new ready boolean is insufficient.
Pin before accepting the supervised incarnation and recheck replacement/drift.
Handle the actual deployed source/bytecode/package form precisely; unsupported
loaders/forms may refuse explicitly rather than claiming coverage.

Before substantial I3 implementation, put the concrete finite code-form and
bootstrap/loaded-code association proposal in the work checkpoint and send root
a short description. Continue independent I1/I2/I4 work while awaiting any
necessary disposition. Do not introduce a generic Python sandbox/import/exec
service or silently expand to all arbitrary package layouts. Exact supported
deployment form must be installable/reviewable in provided packaging and tests.
Missing mandatory provider artifact, wrong actual loaded form and post-start
replacement/drift controls are required through real producer control flow,
with only filesystem/process peers faked.

## I4: mapped object identity, not path equality

Retain actual kernel-reported device/inode from each file-backed maps entry,
and bind it to the pinned artifact identity before accepting baseline and on
every revalidation. Resolve any necessary object/mount binding explicitly;
unresolved/mismatching mappings refuse. Preserve valid multiple segments for
one object without hiding conflicting identities under a single pathname.
Test actual maps-line parsing plus same-path/different-device-or-inode controls;
a fake process containing only path strings cannot exercise this fix. Preserve
the existing startup library-loading versus later-incarnation-drift distinction.
No adopting an existing daemon, arbitrary PID inspection or privilege expansion.

## Evidence and delivery

Use TDD and exact recorder from FIRST correction test, with unique log names.
Primary covering files: test_lun_firmware_host.py, test_lun_firmware_observer.py,
test_lun_firmware_startup.py, test_lun_firmware_supervisor.py, the new narrow
filesystem/provenance tests as needed, shared test_config.py and focused ordinary
Guest enumeration controls. Full SQL-disabled missing and retained startup must
remain positive after real provenance changes. Do not inject ready evidence or
mock the newly corrected producer to establish those positives.

Run focused red/green, then ONE affected correction selection, changed-path
E/F/W/Python compile and full original-range diff checks. No repeat of unrelated
344 cover or whole Nova suite. Do not compile/execute Linux native helper,
install dependencies, use real sockets/broker/libvirt/security/host/power or
deploy, push/merge/enable flags. Keep Linux/native/package qualification UNRUN.
M1 warnings remain explicit, not warning-free. Preserve all old mixed covers,
fixture/selector corrections and original raw logs.

Append complete correction report to task-5e1c3-report.md with exact source/
package/ABI changes, commands/outputs, real-call coverage, versions/manifest,
limitations and commit. Refresh checkpoint. Local commit is authorized after
checks; no self-acceptance. Root reads full correction/raw evidence and same
reviewer receives full original BASE..newHEAD package; unchanged reviewed hunks
may be reused but all changes assessed. All later mandatory owners remain open.

## Root disposition of concrete I3 proposal

Approved finite CPython3.11 source-file deployment. Each mandatory entry/provider/
protocol/parser module retains its actually executing top-level CodeType at
import; Runtime compares that to compilation of pinned verified source bytes.
Require exact canonical origin/co_filename and supported loader association,
explicit compile flags/dont_inherit/optimization and fixed runtime flags. Include
the verifier/bootstrap and concrete parser dependencies in the mandatory set.
Matching cached bytecode is acceptable only through actual executed-code
equality; sourceless/zip/custom loaders refuse. A pathname or caller-authored
captured-code marker is not sufficient. Recheck association and file identity
for the supported incarnation. No generic importer/exec/sandbox service.

The fixed source launcher must account for code that can run before its body.
Python3.11 -I implies -E/-P/-s, not -S; system site and .pth handling is distinct.
Root checked official primary command-line docs2026-11-15:
https://docs.python.org/3.11/using/cmdline.html#cmdoption-I and #cmdoption-S.
Use fixed -I -B -S with explicit qualified dependency root(s), or a precise
equivalent source-level exclusion; never infer sitecustomize absence from -I.
Keep roots/loading finite and installation concrete, validate actual flags/code
form, and document this supported Python/source layout. No dependencies are
installed or launch/service/native test performed on this dev machine.

## Root disposition: finite dependency import capture

Approved startup-only sys.setprofile capture for the exact pure-Python parser
dependencies named by the author (stdlib json/decoder/encoder/scanner, ast,
fnmatch and oslo_serialization.jsonutils), without modifying installed deps.
The fixed qualified launcher owns the finite set and retains actual <module>
call frame CodeType plus module-globals association. Missing/preloaded uncaptured
or ambiguous multiple captures refuse; profiling is reset in finally before
service operation. No generic request-selected import/exec or runtime tracing.
The launcher's own actual code, loader, canonical origin and -I -B -S flags
remain mandatory verified members. Already frozen/builtin startup code is tied
to the pinned supported interpreter, not falsely represented as captured .py.
Dependencies require exact SourceFileLoader/origin/co_filename and compilation
of pinned bytes as previously approved. Include real finite import/capture tests
with preloaded/missing/wrong-code refusals and hook cleanup, and document exact
supported package layout plus native lxml/_json actual mapped-object pins.
This is a refinement of actual executed-code association, not a new readiness
marker or permission for native installation/launch.
