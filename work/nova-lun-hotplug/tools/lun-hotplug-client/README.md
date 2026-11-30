# PVS managed LUN hotplug client

`nova-lun-hotplug` submits LUN attach/detach requests to the normal Nova
compute endpoint and reads the saved asynchronous operation. It is a separate
small Python package; importing the Nova server is unnecessary.

**This requires the PVS fork's microversion 2.108 contract.** An upstream Nova
version number alone does not establish compatibility. The client requires
discovery to advertise 2.108, sends `OpenStack-API-Version: compute 2.108`, and
requires the fork's operation headers. It never changes to another version or
to disk attachment. The feature remains disabled by default on the server;
client/unit success does not qualify real libvirt, SAN or HA behavior.

## Install and authenticate

Use Python 3.9 or newer in your usual OpenStack client environment:

```sh
python -m pip install ./tools/lun-hotplug-client
nova-lun-hotplug --help
# Equivalent module entry point:
python -m nova_lun_hotplug --help
```

Runtime dependency: `keystoneauth1>=3.16.0`. Tests use standard-library unittest
and `requests>=2.25.1` (the optional `test` extra). Installation is an operator
step; development validation here installs no dependencies and accesses no cloud.
The tested environment uses Python 3.11 and Keystone5.10.0; historical minimum
combinations have not all been tested.

Source your normal OpenStack RC file. Standard Keystone authentication plugins
use `OS_AUTH_TYPE`/`--os-auth-type` (default `password`) and their own `OS_*`
variables/options, including password, token and application credentials.
For example, `OS_AUTH_TYPE=v3password` uses `OS_AUTH_URL`, `OS_USERNAME`,
`OS_PASSWORD`, `OS_PROJECT_NAME`, `OS_USER_DOMAIN_NAME` and
`OS_PROJECT_DOMAIN_NAME`. Prefer environment variables to secrets in command
history. This standalone program does not load OSC `clouds.yaml` profiles.

Compute is selected from the authenticated catalog using
`OS_REGION_NAME`/`--os-region-name`, `OS_INTERFACE`/`--os-interface` (default
`public`) and optional `OS_SERVICE_NAME`/`--os-service-name`. An explicit
`OS_ENDPOINT_OVERRIDE`/`--os-endpoint-override` is also supported. Use the
configured compute base URL, including any deployment prefix/project. A
same-origin versioned URL from normal Keystone discovery is used for requests.
For an existing token and known endpoint Keystone's `admin_token` plugin uses
`OS_TOKEN` and `OS_ENDPOINT`; this does not fetch a catalog.

TLS verification is enabled. `OS_CACERT`/`--os-cacert`,
`OS_CERT`/`--os-cert`, `OS_KEY`/`--os-key` pass through Keystone's session loader;
`--insecure` explicitly disables server certificate verification. Global
options must precede the command. `--timeout` is the per-request socket timeout
(default30 seconds). Authentication and discovery use that setting too.
`OS_COMPUTE_API_VERSION`/`--os-compute-api-version` may only be `2.108`.
No HTTP redirects are followed, including during Keystone authentication and
discovery; configure the final auth and compute URLs directly.

## Submit and inspect

```sh
nova-lun-hotplug add SERVER_UUID VOLUME_UUID --wait
nova-lun-hotplug add SERVER_UUID VOLUME_UUID --device /dev/sdb \
    --idempotency-key ACTION_UUID --wait
nova-lun-hotplug remove SERVER_UUID VOLUME_UUID --wait
nova-lun-hotplug operation show SERVER_UUID OPERATION_UUID
nova-lun-hotplug --wait-timeout 600 --poll-interval 2 \
    operation show SERVER_UUID OPERATION_UUID --wait
```

Server, volume, operation and action identifiers must be UUIDs. Add sends:

```json
{"volumeAttachment":{"volumeId":"VOLUME_UUID","device_type":"lun","disk_bus":"scsi","delete_on_termination":false}}
```

An optional device must match `/dev/sd[a-z]+`. The CLI does not expose other
buses, types, tags or delete-on-termination flags. POST uses
`/servers/{server}/os-volume_attachments`; remove uses DELETE
`/servers/{server}/os-volume_attachments/{volume}` with **no body**.

Before DELETE, remove reads the attachment at2.108 and refuses visible
non-LUNs, missing type or mismatched server/volume identity. This is a
conservative user check, **not an atomic identity or fencing guarantee**.
The server's current durable routing/authorization is authoritative; the
precheck cannot exclude every concurrent attachment-mode change. A404 permits
DELETE replay only when you explicitly supplied `--idempotency-key`. The
server decides whether an authorized matching historical operation exists.
A newly generated key plus404 does not issue DELETE. The conservative precheck
can refuse a historical replay when an ordinary attachment is currently
visible, or attachment read is denied although historical replay would be
permitted. Use `operation show` to read saved history in those cases; it never
issues a mutation. Unadopted LUNs remain the server's rejection responsibility.

One normalized UUID `Idempotency-Key` is printed and flushed to stderr before
the first HTTP request of an action. Save it. `--attempts` bounds transport
attempts per resource request (default3, range1..10); only transport failures
are retried, with the **same key, method, URL and body**. HTTP errors, redirects,
unsupported versions and malformed replies do not trigger a fallback/retry.
Keystone's own resource retries and automatic reauthentication are disabled.

