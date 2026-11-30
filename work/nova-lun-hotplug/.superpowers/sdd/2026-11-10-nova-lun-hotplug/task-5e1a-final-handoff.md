# Accepted5e1a handoff — finite local-power admission only

Full1fe710bb5484e12afa41972f48d04e196bdafcef..
294ff14ec84b56dedd286ebf203aaf5d45b34603 (initialedb8709 + I1fix294ff14).
Root read full report/reviews/raw evidence; source/ORM scope accepted. No actual
stop/start/reboot API/RPC/native body implemented. Full5e1 remains mandatory.

Private OVO InstanceDeviceMutation.local_power_admit(context,token_id,
instance_uuid,project_id,host,initial_owner,action,arguments) returns protected
journal dict. initial_owner exact api role/id/host/generation0, API host distinct
from compute host. Stop arguments clean_shutdown bool; start {}; reboot exact
SOFT/HARD. Fixed requestv2, no caller version/snapshot evidence. Stop active/error
→powering-off; start stopped→powering-on; soft active→rebooting; hard active/
stopped/paused/suspended/error→rebooting_hard. Initial taskNone mandatory. Existing
v1lifecycle_stop placeholder corrected but it is not a power API.

Exact nondeleted host nova-compute service>=75 publication UPDATE anchor (preserves
report_count/updated_at), then conditional populated Instance FORUPDATE read,
then topology/snapshot locks/reads, then original-counter CAS and task, then
journal. Snapshot is before own counter/task mutation; ordinary generic barrier
keeps CAS-first behavior. Service disabled/forced_down do not reject admission
or prove readiness/fencing. No external IO inside transaction.

Protected action_receipts.local_power: version1; source(host,node,vm_state,
task_state,power_state,image_ref,generation original admission counter); full
topology orNone; current volume bindings/attachment/CI; policy_rows; policyNone
or actual succeeded boot policy receipt; initial_owner. Not native generation.
Policy includes token_id/generation/request_hash/order/immutable historical
binding/current_binding. Stable boot identity equality excludes only historical
BDMattachment_id; current attachment authority remains current volume snapshot.
Explicit clear has real order[] receipt, distinct from no policy. Existing PVS
write/completion equality unchanged. No XML/native/boot descriptor update here.

Exact token replay validates instance/project/kind/request/host/initial_owner,
no counter/task/owner rewrite. Fixed generic handoff to admitted compute with
next_step exactlykind and no phases, existing claim CAS/owner/generation checks.
Generic seal/apply/dispatch/grants/finish/reconcile explicitly refuse newv2
power kinds. No native scope constructed. No-effect admin revoke restores only
own original task with current owner/revision/source; any phase/result refuses.
Stale owner, DISPATCHED/UNKNOWN and claimed history retained.

Session.topology/source_binding/bindings expose original request data;
TargetSession keeps destination bindings override. Startup, target, actual
builder/pre_live consumers use accessors; existing type/owner/provenance retained.
Later LocalPowerSession may override these reads, but must use own fixed OVO/DB
power actions/grants. Never invoke startup admission or fake startup request.

OVO DeviceMutation1.12/MIN1.12/hash526795798d2a3f73b3984c1fccecb235;
service75; computeRPC6.10 unchanged (no compute wire change in5e1a), scheduler4.6,
conductorobjectRPC3.0,Topology1.1. Existing targetfloor74 prior contract retained.
Actual SQL-disabled conductor/new method, old1.11 refusal and object fingerprint
covered. New actual stop wire requires consistent new contract/version handling.

Initial205pass34.676s, late serviceflags28pass2.140s; I1focusedRED2(1fail/1pass)
→GREEN2, final requested3modules97/97(5.608s). Full13paths EFW/compile/diffs0;
rawlogs and complete failures/commands in task-5e1a-report.md. I1reviewApproved,
M1knownwarnings/shims retained. SQLite statement trace/MySQL/Postgres compilation
is not real row scheduling; Task7 both-interleavings/backend/Galera gates. No
native/sysfs/cloud/power actions, installs, deployment/activation/push/merge.

Next5e1b actualstop,5e1c config/readiness+bootoverlay,5e1d start/hard,5e1e soft/full
publication;5e2-4/f/g/h/6/7 remain. Read stop preparation and root decisions rather
than re-auditing prior units. Original incomplete5e1 report/escalation preserved.
