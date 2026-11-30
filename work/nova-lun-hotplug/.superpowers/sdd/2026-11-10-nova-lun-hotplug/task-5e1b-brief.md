# Task5e1b — actual local stop, force-stop and already-off completion

SOURCE RELEASE after independent5e1a acceptance. Exact BASE
294ff14ec84b56dedd286ebf203aaf5d45b34603 on feature/lun-hotplug.
Fresh sole released author may edit source/tests and make local commits. Read
task-5e1a-final-handoff.md for final interfaces; predecessors are not redone.

## Required result

Complete the actual existing API.stop/force_stop → compute RPC cast/call →
manager.stop_instance → libvirt native path for the approved managed LUN profile.
Stop must retain LUN/ordinary BDMs and attachments, preserve frontend/topology,
end in STOPPED/taskNone only with exact accounted results, and support clean,
nonclean and qualified already-off positives. This is one part of original5e1;
start/reboot remain later units and cannot borrow stop grants/completion.

Read this brief first, then task-5e1b-boundary-preparation.md and
 task-5e1b-decisions.md. Those contain concrete inspected source seams, official
native source profile, root decisions and exact test obligations. Read accepted
 task-5e1a-report.md for fixed admission/accessors/versions and only relevant
 task-5e1-brief.md requirements. Do not redo predecessor audits or read the full
accumulated progress history. Existing isolated clone/branch is retained.

## Implementation boundaries

Use actual private local_power_admit and existing journal ownership/handoff/claim,
with exact initial_owner and current host/revision/generation. Construct the
approved finite LocalPowerSession subclass of startup.Session with explicit
read accessors from protected local_power snapshot and purpose-specific OVO/DB
actions; no startup admission/request fabrication or reconstructed native grant.
No new generic flow engine/state values patcher. Only fixed stop phases/results
and exact current side-effect outputs may be stored; no caller power evidence.

Wire actual producer before first task/progress/action write or effect, carry
exact token/handoff generation, preserve synchronous/asynchronous RPC behavior,
refuse old wire instead of dropping authority. Actual receiver takes host-shared
external UUID exclusion and claims once; duplicate/reply loss observes retained
receipt rather than resends. Direct untracked manager/driver calls and exception
wrappers cannot clear task/owner or access the legacy body on managed state.
Keep unaffected ordinary/unmanaged semantics and first-LUN admission exclusion
in both orders. Feature-new-attach-off does not disable existing managed stop.

Before power, validate current protected source/full stable layout/BDM bindings,
read-only native identity, normalized lifecycle policy and compatibility. Exact
QEMU I/O lifetime is distinct from guest OS resets; retained Guest/id is not
an atomic incarnation pin. Source report defines qualified provider/deployment
assumptions. Raw SHUTOFF AND inactive, joined registered workers and live
invocation continuity are required. No use of Nova mapped SHUTDOWN alone.

Execute each native helper at most once under actual worker accounting; use
fixed dispatch/confirm/unknown with pre-persisted intent. Clean stop one shutdown
send then read-only observation; unobserved/exception/timeout stays UNKNOWN, no
repeat or hard fallback. Positive clean completion requires persistent source;
current LUN attach/adoption already requires persistence. Exact configured
clean=true timeout0 or fresh qualified no-ACPI/no-QGA means an explicit pre-send
decision and one nonclean destroy, not fallback after a sent request. Explicit
nonclean uses acknowledged destroy once and original lifetime post-observation.
Already-off sends no power command. Missing domain alone is never stop proof.
No recursive destroy on changed ID, storage cleanup, attachment deletion,
controller removal, guest creation or configuration rewrite in stop.

After confirmed stop, release only saved original serial endpoints, account
fixed CPU work/results (known best-effort not-applied allowed as explicitly
recorded outcome; uncertainty is not), then existing scoped share umount children.
Use actual typed CPU/privsep result seam, not legacy None as success; no native
host writes during development. Shared mounts may remain for other references
with an exact retained result. Keep principal/export/mount identity and pending
reference rules. Do not call ordinary deactivate_all/save prematurely. Final
DB transaction rechecks current owner/task/source/topology/bindings and exact
all child outputs, writes share inactive via existing typed writer, terminal
VM/power/task and receipt atomically. Earlier partial confirmed results remain
protected if a later child/finish is uncertain. No compensation/retry/cleanup.

Capture/scope concrete serial and CPU inputs without broad restructuring their
ordinary callers. Other actual helpers reached by this stop graph must be
accounted under the same current owner; report a concrete missing boundary to
root before inventing a broad provider framework or weakening a required positive.
Native qualification is explicit, not a request boolean or an etcd lease.

## Tests, report and completion

TDD against actual API/RPC/decorated manager/driver helper plus real DB/OVO and
SQL-disabled conductor, fake only external peers/native/sysfs. Use exact seams
and positive/negative matrix in boundary preparation, including raw-shutting
vs inactive, cachedID vs changed liveID, same-QEMU reset, original persistent
clean/already-off, explicit force, configuredtimeout0/no-method, stale/moved owner,
wrong full topology/BDM and first-LUN races, delayed worker/reply/finish loss,
serial/CPU/umount partial errors and wrapper bypass. Count real primitive sends
and show zero automatic replay, no transaction across peers, unchanged resources
on uncertainty, ordinary legacy behavior. No fake success-only power_off helper.

Use cached validation/run-unit.py/Python3.11 only. Focused tests during iteration,
one affected covering selection when coherent (no whole Nova); actual new OVO/
RPC/service floor and old peers if contracts change; full changed-path E/F/W,
in-memory compile and diff checks. Preserve all failures/corrections/raw commands
and actual known warnings; no installs, native/cloud/power/fencing actions,
activation, children, push/merge/deploy. Local commit authorized only at release.

Write task-5e1b-work.md at meaningful checkpoints and full task-5e1b-report.md
with exact public/private contracts, state/body/helper matrix, producer/receiver
proof, all test/log commands/results, final manifest/commit, self-review and
runtime/provider limits. Return only status/commit/test summary/concerns. Root
reads report then fresh independent reviewer checks full recorded BASE..HEAD;
no selfacceptance. All remaining original5e1/5e2-4/f/g/h/6/7 remain mandatory.
