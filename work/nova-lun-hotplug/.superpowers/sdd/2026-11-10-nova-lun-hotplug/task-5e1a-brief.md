# Task5e1a — finite local-power admission and shared read accessors

SOURCE RELEASE to existing lun_lifecycle_power_executor, continuing its preserved
uncommitted draft from BASE1fe710bb5484e12afa41972f48d04e196bdafcef. Root read the
entire incomplete task-5e1-report.md and confirmed seven dirty source/test paths.
No reset/discard or duplicate baseline work. The escalation is resolved by this
narrower source slice; it does NOT waive any original5e1 actual power requirement.
This unit's full report is task-5e1a-report.md, checkpoint task-5e1a-work.md.
Original incomplete report/raw validation logs remain historical evidence.

## Complete this bounded foundation

1. Finish and validate fixed version2 stop/start/soft/hard admission through
existing InstanceDeviceMutation/journal ownership. Keep source snapshot, full
saved topology, volume bindings and actual desired boot policy/receipt protected
under fixed action_receipts.local_power. Capture atomically BEFORE own task and
generation changes, no external IO under transaction. Align finite VM/task
preconditions with actual Nova APIs; unresolved owned tasks/UNKNOWN never become
eligible because hard reboot is normally permissive. Document exact states and
later actual-body proof obligations instead of silently broadening any-state.
2. Keep original lifecycle_stop placeholder correction to POWERING_OFF with its
existing backstop/revocation coverage. Preserve legacy/unmanaged behavior and
both first-LUN/lifecycle admission orders; actual ordinary independent devices
must not receive a new unrelated global concurrency ban.
3. Close incomplete generic integration identified in the report: exact replay,
key/payload/owner/revision/host-generation/project checks; fixed handoff/claim
where generic ownership is already valid; no-effect revocation restores only
this admitted task under its original snapshot and current owner. Generic
finish/reconcile/native dispatch must NOT mistake a version2 admission record
for a completed old lifecycle_stop. No new power grants/effects in this slice;
reject unsupported completion explicitly, preserve unknown/claimed history.
4. Finish the RED shared-accessor refactor for existing startup/target consumers:
explicit topology, volume-bindings and source-binding accessors, preserving
current returned values and provenance. Route affected shared reads through
these accessors where future LocalPowerSession needs them. Do not fabricate a
startup-shaped lifecycle request or bypass isinstance/owner requirements.
This slice does not construct an effectful LocalPowerSession or expose power
API/RPC routes; that follows with actual receiver/grants in later source units.
5. Complete real OVO/conductor SQL-disabled roundtrip and old-peer refusal for
new method/contract. Update actual required object version/MIN/fingerprint and
service floor consistently; change compute RPC only if an actual wire change
exists. Follow existing strict-version strategy, no silent drop/backport of new
protected data. New contracts are private/unexposed until actual power units.

No partial positive lifecycle API, new native effect authority, generic state/
values patcher or alternate workflow engine. Preserve defaultfalse flags. The
foundation being accepted later means only this finite admission/accessor unit;
stop/start/reboot are not supported by it alone.

## Required meaningful tests

Existing trueRED1/GREEN1 and67pass preceded newer draft and do not cover it.
Existing admissionRED4/GREEN4 and accessorRED1 remain preserved; finish accessor
GREEN and add exact negative/positive controls against actual DB/OVO boundaries.
- Fixed immutable requests/replay mismatch, source snapshot and pre-admission
  generation/task, hostABA/stale owner/revision/project, both LUN admission orders.
- Current policy rows and protected policy receipt capture without treating them
  as current XML or native authority; no arbitrary public policy evidence.
- No-effect revoke vs claimed/dispatched/unknown restrictions; generic old finish/
  reconcile/dispatch cannot settle or execute the new admission kind.
- Actual serializer/conductor method with compute SQL disabled, strict old object/
  service peer behavior, no transaction at any external observer boundary.
- Shared-accessor real existing startup/target/builder consumers retain same
  layout/WWID/complete bootBDM and ordinary encrypted-volume behavior. Choose the
  affected selections based on concrete callsites, no broad whole-Nova repeat.

Use existing cached runner/deps and warning profile. No runtime/native/cloud/
power commands, network/install, child agents, push/merge/deploy or activation.
Focus tests during iteration, then one covering affected selection; exact captured
commands/raw output and failed attempts, final fullchangedpathEFW/compile/diff.
Local commit authorized once this bounded foundation is coherent and checked.
Keep unrelated artifacts/initial report/logs, do not erase the confidence escalation.

## Report and downstream obligations

Write full task-5e1a-report.md: exact admitted shapes/states, ownership/snapshot/
policy/accessor/wire contracts, complete actual tests/failures/warnings, manifest,
self-review/commit and explicit unimplemented power matrix. Root reads then fresh
independent reviewer checks BASE..HEAD. No selfacceptance.

Original5e1 continues in later bounded units:
-5e1b actual stop/force-stop and already-off completion, account one-use shutdown/
 destroy/IO evidence, shares and exact task/metadata finish, no late-domain retry.
-5e1c effect-free compatibility/config preparation seam: prevent serial-port and
 other allocations before preflight; qualified local firmware/file readiness;
 typed current→desired boot overlay. Actual required consumers, not new framework.
-5e1d start/hard reboot helper graph: actual destroy/cleanup/connect/create helpers,
 no untracked disconnect/retry/timeout cleanup, stable frontend/WWID/ordinary modes.
-5e1e soft reboot and complete API/RPC integration/fallback/boot publication matrix.
Root may combine or refine only on concrete evidence. Every original5e1 requirement
still needs code, tests and review before5e1 complete.5e2-4/f/g/h/6/7 remain.
No new user permission/mechanism question; ask root a concrete unresolved boundary.

## Root clarification: historical boot policy vs current attachment

Root checked pvs_contract.boot_binding and pvs_mutation._boot_inputs. Desired
boot receipt retains immutable selected identity including historical attachment_id.
Later legitimate replacement attachment may change that ID without changing boot
frontend. For THIS local-power capture comparison, preserve historical binding
and independently capture authoritative current selected binding; require equality
of stable identity excluding only BDM attachment_id. Keep BDM UUID/volume/device
name and type/source/destination/image/snapshot, VIF and root image identity exact.
Do not weaken existing policy-write/check_completion binding equality. Current
attachment/CI remains authoritative in current volume snapshot; none of this is
native connection/WWID authority. Test actual same-BDM/same-volume new attachment
positive and changed BDM/volume/device refusals with transaction rollback; preserve
explicit-clear distinction and both evidences in final report.

Local service anchor clarification: preserve nondeleted nova-compute host and
required service version/publication exclusion. Scheduling disabled/forced_down
is not a reason to refuse this internal local-power admission; it neither grants
native readiness nor proves fencing. Cover both flag values positively for
admission only; keep old-version negative. Later actual receiver owns readiness,
exact domain/run identity and physical result qualification separately.
