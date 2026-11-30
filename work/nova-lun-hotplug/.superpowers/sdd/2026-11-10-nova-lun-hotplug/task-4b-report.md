# Task4b — packaged LUN hotplug client

Status: **DONE_WITH_CONCERNS, ready for independent review**.
Review follow-up HEAD: **`8a95a09af24097c5139bfbf14fdf9798cec7e272`**;
M1 fixed with34/34 package tests; targeted re-review pending. M2 remains
the disclosed byte-compilation warning qualification; no build-system redesign.
Base `64a5151644bb31ba661baf81e8c8678c8d821d34`; scoped source commit
**`ab5cd55c456d5789d5ddf0f1593b5fb47eb7fe4e` — Add packaged PVS LUN hotplug
client with safe operation polling**. Nine new files/1443 insertions, all under
`tools/lun-hotplug-client/`. Post-commit git status is clean. No server edits,
children, dependency installation, cloud/remote actions or publication.

Preparation first read4b/full4/final4a briefs/report, public API source/docs,
root package conventions and installed Keystone loaders. No standalone tools
package existed. Parent accepted the independent setuptools package, explicit
Keystone redirect/retry control and conservative remove check; implementation
waited for reviewed4a source release. Execution used tests first, sole inline
implementation, offline package verification and author self-review.

## Delivered commands and dependencies

```text
nova-lun-hotplug [global options] add SERVER_UUID VOLUME_UUID
    [--device /dev/sdX] [--idempotency-key UUID] [--wait]
nova-lun-hotplug [global options] remove SERVER_UUID VOLUME_UUID
    [--idempotency-key UUID] [--wait]
nova-lun-hotplug [global options] operation show SERVER_UUID OP_UUID [--wait]
```

Console entry point `nova-lun-hotplug = nova_lun_hotplug.cli:main`; module
`python -m nova_lun_hotplug`. Runtime: Python>=3.9, keystoneauth1>=3.16.0;
optional test extra requests>=2.25.1. Static version0.1.0, Apache-2.0 LICENSE,
setuptools>=77 for modern SPDX/license-files metadata. Existing local
setuptools80.9.0/wheel0.48.0 built the package; no resolver/install was invoked.
README documents install/auth/usage/exits, fork distinction and limitations.

Real Keystone auth/session loaders handle normal plugin OS_* variables,
password/token/application credentials, compute catalog, region/interface,
service-name or endpoint override, CA/client cert/key and explicit insecure.
Default auth=password; tests exercise actual v3password HTTP auth and returned
catalog selection. No OSC/clouds.yaml support is claimed. Global options precede
commands. Defaults:3 transport attempts (range1..10),30s socket timeout,
300s wait budget,2s poll interval; positive finite bounds are validated.

## Exact API and safety contract

- Require advertised min/max to include PVS2.108 before mutation. Always send
  `OpenStack-API-Version: compute 2.108`; OS_COMPUTE_API_VERSION/CLI override
  must be exactly2.108. No version or disk fallback. Upstream version numbering
  alone is not a PVS compatibility claim.
- Add POST `/servers/{server}/os-volume_attachments`, body exactly
  `{"volumeAttachment":{"volumeId":volume,"device_type":"lun","disk_bus":"scsi","delete_on_termination":false}}`,
  plus optional device matching `/dev/sd[a-z]+`. UUIDs normalize locally.
- Remove first GETs the attachment at2.108, requiring requested server/volume
  identity and device_type=lun, then DELETEs the standard attachment URL with
  no body.404 permits DELETE only with explicitly supplied key, preserving
  terminal detach replay. Visible non-LUN/missing-type attachments are refused.
  This approved check is UX, not atomic fencing: server durable routing remains
  authority and concurrent mode changes are not excluded. Denied attachment
  reads/visible ordinary attachments may refuse a historical replay that the
  server would allow; operation show remains read-only.
- Generate/normalize and flush one UUID Idempotency-Key to stderr before auth,
  discovery/precheck/mutation. Bounded transport retries preserve identical
  method/URL/body/key. HTTP errors, unsupported versions, invalid replies and
  redirects never trigger downgrade/status retry. Session redirect=False also
  covers auth/discovery; resource requests explicitly set connect_retries=0,
  status_code_retries=0, allow_reauth=False and log=False.
