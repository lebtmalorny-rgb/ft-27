# Task 3a report

Status: DONE. Implementation commit: `1c960b4` — Seal LUN native phase intents and isolate single-attempt Cinder mutations.

The commit changes only ten task-owned production/test files. This report and its adjacent `task-3a-validation/` evidence folder are intentionally local under the checkout's ignored `.superpowers` directory. No feature endpoint/coordinator, remote service, source archive, dependency or validation-harness change was made.

## Journal interface and consumer contract

- Repository: `seal_native_intent(context, operation_id, expected_revision, phase, payload, owner) -> operation_dict`.
- OVO: `VolumeHotplugOperation.seal_native_intent(expected_revision, phase, payload, owner)` refreshes the object from the committed row, like dispatch/update.
- New DB/OVO field: `native_intents`, initially `{}`. Each registered phase is sealed as `native_intents[phase] = {'payload': <nested JSON dict>, 'sha256': <hex digest>}`.
- The digest is SHA256 of UTF-8 `jsonutils.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False, default=None)`. The entire stored map is likewise canonical JSON. JSON types survive DB and local/remote OVO serialization.
- A trusted internal dictionary is required; missing/unregistered phases, stale revisions, wrong owner, changed instance guard or lost topology active-operation guard fail. NaN and non-JSON objects are rejected. Native arguments are not accepted from tenants.
- Seal is permitted only while the registered phase is NOT_SENT. A semantically identical seal with the current revision returns the existing row without increasing its revision; different content conflicts. Even an identical seal after dispatch conflicts.
- Ordinary update cannot write/remove the new field. Phase transitions preserve the sealed map. A locally modified/serialized OVO cannot rebind it in the repository. Dispatch now requires the phase to be sealed as well as NOT_SENT, with all existing owner/instance/topology/CAS and unresolved-effect guards.
- Consumer sequence: register phase with update, derive and seal exact effect arguments or immutable references+hashes, persist dispatch, then issue exactly one effect using the persisted payload. Do not recompute effect arguments after dispatch. DISPATCHED/UNKNOWN never becomes dispatchable again; observe and reconcile instead.
- The payload is cell-local sensitive internal data. Consumers must not put credentials/connection secrets into topology or a public response. This generic layer does not decide which identities, connection-info/XML hashes or alias/address values each future phase requires; adapters/coordinator must define and validate their phase-specific payload schema.

Migration/model/object strategy: the journal migration `b6d4e2a9017c` and OVO 1.0 are explicitly new/unreleased, with no deployed users per the brief. The original migration was extended coherently, and the OVO stays 1.0 with its expected fingerprint updated to `1.0-332242b1995036eac73844b08f868826`. The existing compatibility rejection below 1.0 remains. SQLite full migration walk and model synchronization both passed. An already-created development database from the previous branch shape must be recreated/migrated separately; this is not a deployed-schema upgrade promise.

## Cinder interface and consumer contract

`API.get_lun_volume(context, volume_id) -> dict` uses microversion 3.63 and returns exactly:

```python
{
    'id': '<requested volume UUID>',
    'volume_type_id': '<actual volume type UUID>',
    'encrypted': False,          # actual JSON bool, not a default
    'multiattach': False,        # actual JSON bool, not a default
    'status': '<nonempty status>',
    'project_id': '<nonempty owning project>',
    'attachments': [],           # volume view's list
}
```

The getter uses `volume_type_id`, never legacy `volume_type` (a name). It fails with `LunHotplugUnsupported` if identity mismatches, type UUID is absent/not UUID-like, encrypted/multiattach is absent/nonboolean, owning project is absent/empty, or status/attachments has an invalid/missing shape. It reads project identity from `os-vol-tenant-attr:tenant_id`; deployments/policies that omit it are unsupported by this strict path. False booleans are legitimate values; missing values are not silently converted to false. It returns metadata for the consumer to authorize/validate; it does not itself reject encrypted or multiattach volumes. Existing VolumeNotFound/connection/invalid-input translations remain applicable.

