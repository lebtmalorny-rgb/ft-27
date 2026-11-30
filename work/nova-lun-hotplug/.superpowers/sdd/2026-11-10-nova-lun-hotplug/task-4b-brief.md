# Task4b — packaged LUN hotplug client

Read task-4-brief.md and reviewed task-4a-report.md first. Complete the client
part of the accepted Task4 contract against the actual4a API; do not modify
server behavior to make a test double pass. A small separate package under
tools may wrap the standard server volume-attachment POST/DELETE APIs, using
normal Keystone auth/session/catalog/compute endpoint, TLS/region/interface
settings. This packaging choice was accepted during read-only preparation.

Require/discover PVS2.108, no disk fallback. Add accepts server/volume UUIDs,
LUN/scsi/false delete_on_termination and optional supported guest device.
Remove chooses safe managed detach. Generate/print one UUID Idempotency-Key
before first request or preserve supplied key; bounded transport retry must
reuse that exact key/payload. Parse operation ID/Location and --wait by the
operation status, not Cinder volume status. Terminal failure, needs_reconciliation
and timeout are explicit non-success results; never imply attachment success
from HTTP acceptance. Avoid forwarding credentials to arbitrary cross-origin
Location. Read-only operation lookup should allow the user to inspect a prior
action after interruption without issuing a new mutation.

Provide installable metadata/entry point, concise usage/exit-status/auth docs,
explicit fork microversion distinction and existing dependencies as declared
requirements. No new dependency installation is required here. Use real
request construction and HTTP transport doubles for schema/headers/identity,
retry/unknown/polling/unsupported-version/error cases, no actual cloud access.
Do not expose tokens, connection_info or raw protected journals in output.

Meaningful RED/GREEN then focused final package tests and syntax/style checks;
no repeat of unrelated server suites unless changed. No child agents, remote
actions or publication. Commit scoped files, write task-4b-report.md with exact
CLI/API contracts, commands/results/logs, self-review and limitations. Return
only status, commits, test summary and concerns.