After a lost/uncertain response, preserve the key **and the original command
parameters**, including any device. Reissue that same action/key to request
server replay, or inspect the known operation ID. Do not substitute a new key
because a request timed out. Server replay returns the existing operation;
it does not redispatch or recover native effects. A pending operation with a
lost original dispatch may require explicit administrator handling.

## Output and exit status

POST200 and DELETE202 mean **durable acceptance**, not physical completion.
The program verifies `OpenStack-Volume-Hotplug-Operation-ID`, `Location` and
returned `Idempotency-Key`. It prints a JSON line with `status: "accepted"`,
operation ID, canonical Location, key, server/volume IDs and kind. Save this
line before waiting. Relative Location is supported; it must resolve to the
same scheme/host/effective port and exact requested server/operation path.
For catalogs ending in the authenticated project ID, the server's projectless
`application_url` form is also accepted. This exception requires matching
authenticated scope; a token with no project information cannot assume it.
Operation GET uses the canonical catalog/discovered route including any
project component, with the same server and operation IDs.
Userinfo, query, fragments, cross-origin URLs and resource redirects are
rejected before any authenticated operation GET.

`--wait` reads only
`GET /servers/{server}/os-volume_hotplug_operations/{operation}` and consumes
`volumeHotplugOperation`. It does not poll Cinder or infer attachment state.
A second JSON line reports the saved operation when terminal. Read-only
`operation show` prints the same safe fields without making a new action.
Only `succeeded` means successful completion. `pending`/`running` are still
in progress; an ordinary show command may return them with exit0 because the
read succeeded. A no-wait accepted command also exits0 for acceptance only.

| Exit | Meaning |
| --- | --- |
| 0 | Accepted action, successful read, or observed succeeded with `--wait` |
| 1 | HTTP/auth/configuration/protocol/read-transport error; no completion inferred |
| 2 | Invalid command, identifier, plugin or local argument |
| 3 | Saved operation failed |
| 4 | Saved operation needs_reconciliation |
| 5 | Wait deadline reached; native outcome is not inferred |
| 6 | Mutation transport exhausted or accepted response identity invalid; unknown outcome |
| 7 | Required version/discovery unavailable or refused; no fallback |
| 130 | Interrupted; preserve key and any printed operation ID |

`--wait-timeout` (default300 seconds) starts after initial auth/discovery and
bounds polling/retry scheduling with a monotonic clock. Each polling request's
socket timeout is capped by the remaining budget; `--poll-interval` defaults
to2 seconds. These are finite positive values. Socket timeouts are not a hard
process-kill deadline: DNS/OS scheduling and connect/read timeout accounting
can exceed the nominal wall-clock budget. A timeout or interrupted client
does not cancel native effects. Authentication, policy and cell availability
errors remain explicit read errors. Admin-only deleted-server history follows
the server's policy and does not gain permissions from this client.

Output reprojects the safe operation fields only: `id`, `volume_id`, `kind`,
`status`, `phase`, `reason_code`, `revision`, `created_at`, `updated_at`. Current
phases/statuses and UUID identities are validated; unsupported reason codes
become null. Invalid/mismatched replies fail closed. Errors use fixed messages
and HTTP codes, never raw response bodies, credentials, connection information
or protected journal data. There is no HTTP debug flag.

## Local development checks

From the Nova checkout with the existing environment:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tools/lun-hotplug-client \
    .venv/bin/python -m unittest discover -s tools/lun-hotplug-client/tests -v
```

The tests run real Keystone loaders, sessions, adapters and request construction
against a local in-process HTTP transport double; they never contact a cloud.

## Administrator acceptance of existing legacy LUNs

The PVS2.108 adoption commands review and accept existing connected LUNs without
changing their guest addresses or storage connections:

```sh
nova-lun-hotplug adoption preview SERVER_UUID
nova-lun-hotplug adoption accept SERVER_UUID \
  --inventory-digest sha256:DIGEST \
  --expected-revision absent \
  --idempotency-key ACTION_UUID --wait
nova-lun-hotplug adoption show SERVER_UUID ADOPTION_UUID --wait
```

Use the exact digest and revision from preview. `absent` sends JSON `null`;
integer `0` means an existing revision-0 topology. The CLI never refreshes a
stale digest or accepts a preview automatically. If omitted, one UUID key is
generated and printed before authentication/HTTP. Save it with the request for
retries after an unknown transport outcome. `accept` requires HTTP202 and
validates `OpenStack-LUN-Adoption-ID`, the returned key and same-origin Location
under `/servers/{server}/os-volume_lun_adoptions/{adoption}`. It deliberately
does not accept an attach/detach operation Location. Existing operation response
schemas remain separate.

Preview/status output is whitelisted, including nested volume/controller
entries. Polling reads saved status only. `open` is pending, `succeeded` means
atomic topology publication, and `cancelled`/`failed` mean no successful
acceptance (exit3); timeout remains unknown (exit5). These commands do not
perform physical attachment, detach, cleanup, power operations or recovery.
Adoption remains available when new LUN attach is disabled, subject to the
shared rollout, backend and volume-type eligibility requirements. Public
adoption recovery/disposal is a later integration; an abandoned reservation
must not be treated as permission to use legacy detach.