- POST200/DELETE202 require exact OpenStack-Volume-Hotplug-Operation-ID,
  Location and matching Idempotency-Key. First JSON line says accepted, with
  safe operation ID/Location/key/server/volume/kind; no native success inferred.
  Lost transport/invalid accepted identity yields unknown outcome and same-key,
  same-parameters replay guidance. Server replay does not redispatch/recover.
- Location must match same scheme/host/effective port and exact server/operation
  resource. Reject userinfo/query/fragments/arbitrary prefixes/other identities.
  Use the normal same-origin discovered versioned endpoint for requests.
- Self-review found actual4a req.application_url omits the optional URL project
  token. Parent approved one alternate: Location may omit the endpoint's last
  component only when it exactly equals the authenticated Keystone project.
  Server/operation/origin binding remains exact; canonical GET retains the
  discovered/catalog project route. Static token without project information
  cannot infer this exception. A real v3password/project-catalog RED/GREEN
  regression proves this without changing4a; a no-scope test refuses it.
- GET only `/servers/{server}/os-volume_hotplug_operations/{operation}` consumes
  volumeHotplugOperation. Validate ID, volume UUID/kind/current status/phase,
  revision/timestamps and expected volume/kind during action wait. Emit only
  id, volume_id, kind, status, phase, reason_code, revision, created_at,
  updated_at; unknown reason codes become null. No raw bodies/exceptions,
  tokens, connection_info or protected journals. Argument errors suppress raw
  supplied values too. --wait polls saved operation state, never Cinder.

Only succeeded completes --wait successfully. pending/running continue until
monotonic deadline; polling socket timeout/retry/sleep are capped by remaining
budget. Acceptance is emitted before polling, preserving ID on interruption.

| Exit | Meaning |
| --- | --- |
| 0 | Accepted no-wait request, successful status read, or observed succeeded |
| 1 | HTTP/auth/config/protocol/read transport error; no completion inferred |
| 2 | Local argument/UUID/plugin validation |
| 3 | Saved operation failed |
| 4 | Saved operation needs_reconciliation |
| 5 | Wait timeout; native outcome not inferred |
| 6 | Mutation transport exhausted/accepted identity invalid; unknown outcome |
| 7 | Required microversion/discovery absent or refused; no fallback |
| 130 | Interrupted; preserve key and any printed operation ID |

A plain show can exit0 with pending/running because the read succeeded; it
prints the actual status. Wait is not cancellation or recovery.

## Verification evidence

Cwd `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`; existing `.venv` only.
Logs and matching `.exit` files are in `task-4b-validation/` beside this report.
Full package command:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tools/lun-hotplug-client .venv/bin/python -m unittest discover -s tools/lun-hotplug-client/tests -v
```

Focused commands add `-p test_client.py` or `-p test_cli.py` before `-v`.

| Log | Observed result |
| --- | --- |
| client-red | Focused19:1 meaningful missing-LUN-schema assertion +50 absent-method/error-class errors against minimal ordinary POST scaffold, exit1 |
| client-green1 | Focused19/19, exit0 |
| cli-red / cli-red2 | Absent CLI import diagnostic, then placeholder entry9 tests/18 absent-behavior assertions, exit1 |
| cli-green1 / cli-green2 | Full28: unknown-plugin exit1-vs2 failure; then28/28 after safe classification, exit0 |
| deadline-red / deadline-green | Focused20: meaningful deadline exit5-vs1 failure; then full29/29, exit0 |
| catalog-red / catalog-red2 | Unversioned endpoint wrong request path + incorrect test assumption that Keystone rejects hostile discovery self-link host, exit1 |
| catalog-green | Full31/31, exit0; use discovered URL and assert real Keystone's safe host normalization |
| project-location-red | CLI10: meaningful project-catalog/actual4a Location exit0-vs6 failure, exit1 |
| project-location-green | Full32/32, exit0 after authenticated-project alternate |
| tests-final | Full33: fixture failed to handle Keystone probing projectless discovery root, consumed queued mutation reply, exit1 |
| tests-final2 | **33/33,0.044s, exit0** after that transport fixture correction; no production change for fixture issue |

Tests retain real Keystone Session/Adapter/request construction and CLI
loaders/v3password/catalog/TLS, doubling only external HTTP. They exercise
schema/headers/identity, lost-response byte/key reuse, unknown/error/version
cases, managed remove/replay, Location/redirects, read-only show, sanitization,
terminal/wait/timeout and local validation. Credentials are dummy fixtures.

Final style command:

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 tools/lun-hotplug-client
```