Important Cinder view assumption confirmed by the controller's source inspection: the volume attachments view includes attached rows and does not prove the absence of reserved/attaching attachments. Task 3c admission must additionally call `attachment_get_all(context, volume_id=volume_id)` and evaluate all attachment reservations. Do not infer an unreserved volume from an empty `get_lun_volume()['attachments']` alone.

New APIs, all at 3.44:

- `attachment_create_once(context, volume_id, instance_id, connector=None, mountpoint=None) -> normalized attachment dict`.
- `attachment_update_once(context, attachment_id, connector, mountpoint=None) -> normalized attachment dict`.
- `attachment_complete_once(context, attachment_id) -> None`.
- `attachment_delete_once(context, attachment_id) -> None`.

Create/update reuse `_translate_attachment_ref`: connection data is under `result['connection_info']['data']`, with driver_volume_type and existing normalized attachment metadata. A shared `_lun_connector` deep-copies connector data and adds mountpoint only when not already specified. The existing exception translators are reused; new methods contain no exception-body/request logging. Delete translates explicit 404 to VolumeAttachmentNotFound rather than swallowing it. A timeout/500/504 is not converted into success or absence.

`cinderclient(..., single_attempt=True)` creates an isolated client with installed cinderclient-compatible `retries=0`, `connect_retries=0`, and `status_code_retries=0`. `_SingleAttemptSession`, a scoped Keystone adapter wrapping the shared session, also forces zero connect/status retries per native request, disables reauthentication and redirects, and suppresses HTTP request/response body logging. Unexpected redirect responses raise a fixed-message ClientException without reading/logging an unsafe exception body. The shared session is not mutated. Read-only endpoint/auth/version discovery remains separate setup. The legacy factory default and legacy attachment methods/decorators are unchanged, including retry count, logging and delete-404 semantics.

The once methods are an execution primitive, not a durable replay guard on their own. Task 3c must call them only after winning the journal dispatch CAS and must never invoke them again for DISPATCHED/UNKNOWN, including after process restart or transport timeout. Successful native create/update results still need durable observation by the coordinator; this task does not claim to resolve an ambiguous Cinder create without an observable attachment identity.

## TDD and validation evidence

All commands ran in `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug` using the existing local `.venv`, with actual test process exit statuses captured directly by exec. Full output is preserved under `task-3a-validation/`.

1. Journal tests were added first, then:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.db.main.test_lun_hotplug.LunHotplugTest.test_unsealed_phase_cannot_dispatch nova.tests.unit.db.main.test_lun_hotplug.LunHotplugTest.test_native_intent_is_canonical_immutable_and_separate nova.tests.unit.objects.test_lun_hotplug.LunHotplugObjectTest.test_topology_serialization_and_mutation_encapsulate_repository
```

RED exit **1** (`journal-red.log`): `Ran 3 tests`, `FAILED (failures=1, errors=2)`. The meaningful existing-behavior failure was unsealed dispatch returning a row with `phases={'attach_live': 'DISPATCHED'}` instead of conflicting. The immutable payload/rebind/removal test and OVO serialization test stopped at the absent `seal_native_intent` API. These are missing-contract errors, not a claim that their later assertions ran on the baseline.

After implementation:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.objects.test_lun_hotplug
```

GREEN exit **0** (`journal-green.log`): `Ran 37 tests`, `OK`. This exercises seal/hash/idempotency, rebind/removal rejection, nested serialization, retained owner/instance/topology guards, immutable IDs, admission races, existing no-replay behavior, and guarded finish. Supplemental self-review tests later added explicit retained-topology-cache seal rejection and a locally modified serialized OVO dispatch that must reload the original sealed payload; both are included in final validation.

