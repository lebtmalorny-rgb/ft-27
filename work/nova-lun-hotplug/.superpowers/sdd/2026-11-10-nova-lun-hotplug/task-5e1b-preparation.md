# Task5e1b preparation — actual local stop only

PREPARATION ONLY. No source release before5e1a independent acceptance. BASE and
final5e1a interfaces must be pinned at release. This is a refinement of already
approved5e1/5e-preparation, not another feature design or scope change.

## Source facts checked at1fe710b while5e1a owns source edits

Actual API force_stop saves POWERING_OFF and progress0, records action, sends
stop_instance; stop validates ACTIVE/ERROR then delegates force_stop. Manager
stop_instance is wrapped by exception/task-revert/event/fault helpers, takes
process-local UUID synchronization, observes state and accepts taskNone for
already-off legacy branch, calls _power_off_instance then writes power/vm/task.
_power_off_instance reads shares, computes timeout, driver.power_off, then
unprotected share_info.deactivate_all and _umount_all_shares.

Driver power_off calls _clean_shutdown when timeout then unconditionally
_destroy. _clean_shutdown sends guest.shutdown then resends each retry interval,
swallows libvirt errors and reacquires guest by UUID during polling. _destroy
releases serial ports BEFORE poweroff, captures olddomid, calls guest.poweroff,
suppresses selected errors, repeatedly observes and recursively destroys again
when domid changes; afterwards cpu_api.power_down_for_instance. Guest.poweroff
calls unflagged domain.destroy. A managed stop cannot simply wrap the legacy
helper and call all nested actions one settled native effect.

Existing source_cleanup consumer only removes an already excluded inactive
original domain under protected source-retire/target-handoff proof. It supplies
no reusable positive power-off producer. Missing domain or source snapshot alone
is not physical stop/worker settlement proof. Existing share mount scoped helpers
and pvs_mutation.write_lifecycle_mount_status are the typed integration points;
the latter requires the parent exact child receipt in the same final transaction.

## Intended bounded release

Complete stop/force_stop and actual receiver/native behavior end to end first,
using accepted5e1a request/admission/owner/snapshot and the approved fixed session
accessors. Add only stop-specific dispatch/check/confirm/unknown/finish and the
minimum real wire needed for it. Start/reboot remain later5e1c-e, unsupported
version2 kinds must remain explicitly unable to use stop completion.

Protected live source/domain identity and full stable layout/BDM/topology are
checked before effects. One-use invocation and host UUID external exclusion
cover the actual helper chain. Preserve original retained LUN attachment and
ordinary devices; stop does not authorize disconnect, Cinder detach/delete,
controller removal or guest recreation. No native effects in this environment.

Required positives: running clean stop, explicit nonclean stop and already-off
qualified domain (including first-LUN race on an initially ordinary instance),
shareless and supported shared mounts with exact status/umount results. No
power send for already-off. Absence/power cache cannot clear an unrelated task
or settle a previously unresolved physical request. Preserve ordinary/unmanaged
behavior and flagoff support for completed managed topology.

Required negative/uncertain cases: delayed native worker, thrown shutdown or
destroy, domid replacement, stale owner/revision/hostABA, changed topology/BDM,
share or serial/cpu helper uncertainty, lost dispatch/finish reply, direct
untracked manager/driver call and error decorators. No repeat shutdown, recursive
destroy, cleanup after UNKNOWN or completed task based only on a later power
observation. No use of a new domain object to finish the old invocation.

Clean stop timeout and any native subcall boundary whose settled output is
ambiguous must be explicitly resolved before implementation. The original
approved5e1 rule keeps unobserved shutdown UNKNOWN; a worker return only proves
its synchronous call ended. Do not invent completed-I/O proof or silently copy
legacy fallback/retry. Explicit nonclean stop remains a required positive path.
Account serial release and CPU power-down (read their concrete implementations
and adapters), and deactivation/umount within the same protected parent. Do not
weaken share principal/reference gates or force broad unsupported-file policy.

Exact final fixed mutations and completion must validate owner/task/generation,
source snapshot and known power/native/child results, preserve topology/BDMs and
set STOPPED/taskNone atomically with terminal receipt. No generic values-map or
new workflow engine. Existing wrapper bypasses are part of this stop unit.

Meaningful tests at actual API/RPC/manager/native helper and real DB/OVO/conductor,
fake only peers. Assert no DB TX at peer entry; count sends, preserve full history
and resources on uncertainty, test both admission orders. Focused iteration then
one affected covering selection, actual version/hash/service peers if changed,
full changed-path EFW/compile/diff, preserved raw failures and final report.
Root will pin exact brief and report paths after5e1a acceptance. No taskrelease,
source writes, test executions or unit acceptance made by this preparation.