style-first/second disclosed line-length findings; **style-final2.log empty,
exit0** over final package/test Python files. No blanket E501 ignore.
Offline syntax/package/entrypoint command:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-4b-validation/verify-package.py
```

The retained script compiles every package/test `.py` in memory, builds via
existing setuptools.build_meta from a temporary copy, inspects real wheel
metadata/license/modules, then extracts and executes metadata-defined console
and module --help. **package-final2.log exit0**, both entrypoints passed;
`nova_lun_hotplug_client-0.1.0-py3-none-any.whl` retained in validation folder.
No install/build isolation/resolution/remote access. First package.log exposed
deprecated license-table metadata, corrected to SPDX with setuptools>=77.
Final build retains expected byte-compilation-disabled warnings due to
PYTHONDONTWRITEBYTECODE=1, not a warning-free claim.

`git diff --cached --check` first found a blank EOF copied with LICENSE;
**diff-check-final.log empty, exit0** after whitespace normalization, before
commit. Final wheel rebuilt after that license-only change; no redundant test
rerun. Post-commit git status empty; diff64a5151..HEAD only nine package files.

## Self-review and concerns

Author self-review read staged client/CLI/metadata and checked brief coverage,
auth/catalog/TLS, exact4a headers/schema, no downgrade, stable retries/unknown
outcome, output sanitization, origin/server/operation binding, actual project
Location interoperability and terminal exits. The project-path issue received
RED/GREEN before commit. No known scoped blocker; independent4b review remains.

Limits: socket/DNS/OS accounting can exceed nominal polling wall-clock budget;
no cancellation/native-state inference. Remove UX has the historical-refusal
and concurrency limits above; static-token projectless Location needs proven
scope. No OSC/clouds.yaml support. Python3.11/Keystone5.10.0 tested, not every
historical minimum. No unchanged Nova suites rerun; no live API/auth, native
libvirt/SAN/VM, deployment or HA qualification. Later lifecycle/adoption/recovery
and native feature gates remain; feature stays disabled by default.

## Independent-review M1 follow-up

Review `task-4b-review.md` approved with two Minor findings. Parent explicitly
requested M1 fixed before5a release, leaving M2 as disclosed build qualification.
Commit **`8a95a09af24097c5139bfbf14fdf9798cec7e272` — Classify malformed accepted
LUN operation URLs as unknown**; base ab5cd55. Two files only: client.py adds
ValueError to the existing narrow accepted-response catch; test_cli.py adds
`test_malformed_accepted_location_is_unknown_without_polling`.

The regression drives actual CLI --wait and real Keystone HTTP construction
with POST200 and malformed bracketed Location containing a dummy secret.
It requires exit6/unknown outcome, stable printed/request key and same-key
replay guidance, exactly one POST/zero resource GET, empty stdout, no raw URL,
IPv6 parser error, fixture secret or token in output. No new retry/server
contract, remote action, dependency or child agent.

Exact RED command:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tools/lun-hotplug-client .venv/bin/python -m unittest discover -s tools/lun-hotplug-client/tests -p test_cli.py -v
```

`review-m1-red.log`:11 tests, one meaningful failure exit6-vs1,0.036s, exit1.
After the one-line catch change, exact affected client+CLI command:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tools/lun-hotplug-client .venv/bin/python -m unittest discover -s tools/lun-hotplug-client/tests -v
```

`review-m1-green.log`:**34/34,0.051s, exit0**, including the one-POST/zero-GET,
key/guidance and output-sanitization assertions.

Reused the exact full-package flake8 command above:
`review-m1-style.log` empty, exit0. Reused exact `verify-package.py` command above
because production client changed: `review-m1-package.log` exit0; every package/
test Python file compiled in memory, wheel rebuilt, metadata-defined console
and module entrypoints passed. No install/resolver/build isolation/network.
M2's byte-compilation-disabled warnings remain disclosed; no redesign attempted.
`review-m1-diff-check.log` empty, exit0; staged diff check also passed. Final
self-review confirms only the intended parsing classification/test change.
Post-commit git status is empty; targeted independent re-review remains.