2. Cinder tests were added before production APIs. Command:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.volume.test_cinder.LunCinderApiTestCase
```

Initial fixture diagnostics exposed an unavailable `requests_mock.Fixture` and missing auth plugin in the test harness setup; corrected to `requests_mock.Mocker` plus a real static token auth plugin without changing dependencies/harness. The retained RED (`cinder-red.log`) exits **1**, `Ran 12 tests`, `FAILED (errors=11)`: absent `attachment_*_once`, `get_lun_volume`, and unexpected `single_attempt` factory keyword; the legacy retry probe at this point also had the missing-auth fixture error. The test body error envelope was subsequently corrected to the actual cinderclient error response shape. These diagnostics are not represented as product failures.

GREEN exit **0** (`cinder-green.log`): `Ran 12 tests`, `OK`. Tests use the actual installed cinderclient managers, SessionClient, Keystone adapter/session and requests; only HTTP peers and read-only discovery selection are substituted. For **each of four mutations**, server 500/504, connect/read timeout and 307 redirect each produce one native request and propagate an error. Success result/body shapes, client constructor retry settings/isolation and 404 translation are checked. Legacy update/delete still issue **five** native requests for 500 and 504. The strict reader checks real type UUID versus name, missing fields, 3.63 wire header, and unchanged legacy get naming behavior. Final regression also asserts no native HTTP request/response body logger calls on the error paths.

3. Expected object fingerprint RED:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions
```

Exit **1** (`object-version-red.log`): expected previous fingerprint `277365...`, actual `332242...`. Updated the new/unreleased 1.0 fingerprint as described above. All object version tests pass in final regression.

4. Final affected regression command after self-review and style fixes:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.db.main.test_lun_hotplug nova.tests.unit.objects.test_lun_hotplug nova.tests.unit.objects.test_objects nova.tests.unit.volume.test_cinder nova.tests.unit.db.main.test_migrations
```

Exit **0** (`regression-final.log`): **239 tests run, 228 passed, 11 skipped**, `OK (skipped=11)`. Skips are MySQL unavailable (could not connect) and PostgreSQL unavailable (no DBAPI); SQLite migration walk and schema/model sync both pass. Existing pbr/distutils and eventlet deprecation warnings remain; output is not warning-free. An earlier full run before supplemental topology/serialization tests also exited 0 (238 tests/11 skips); only the final full log is retained as delivery evidence.

`git diff --check` exit **0**, no output. No dependency installation or test runner modification.

## Files and self-review

Production: `nova/db/main/lun_hotplug.py`, `nova/db/main/models.py`, journal migration, `nova/objects/lun_hotplug.py`, `nova/volume/cinder.py`.

Tests: `nova/tests/unit/db/main/test_lun_hotplug.py`, `nova/tests/unit/db/main/test_migrations.py`, `nova/tests/unit/objects/test_lun_hotplug.py`, `nova/tests/unit/objects/test_objects.py`, `nova/tests/unit/volume/test_cinder.py`.

Self-review checked immutable client request/native intent separation; ordinary update allowlist; seal owner/revision and freshly loaded guard checks; no dispatch without sealing; no transition can replace intent; real transport retry boundary and no mutation of the shared session; unchanged legacy retry/translation bodies; strict missing-metadata behavior; coherent unreleased migration/model/OVO; no external effects/feature exposure. Added retained-topology and altered-serialized-object regression coverage and assertions suppressing native HTTP body logging. No correctness concern remains within this unit's stated scope.

Limits: macOS shimmed unit environment from validation/README.md; no Linux privsep, production MariaDB concurrency, QEMU/libvirt/SAN, guest hotplug, live Cinder/Keystone, HA/fencing or deployment acceptance. The feature remains unexposed. Next units must define phase-specific immutable payload schemas, preflight all Cinder reservations, enforce the journal-before-effect consumer sequence and reconcile ambiguous outcomes without replay. No power operation or controller hot-unplug was added.
