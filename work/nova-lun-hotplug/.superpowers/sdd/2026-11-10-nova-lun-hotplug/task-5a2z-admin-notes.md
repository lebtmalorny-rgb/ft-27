# Task5a2z ordinary management handoff

Read-only root inspection while NIC owns source; no implementation or tests.
This supplements the approved narrow `nova-manage device_mutation` surface in
the closure brief. Recheck names against accepted packages before use.

## Reuse the existing management and cell pattern

`nova/cmd/manage.py` registers command groups in `CATEGORIES` and uses `@args`
plus `@action_description`. `VolumeAttachmentCommands.show` demonstrates the
admin-context and `context.target_cell` pattern, but its unrestricted BDM/CI
printing and raw exception output are not the projection for this command.

Require explicit cell UUID and instance UUID, and token UUID for a specific
show/action. Also expose bounded safe open-operation discovery for that instance
using the existing repository/OVO `list_open(instance_uuid, project_id)`: the
ordinary API intentionally does not return a public token. Operators must not
need SQL or an internal log to learn the token UUID. Require explicit project
identity when it cannot be derived safely from the live instance, including
retained deleted-instance lookup; never substitute the administrator's project.
Resolve the cell via
`objects.CellMapping.get_by_uuid`, enter the sanitized `context.target_cell`
copy, then obtain the token and require exact instance/project binding. Where a
live instance mapping exists, it must agree with that cell; absence for retained
deleted-instance history must not force a blind all-cell scan or erase history.
Unknown cell, wrong instance, lookup failure and conflict are distinct bounded
outcomes. Do not expose cell connection URLs, protected plans, CI, requests,
receipt payloads or arbitrary exception strings in normal output.

Use the accepted repository/OVO APIs; `nova-manage` may have local database
access but that is not permission to bypass typed repository transactions.
Saved-state show does not inspect a domain, reconnect devices or perform repair.

## Concrete stable-retry trap in the current revoke wrapper

`nova/compute/device_mutation_repository.py:revoke_no_inflight` requires
`expected_revision`, `expected_owner` and `action_key`. The DB implementation
checks administrator context before lookup, hashes all three inputs with token
and instance/project identity, checks action replay before current revision,
then validates the exact owner and absence of inflight phases. Revocation changes
the current owner/generation. Its stored action result is the post-revoke row;
it is not an immutable copy of the old expected-owner input.

Therefore a CLI retry must not re-derive `expected_owner` from the newly fetched
row while reusing the old revision/key: that changes the action hash and breaks
exact replay. The minimal existing-contract solution is an explicit typed
expected-owner argument, obtainable from safe show output and reused verbatim
on retry. Its exact fields are `role`, `id`, `generation`, `host`, including
legitimate nulls; generation is an integer, never bool. Validate the complete
shape rather than forwarding arbitrary JSON. This is a comparison input, not
permission to execute an arbitrary owner/handler or alter ownership directly.

Keep expected revision and UUID action key mandatory. Do not weaken the DB
hash/owner check, silently fetch a replacement owner, or invent transport retries
to hide a reply loss. Confirmed-resource revocation remains held (`revoked`),
whereas the no-resource no-inflight branch may close `cancelled`. DISPATCHED or
UNKNOWN cannot be force-released by this surface.

## Focused acceptance for the wrapper

Use actual command dispatch, targeted cell context and real repository/OVO/DB
with transport/native peers only where needed. Cover bounded open discovery
without a previously known token and safe retained/deleted show,
wrong cell/instance, policy/admin denial, malformed UUID/revision/owner, exact
lost-reply retry after owner changes, same-key different input conflict,
no-effect cancellation, confirmed resources remaining held and inflight refusal.
All-confirmed reconciliation must use the closure brief's exact verification
and finalization contract, not call revoke to label the result successful.
The tests must inspect safe output and absence of native/cloud calls as well as
exit codes. No test or source change has been performed for these notes.

PVS WAITING discovery handoff: consume the accepted PVS repository/OVO method
and owner shape for all inspectable unclosed events. An execution `_open` filter
excluding WAITING must not silently hide queued/stale records from nova-manage
discovery by explicit cell/instance/project. Event APIs do not return their
internal token IDs. Preserve bounded safe projections and exact authorization;
include no-effect unadmitted cancellation using the real record/receipt contract,
never reconstitute effect authority or add a public HTTP token family.
