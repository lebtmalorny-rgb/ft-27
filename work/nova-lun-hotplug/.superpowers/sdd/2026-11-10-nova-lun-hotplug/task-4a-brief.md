# Task4a — public API and admission

Read task-4-brief.md first for binding full Task4 requirements, then the
preparation in task-4-report.md and the final reviewed task-3d-report.md.
Implement all server-side Task4 requirements: schema/microversion, attachment
API routing, safe operation resource/history, authorization/idempotency,
admission and owning-compute capacity, narrow DB/OVO replay/latest reads,
policy/views and tests. The packaged client is the subsequent Task4b unit;
full Task4 remains incomplete until4b is reviewed.

Exact accepted public spellings (also in the approved design):
- PVS microversion2.108, POST200 and DELETE202.
- OpenStack-Volume-Hotplug-Operation-ID and Location response headers.
- GET /servers/{server_id}/os-volume_hotplug_operations/{operation_id}.
- Idempotency-Key UUID request header, normalized and scoped as in full brief.

Legacy unmanaged LUN adoption itself remains Task5; at this stage fail safely
before effects for an unadopted LUN, never fall back to ordinary legacy detach.
Preserve existing ordinary disk/cdrom behavior, including existing2.107
device_type response fields. No unrequested new bus matrix or non-null LUN tags.
Use existing object/conductor contracts and exact reviewed request shapes.

Tests must cover actual request/response behavior, scoped replay including
removed BDM, safe deleted-instance history and unavailable-cell distinction,
secret sanitization from real native_intents, old-version detach/DOT/swap
protection, owning-compute limits and actual serialization of added read APIs.
Use meaningful RED/GREEN, one final affected selection, current local runner
limits and no remote cloud actions. No child agents or dependency setup.

Commit scoped files and write task-4a-report.md with exact API/OVO/version
contracts, commands/results/logs and self-review. Keep a stable, documented
client contract for4b; return only status, commits, tests and concerns.
