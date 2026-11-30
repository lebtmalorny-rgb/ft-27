# Task5c — target qualification and regenerated LUN identity

Current I1/I2 correction: see the final section for service73 / computeRPC6.9 / OVO1.10 and correction evidence. Earlier version statements describe the original reviewed batch.

Status: implementation and bounded local validation submitted for independent review. This is not independent acceptance, deployment qualification or permission to enable the feature.

Base: `db5289075e6009fe8449e74a6999f0adadfc8c1e` on `feature/lun-hotplug`. The interrupted author's source and raw evidence were retained. Recovery continued from the actual dirty tree, not the older work checkpoint. Local commit is recorded below after final static checks.

## Result and exact boundaries

One Nova-owned root Placement trait, source-cell request qualification, unclaimed single-instance scheduling, receiver preflight and genuine delegated target connection receipts now provide the shared destination contract. Managed regeneration uses the admitted startup/target binding, checks fresh Cinder transport authorization, connects under a winning native scope, verifies the saved whole-device WWID, configures the backend under that same scope and records the exact receipt before domain use. Missing-domain startup builds one whole guest; ordinary disk/CD-ROM, native LUKS1 and external LUKS2 restoration use the qualified ordinary adapter rather than the live attach body.

Same-owner startup writes only the current BDM's permitted CI fields atomically with its receipt. Target preparation writes only the destination receipt, preserving the source BDM, attachment and CI. A changed host path with the same saved WWID succeeds. Wrong WWID/connect uncertainty retains UNKNOWN and does not disconnect, retry, launch a guest or authorize source migration.

The actual managed `pre_live_migration` storage/config stage returns `PreparedVolumes`, **not** `LibvirtLiveMigrateData`. A genuine `TargetSession` and complete exact destination BDI set are required before the first connection. Direct legacy managed calls without that owner are held. Images, VIFs, consoles, CPU power and full live-migration continuation remain the actual5g producer's work. The partial stage cannot be interpreted as successful full legacy preparation.

Offloaded unshelve source admission is a fixed source-only conductor contract. It requires authoritative `SHELVED_OFFLOADED`, `host=None`, `node=None`, `task_state=None`, source cell, current conductor Service and exact owner/generation. It neither substitutes the destination into the source Instance nor grants conductor native work. Actual API/task/image/attachment/unshelve producer work remains5e.

## Frozen versions and interfaces

- Compute service **72**; compute RPC **6.8**, with explicit `check_lun_target` support and hard refusal before send on older peers.
- Scheduler RPC **4.6**; `select_lun_candidates(context, spec_obj, instance_uuid, authority)` has explicit old-scheduler rejection. Ordinary `select_destinations` remains unchanged.
- `InstanceDeviceMutation.VERSION = MIN_VERSION = 1.9`; pinned fingerprint **`1.9-998ae2aca37944ba3e4bc90bff31a64e`**. Downgrade to1.8 refuses. No schema migration or dependency change.
- Exact owned trait **`CUSTOM_NOVA_LUN_TARGET_V1`**. `supports_lun_hotplug` remains only the baseline capability. `supports_lun_target()` checks the persistent device-mutation gate, KVM/x86_64, installed selected storage adapters and native SCSI disk/LUN capability. New-attach flag off does not remove qualified restore support. ResourceTracker explicitly adds/removes only this owned trait, retaining unrelated custom traits.
- `lun_target.reference(session, spec)` seals proposed Flavor/ImageMeta primitives in `target_request`, returning exactly `{token_id, revision, owner}`. `source` resolves InstanceMapping and rechecks the current startup journal in the source cell. `require_request` verifies proposal equality, adds `RequestSpec.root_required` and fixes the requested destination to that source cell. Mapping/DB/stale-reference failures propagate rather than becoming unmanaged absence.
- `qualify_target(context, spec, authority, target, report, rpc)` requires target keys exactly `{host, node, cell_uuid, root_provider_uuid}`; same source cell, HostMapping, ComputeNode host/node/UUID/service association, current Service72+, enabled/not-forced-down service, actual root provider/name and its own trait. Child/sibling traits cannot supply root qualification. It calls the receiver with authority intact.
- `ComputeManager.check_lun_target` / `receive_preflight` revalidate the source and exact receiving host, Placement/service identity, sealed image/flavor and domainless native compatibility. `NativeAdapter.target_preflight(topology, bindings, image_meta, flavor)` pins the canonical saved machine, validates the complete saved frontend and retained controllers, hardware properties/flavor storage layout, native machine and SCSI disk/LUN capabilities. It does not require a target domain, connect storage, define a domain or allocate consoles.
- Fixed OVO target methods: `target_request(...owner, proposal)`, `target_delegate(...owner, target, bindings)`, `target_claim(...target, executor)`, `target_check(...owner)`, `target_dispatch(...owner, phase, intent)`, `target_confirm(...owner, grant, result)`, `target_unknown(...owner, grant)`. All include token ID/current revision and operate through conductor/OVO. Delegation binds the full volume set; only target attachment/CI may differ. Same-VM overlap is permitted; the source journal's current BDM remains independently checked.
- `TargetSession(compute, context, instance_uuid, authority, target)` performs receiver preflight, then a one-time exact target claim. `TargetInvocation` is created only from a winning dispatch. Phases are `target_connect:<bdm_uuid>`; intent envelope is `{arguments, target, owner}`; target owner is `{executor, host, node, generation}`. Replay/claim reply loss does not reconstruct a native invocation.
- `PreparedVolumes` is a frozen internal dataclass with `token_id`, `revision`, `target`, `bdms` (tuple of prepared migration BDM configs). It is an explicitly incomplete storage stage. Mutable nested DTOs are not authority:5g must reload and validate current protected receipts/owner/revision before continuation, never trust a copied DTO as a capability.
- `unshelve_admit(context, token_id, instance_uuid, project_id, conductor_host, executor, source_cell_uuid, enabled)` is a separate OVO entry. It takes the current `nova-conductor` Service(host,binary,version>=72,enabled,not-forced-down) anchor before the instance and journal. It fixes action=unshelve and role=conductor, stores source_cell_uuid and actual conductor host. `lun_target.offloaded_unshelve(context, instance_uuid, conductor_host)` resolves the API mapping and enters the source cell, returning `OffloadedUnshelveSession`. General `startup_admit` rejects a hostless compute call. Both its convenience class and authoritative startup dispatch prohibit conductor native effects. Service serialization is not fencing, liveness proof or effect settlement.

## Connection and ordinary receipt contract

`lun_startup.connect_volume(driver, instance, session, binding, configure=None)` rechecks authoritative bindings and fresh Cinder attachment outside DB transactions before dispatch. Completed LUNs require saved WWID and exact BDM/volume/attachment/device semantics. Complete normalized authorized protocol/target-LUN mapping is sealed before connect; physical whole-device inspection and saved-WWID comparison precede backend construction. Equal path alone is not identity. No missing-WWID discovery fallback exists for completed allocations.

`storage_contract.regeneration_intent` pins exact version1 fields `version, action, instance_uuid, bdm_uuid, attachment_id, volume_id, connection_sha256, connection_identity`; ordinary bindings add exact `encryption`. Ordinary mapping preserves independent encryption/read-only/multiattach semantics without passing decrypted paths through the whole-LUN inspector. Ordinary output is exactly `{connection_info}`; LUN output adds exact safe `identity`. CI validation permits only local `data.device_path`/`data.multipath_id` changes and validates the original authorized mapping. Protected key material is not copied into status/errors/API payloads; the encryption descriptor uses the existing key-reference/adapter path.

The same-owner startup `confirm` validates and atomically updates the exact current BDM plus receipt. Target `confirm` validates the same result but changes only its phase result, keeping the original source attachment/CI for later cleanup. An offloaded source can have no old attachment; the added positive test delegates a real new destination attachment and preserves that empty source binding after connection.

Actual `_get_guest_config` retains one `ManagedGuest`, deferred volumes, full frontend validation before connections, boot/address/IOMMU preservation, and final placeholder exclusion. It never calls unrestricted `vol.save` for managed regeneration. Empty retained-controller and flag-off cases are retained. Existing-domain resume validates both XML scopes against confirmed CI; missing-domain startup consumes its prepared whole-guest configuration once under the resume grant.

## Route and evidence matrix

| Route | Implemented shared/consumer behavior | Evidence / remaining actual producer |
| --- | --- | --- |
| Managed startup/resume | Existing-domain and missing-domain positive paths, exact CI, mixed ordinary disks and crypto, flag-off restore | `test_lun_startup`, actual builder tests; broader lifecycle producers5e remain mandatory |
| Scheduled target | One admitted instance; trusted root requirement before candidates; survives network replacement, serialization and retry; copied HostState/RequestSpec; no claim or group/resource consumption | Scheduler manager candidate-route and full ordinary scheduler regressions; actual conductor transfer/claim ordering integrated by5f/g |
| Direct/forced/alternate qualification | Same fixed target identity/preflight contract; source-cell and current receiving support; zero allocation writes by qualification | Four admitted actions cold/live/evacuate/unshelve; exact target/old-service/root mismatch controls; producers must qualify every actual selected/direct/alternate target |
| Native destination | Canonical domainless saved frontend, retained controller and disk/LUN capability check | Actual NativeAdapter preflight test; QEMU/libvirt hardware/SAN acceptance is not a unit result |
| Target connect/config | Genuine delegation/claim; physical identity before use; target-only receipt; source BDM unchanged | Actual direct consumer and pre_live_migration positive; wrong WWID/timeout retained without cleanup |
| Partial pre-live | Exact complete BDI before any connect; typed PreparedVolumes; no VIF/images/console/CPU continuation | Missing-BDI behavioral RED and GREEN; full continuation5g |
| Offloaded unshelve | Real source-only conductor owner, actual source mapping/service, no old source attachment required | Wrong service role/state/node/task/old service/cell refusal; native dispatch blocked authoritatively; actual task transition/image/attachment producer5e |
| Cross-cell | Dedicated task-entry guard before migration.save or external checks | Actual CrossCellMigrationTask entry test plus existing unmanaged regressions |
| Unmanaged | Legacy scheduling and pre-live behavior retained | Full selected scheduler/RPC/resource/conductor regressions and selected legacy libvirt pre-live tests |

Qualification is advisory. It does not transfer source allocations, create target attachments, claim Placement resources, authorize rollback or settle UNKNOWN native effects.5f/g/h must requalify current candidate/owner state before their effects and use the normal consumer-generation claim protocol. No dropping authority, old-RPC downgrade, legacy `instance_uuids=None` scheduling fallback, blind transfer/claim replay or unjournalled compensating cleanup is introduced.

## RED/GREEN history and failed attempts

All individual raw logs and exact selector replay commands are enumerated in **`task-5c-evidence-ledger.md`**. Logs without an original COMMAND header have explicitly reconstructed replay commands from their unittest headers; this does not assert recovery of the author's shell history. Original failures were preserved, not rerun to fabricate provenance. New final commands have explicit argv headers.

- Missing-WWID: `red-1` was sandbox localhost/tpool setup error, not behavioral RED; `red-2` is actual unexpected successful builder (1 failure). `green-1`2/2.
- Binding drift: `binding-red`1 failure after Cinder target-LUN drift still connected/started; `binding-green`2/2.
- Candidate-only scheduler: missing interface RED1 error; `scheduler-green`1/1. Public route/wire follows below.
- Mixed restoration: `mixed-red`1 ordinary-binding refusal; `mixed-green`2/2 was unencrypted FC only. Full crypto/ordinary continuation is separately proven below.
- Regeneration: first RED DB-poison fixture, second missing lun_session interface; first GREEN3/2errors because legacy BDM construction converted the LUN. `regeneration-green-2`2/2 uses actual Service/BDM/topology/startup authority. Domainless RED missing-domain refusal; GREEN1/1 actual resume/create consumer.
- `progress-regressions`46/46; identity controls2/2. Native target method missing-interface RED; first two GREEN attempts had ImageMetaProps.items and missing reconstructed MAC errors; third GREEN1/1.
- Ordinary crypto RED was rejected encrypted CI; GREEN2/2. Ordinary controls first3/1error key-peer fixture, corrected3/3 (external LUKS2/CD-ROM/multiattach). Config-scope behavioral RED1failure; initial GREEN2/1failure showed wrong inspector WWID reaching config before receipt validation. Explicit pre-config saved-WWID comparison and mixed-resume correction yielded5/5. The ordinary existing-XML KeyError in mixed-resume RED was a real missing ordinary consumer path.
- Target contract RED2 unsupported action errors; initial GREEN2errors (reader-to-writer escalation and unavailable row) was not a pass; corrected GREEN2/2. Proposal RED missing fixed interface, GREEN3/3. Trait RED missing support method, GREEN2/2. Qualification RED missing interface, GREEN5/5.
- **`target-wire-green` was3 tests with2 failures**, despite filename: scheduler capability checking prepared incorrectly and duplicated prepare. `scheduler-route-green`21/2fail repeated those failures. `scheduler-route-green-2`21/21 is the superseding corrected scheduler/RPC evidence. Compute old-wire rejection also passes in target suites/final affected run.
- **`receiving-green` was7/1error**, not a pass: stale dict-as-Instance test peer. Its corrected receiver and target cases are included in pre-live GREEN9/9 and later54/54/final matrices.
- Target receipt missing-interface RED1error then GREEN1/1. Direct pre-live missing lun_session RED1error then GREEN9/9. Staged-prelive RED1error attempted uncontrolled instance-directory path (`instance_relative_path`), then typed stage GREEN9/9.
- Entry RED2errors; entry GREEN20/1error was unfinished offloaded owner behavior. Legacy-boot RED2/1error was `VolumeAttachmentNotFound(None)` for legacy attachment; boot-volume positive already passed. `restoration-target-green`54/54 supersedes both.
- Recovery fixed-conductor RED4: one behavioral failure (generic hostless Session incorrectly admitted) plus3 missing-interface errors. First GREEN19/1error was a test attempting `Instance.node` update without compute_id; corrected fixture uses the real DB writer. Offloaded/version23/1failure was the expected old OVO fingerprint assertion. Updated fingerprint and target/missing-BDI controls yielded27/27.
- **Complete-BDI behavioral RED1failure**: an empty supplied BDI incorrectly returned `PreparedVolumes(bdms=())`. Exact whole destination binding-set validation now occurs before any connection; GREEN27/27 includes the refusal and positive full BDI.
- Follow-up self-review covered the explicitly required offloaded source with no old attachment: `task-5c-offloaded-target-check.log`1/1, source-only admission/delegation/actual target connection, original attachment remainsNone. This is an added coverage check of existing production behavior, not a claimed new RED cycle.

## Final execution and static checks

Exact final driver script: `.venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5c-final.py`. Both logs begin with the complete command/selector argv; the script is retained.

- **`task-5c-final-affected.log`:821 tests in38.214s, OK(skipped=4), EXIT0.**817 passed. Covers full startup, target, source-cleanup, scheduler manager/RPC, affected resource-tracker class, cross-cell task, OVO versions/service/device object, compute RPC/device-wire, DB device/LUN journals, native LUN/topology and libvirt config modules.
- **`task-5c-final-libvirt.log`:31 tests in1.181s, OK, EXIT0.** All actual managed guest builder and pre-live tests selected by method name from the driver module. Only this selected fake-libvirt run uses `NOVA_UNIT_SYNC_TPOOL=1`; it provides no native thread/scheduling proof.
- Added offloaded-empty-attachment coverage command: `.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_target.TargetContractTest.test_offloaded_new_target_attachment_preserves_empty_source`;1/1 in0.790s. No production code changed after the covering run.
- Cached style command: `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5c-style.py`. Policy remains `--isolated --select=E,F,W --ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731`. Exact base/current unchanged-line comparison; no extra ignores. Initial68 findings were formatting/one unused import, corrected. Final current0/base0/retained0/introduced0. Formatter used only already-cached packages, with AST-equivalence checks; no installs.
- In-memory compile of all27 changed/new Python files and `git diff --check` recorded in `task-5c-static.log`. Full changed-file manifest below includes all three newly added source/test files.

Four skips are **not passes**: `SourcePublicationBackendTest.test_prior_read_view_cannot_hide_source_from_lun`, `test_prior_read_view_cannot_hide_source_from_ordinary`, `test_snapshot_publication_waits_for_lun_admission`, `test_snapshot_publication_waits_for_ordinary_admission`. They require authorized disposable MySQL/MariaDB REPEATABLE READ and PostgreSQL READ COMMITTED validation. SQLite cannot substitute for independent row-writer/current-read proof. No DB server, container, remote connection or install was attempted.

Warnings/limits are retained: Darwin Linux-capability shim fails native syscalls closed; vendor `storage_client` unavailable (VSBD calls cannot run); pbr/distutils deprecation, SQLAlchemy Inspector.from_engine migration deprecations and oslo_concurrency Eventlet deprecation. These are known installed-environment warnings, not warning-free execution. Cached versions observed: oslo.versionedobjects3.6.0, oslo.messaging16.1.2, os-brick6.11.1, eventlet0.39.0, SQLAlchemy2.0.51.

## Required downstream producer contracts and runtime qualification

1. **5e:** actual start/reboot/rebuild/rescue/unshelve and mount/unmount/delete owners consume startup/ordinary regeneration receipts. Offloaded entry calls `offloaded_unshelve` with the actual conductor service host after authoritative InstanceMapping resolution. The current admitted expected state is exactly task_stateNone/SHELVED_OFFLOADED/hostNone/nodeNone. The older producer's prior `task_state=UNSHELVING` is deliberately refused;5e must integrate its task transition atomically into the owning admission and snapshot before native work, not clear or waive it independently. Destination attachment creation has its own protected producer receipt; then delegate that binding through target_delegate. The target-only stage never writes the source BDM.
2. **5f/5g:** choose staged candidates through scheduler4.6, or qualify a known direct target; qualify every alternate before source allocation transfer, target claim, port binding and source shutdown/migration use. Preserve allocation request/version/provider mappings and normal consumer-generation checks. Target creation/delegation is a protected producer step, not arbitrary caller CI. Consume PreparedVolumes by reloading current confirmed target receipts, preserving the exact owner/revision/target and prepared BDM configs, then execute separately owned image/VIF/console/CPU/full migration continuation. A partial stage must never be returned as successful legacy pre_live_migration or authorize guest.migrate. Claim conflicts/capability drift need a fresh admitted decision; uncertain mutation retains state without blind replay.
3. **5f/g/h source cleanup:** use accepted source_capture at its owning OVO/DB boundary BEFORE host/BDM transfer, with no outer instance/journal lock reversing Service→instance→journal order. Retain immutable original source attachment/CI and source-file locality. Shared target identity is not source cleanup, generalized original-source producer coverage or safe file removal.
4. **5h/Task6:** same-cell Masakari→Ironic with etcd requires generation-bound verified exclusion and exact retained effect ownership. Service row, lease expiry, local worker bookkeeping, XML/path absence and destination compatibility do not prove physical fencing or request retirement.
5. **PVS qualification consumed from accepted5a2p/5a2z:** `[manila] share_access_nfs_scope=exclusive-host`, default `unqualified`, binds configured `my_shared_fs_storage_ip` and CONF.host through authoritative InstanceMapping/HostMapping cell and ComputeNode ID/UUID/host/node. It states administrator-controlled exclusive access-principal/backend ownership, not completion of pending Manila/mount effects. This trait does not infer that prerequisite, and no live principal/backend qualification was performed. General shared CephX `nova` last deny remains held; pending/UNKNOWN exclusions and exact-ID acknowledgements remain intact.
6. Managed `device=lun` capacity extension remains a v1 qualification limitation: held before native observation/dispatch as `needs_reconciliation/pvs_event_unsupported`, phases empty with existing no-effect disposition. Ordinary disk extension is separate. Nova event refusal does not undo prior external Cinder resize. No Cinder policy patch or universal QEMU impossibility is claimed.
7. Accepted5a2z nested FC risk remains: injected custom BaseException inside the installed nested callback did not complete within60s; sticky uncertainty was observed but callback liveness is inconclusive. Enclosing cancellation and subprocess-death evidence do not qualify that case. Linux/QEMU/os-brick/SAN/guest/hardware/HA acceptance and independent backend checks remain open.

Self-review inspected source/target CI separation, atomic owner/revision/current binding checks, source-cell/proposal preservation, conductor-only offloaded admission and authoritative dispatch refusal, complete pre-live BDI and typed continuation, scheduler no-claim/no-consume branch, old-wire hard refusal, missing-domain/ordinary connection consumers, UNKNOWN non-compensation, fixed object fingerprint and raw failure classifications. Independent full Task5c review is still required. No native/cloud/power/deployment/push/merge action, global coordinator or default activation occurred.

## Complete changed-file manifest

```text
nova/compute/lun_startup.py
nova/compute/lun_target.py
nova/compute/manager.py
nova/compute/resource_tracker.py
nova/compute/rpcapi.py
nova/compute/storage_contract.py
nova/conductor/tasks/cross_cell_migrate.py
nova/db/main/lun_target.py
nova/db/main/startup.py
nova/objects/device_mutation.py
nova/objects/service.py
nova/scheduler/manager.py
nova/scheduler/rpcapi.py
nova/tests/unit/compute/test_lun_startup.py
nova/tests/unit/compute/test_lun_target.py
nova/tests/unit/compute/test_resource_tracker.py
nova/tests/unit/conductor/tasks/test_cross_cell_migrate.py
nova/tests/unit/objects/test_objects.py
nova/tests/unit/scheduler/test_manager.py
nova/tests/unit/scheduler/test_rpcapi.py
nova/tests/unit/virt/libvirt/test_driver.py
nova/tests/unit/virt/libvirt/test_lun_hotplug.py
nova/virt/driver.py
nova/virt/libvirt/config.py
nova/virt/libvirt/driver.py
nova/virt/libvirt/lun_hotplug.py
nova/virt/libvirt/lun_topology.py
```

## Local commit and handoff

Commit `7e50fc431e7a2bcd872ba82bbce7d0bcd3ea95a9`, parent `db5289075e6009fe8449e74a6999f0adadfc8c1e`. Git status clean after commit; staged whitespace check exit0. All27 source/test paths are committed; internal reports/logs remain ignored. Independent review pending.

# I1/I2 review correction batch — 2026-11-13

Correction base is `7e50fc431e7a2bcd872ba82bbce7d0bcd3ea95a9`; original full Task5c base remains `db52890`. The earlier independent review found two Important defects. This correction is submitted for full fix re-review, not self-accepted. **The current versions/interfaces below supersede the earlier1.9/service72/RPC6.8 report sections.** No prior failure or evidence was deleted.

## I1: protected complete frontend before connections

The actual managed pre-live consumer now validates every supplied BDM's `mount_device`, optional `device_name`, `device_type`, `disk_bus`, `boot_index` and `guest_format` against its protected destination binding in the same upfront pass as the complete UUID/volume/CI set. It then invokes the real `blockinfo.get_info_from_bdm` on the **protected binding**, saving the entire frontend before any connection. The later PreparedVolumes construction uses that saved frontend instead of mutable caller BDI. It therefore neither ignores input drift nor discovers a later invalid BDM after connecting an earlier one.

Four actual-blockinfo negative tests reproduce device/type/bus/boot drift (four behavioral failures before the fix). A two-volume case has a valid first LUN and an invalid second ordinary boot CD-ROM; it refuses with no connection and no phase. The exact two-volume positive preserves LUN sdb/scsi/lun and ordinary sdc/scsi/cdrom/boot1 through real blockinfo. Existing exact layout, same-WWID/new-path, typed incomplete result, source-BDM preservation and ordinary restoration controls remain positive.

The independent review's earlier inline probe remains classified correctly: it observed poisoned vdz/virtio/disk/boot10 after one confirmed connection, but its final string-versus-integer assertion failed. It is defect evidence, not a passing test. The new four explicit negative tests supply the successful RED/GREEN sequence.

## I2: immutable current receiving connector provenance

All provenance reads occur outside DB transactions. `validate_attachment(driver, instance, session, binding)` still resolves a legacy ordinary attachment by the fresh volume record when the original BDM has attachment_idNone. It now obtains the actual current `driver.get_volume_connector(instance)`, compares its receiving host to the genuine source/target session owner host, and projects protocol identity. Every present connector copy in both the fresh raw Cinder record and translated CI is checked; missing, contradictory, wrong-host or wrong-initiator metadata refuses before native dispatch. Target source connectors are never substituted for destination connectors.

`storage_contract.connector_evidence` returns only exact keys `{version:1, host, ip, iscsi, fibre_channel}`. IP is canonicalized with ipaddress. The iSCSI branch is `{initiator}` orNone; FC is `{wwpns, wwnns}` orNone. FC entries must be nonempty lists/tuples of16-digit hexadecimal WWNs; case/0x prefix and set order normalize to sorted unique lowercase entries. Missing/partial relevant identity refuses; no identity for either supported protocol refuses. Unknown caller fields and credentials are not projected. `validate_connector_evidence` enforces exact canonical shape, and `connector_identity` selects the binding's authorized protocol, yielding `{protocol, host, ip, initiators}`. No new transport family is introduced.

The immutable per-BDM provenance has exact fields:

```text
version=1, instance_uuid, bdm_uuid, volume_id, binding_sha256,
binding_attachment_id, attachment_id, owner, connector
```

`binding_sha256` covers the complete protected binding. `binding_attachment_id` preserves the original BDM value, includingNone for legacy ordinary restoration. `attachment_id` is the actual resolved fresh Cinder attachment UUID. `owner` includes the exact existing owner/generation; `connector` is the normalized protocol-specific identity above. The DB validator rechecks these fields against the current protected instance/binding/owner/receiving host. Reuse across BDM, volume, attachment, owner/generation or protocol refuses. Slots are immutable once set, and cannot be reset/reused after their connect phase exists.

`startup_connection(context, token_id, revision, owner, bdm_uuid, provenance)` records the exact same-owner source slot in `action_receipts.connections[bdm_uuid]`. `target_connection(...)` records only `action_receipts.destination.connections[bdm_uuid]` and also requires equality with the delegated target connector. Both authoritative dispatchers require the corresponding validated slot and exact equality with the provenance sealed into the dispatched intent. This is a fixed receipt boundary, not an arbitrary setter or compute SQL fallback.

Regeneration intent is now **version2**, adding mandatory `provenance` to the prior fixed fields. The LUN adapter still receives its unchanged native version1 intent, derived before the version2 lifecycle envelope is formed; its scope comes only from the winning version2 dispatch. Ordinary crypto/configuration continues under the existing qualified scoped adapter. Confirmation/result and target-only CI semantics remain unchanged.

After encryption metadata/receipt work, the real connect consumer re-observes local connector identity immediately before requesting a native dispatch grant. Target dispatch additionally repeats receiving preflight and requires its current connector evidence to equal the immutable delegated value. Thus a local initiator change after provenance sealing is a predispatch refusal with no connect phase, rather than falsely classified UNKNOWN. Once actual dispatch occurs, existing exception preservation/retained UNKNOWN/no retry-or-cleanup behavior is unchanged.

## Current wire contract and downstream handoff

- **Service73, compute RPC6.9**, scheduler4.6 unchanged. `check_lun_target` returns mandatory `connector` evidence from the actual receiving driver. Old compute peers remain hard-refused before send; current receiving Service must meet73. The exact existing owned trait name remains `CUSTOM_NOVA_LUN_TARGET_V1`; the service/RPC checks are mandatory and prevent old receiving contracts qualifying from the trait alone.
- **InstanceDeviceMutation VERSION/MIN_VERSION1.10**, fingerprint **`1.10-d61dc6b30b166ba97d6c8f2774443d65`**. The fixed version test rejects backport to1.9. New connection receipt methods and changed target delegation/claim signatures are included in that fingerprint.
- `target_delegate(context, token_id, revision, owner, target, bindings, connector)` now requires the canonical receiver `connector` evidence. It validates every destination binding's protocol against that evidence and stores `destination.connector` plus empty `destination.connections`.
- `target_claim(context, token_id, revision, target, executor, connector)` requires a fresh receiving preflight/local observation equal to the delegated evidence. A caller-provided connector alone never grants native work: target claim, fresh Cinder validation, immutable per-BDM provenance and dispatch-time current local observation all remain required.
-5e/f/g/h actual attachment producers must obtain `check_lun_target`6.9's receiver connector evidence, use the actual receiving connector when creating/updating their separately protected target attachment, then pass the exact canonical evidence with those protected resulting bindings to `target_delegate`. The receiving TargetSession re-observes it instead of trusting source-host metadata. Attachment creation/update/transfer itself remains those producer tasks; this fix introduces no unowned attach/update/initialize_connection workflow.
-5e legacy startup/restoration may preserve original BDM attachment_idNone only while resolving and qualifying a concrete fresh Cinder attachment; provenance records its actual UUID without rewriting the source BDM. Offloaded source attachmentNone remains a positive separate target delegation/connection case.
- All prior task-state, incomplete PreparedVolumes continuation, pre-transfer capture/Service→instance→journal ordering, Placement claim ordering and generation-bound HA/exclusion obligations remain unchanged. No native authority or service-heartbeat effect is derived from these identity reads.

## Exact validation and failure ledger

**`task-5c-fix-evidence-ledger.md`** links every raw attempt and its full selector replay command. Final logs contain actual full argv headers; driver is `task-5c-fix-final.py`.

| Raw log | Actual outcome and classification |
| --- | --- |
| `task-5c-fix-i1-red.log` |4 tests,4 behavioral failures: changed frontend accepted and returned after connection |
| `task-5c-fix-i1-green.log` |28/28,8.975s; real blockinfo used, mock-return pre-live frontend removed |
| `task-5c-fix-i2-red.log` |3 tests,3 behavioral failures: same-VM wrong host/FC initiator/missing connector accepted |
| `task-5c-fix-i2-green.log` |4 tests,2errors: tests expected LunHotplugConflict while strict normalization correctly raised DeviceMutationConflict; not a pass |
| `task-5c-fix-i2-consumers.log` |75/75,20.660s after consistent typed refusal expectations; includes startup ordinary disk/CD-ROM/native LUKS1/external LUKS2/iSCSI/multiattach/legacy/boot and source/target positives |
| `task-5c-fix-provenance-controls.log` |5/5,1.957s: wrong iSCSI initiator, immutable binding/owner/protocol rebind refusal, target host/FC/missing connector refusal |
| `task-5c-fix-i1-full-set.log` |2 tests,1error: later-invalid BDM zero-connect passed; ordinary positive fixture lacked real driver's `_volume_api`. Fixture corrected; no production workaround |
| `task-5c-fix-connector-drift-red.log` |2 behavioral failures: contradictory duplicate Cinder connector and target local drift accepted |
| `task-5c-fix-source-drift-red.log` |1 behavioral failure: startup local drift between sealing and dispatch accepted |
| `task-5c-fix-drift-green.log` |6 tests,1failure: all5 behavioral controls passed; expected obsolete OVO1.9 fingerprint failed. New1.10 fingerprint pinned; not labelled a wholly passing run |
| **`task-5c-fix-final-affected.log`** |**229 tests in36.237s:225 passed,4 known backend skips; EXIT0** |
| **`task-5c-fix-final-libvirt.log`** |**31/31 in1.176s; EXIT0**; only this selected fake-libvirt run uses synchronous tpool |

Final exact entry command:

```sh
.venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5c-fix-final.py
```

Affected covering modules: complete startup/target/source-cleanup tests; object version checker/service/device-mutation objects; DB device-mutation tests. The second run selects all actual managed-guest and pre-live driver tests. This is256 passes and4skips across the two final runs, not a repeated whole821 suite. No source or test edit follows those final runs.

The four source-publication independent-backend skips remain the exact known `SourcePublicationBackendTest` cases from the original report. They are not passes or new waived requirements. Final logs retain Darwin native-capability shim, absent storage_client, pbr/distutils, SQLAlchemy Inspector and Eventlet deprecations. Earlier failing attempts additionally expose the known JSON/redundant policy warnings. No native/thread/SAN proof is inferred.

Static: `task-5c-fix-style-final.log` uses the unchanged cached E/F/W policy against exact fix base7e50fc4: current0/base0/retained0/introduced0. Initial15 findings were E501 formatting and were corrected without new ignores. `task-5c-fix-static.log` records .venv Python3.11.15 compilation of all14 changed Python paths and whitespace checks against BOTH fix base7e50fc4 and original full task basedb52890, all exit0. The first system-python3 compile emitted a SyntaxWarning for unchanged `manager.py:2433` return-in-finally; `task-5c-fix-system-compile-warning.log` confirms identical base/current warning and line. The required .venv compile is clean. No dependency/install change occurred.

Self-review checked complete upfront frontend validation and protected blockinfo inputs; all-volume ordering; secret-free connector projection; current source/target host identity; local and fresh Cinder comparison; ambiguous-copy rejection; immutable per-BDM ownership/hash/protocol/attachment receipt; dispatch receipt binding; startup versus target CI separation; predispatch refusal versus retained postdispatch UNKNOWN; version/fingerprint and downstream signatures. Full fix independent re-review remains required. The existing backend skips, nested FC callback-liveness uncertainty, PVS exclusive-host NFS prerequisite/held LUN extension, Linux/QEMU/SAN/guest/HA qualification and actual5e/f/g/h producer obligations are unchanged.

## Correction commit and complete fix manifest

Local commit `25c30c067d357f47ed960b403d3efc7199de81d8`, exact parent `7e50fc431e7a2bcd872ba82bbce7d0bcd3ea95a9`. Git status clean; staged whitespace check exit0. No source/test changes after final covering run. Reports/logs remain ignored; full independent fix review pending.

```text
nova/compute/lun_startup.py
nova/compute/lun_target.py
nova/compute/manager.py
nova/compute/rpcapi.py
nova/compute/storage_contract.py
nova/db/main/lun_target.py
nova/db/main/startup.py
nova/objects/device_mutation.py
nova/objects/service.py
nova/tests/unit/compute/test_lun_startup.py
nova/tests/unit/compute/test_lun_target.py
nova/tests/unit/objects/test_objects.py
nova/tests/unit/virt/libvirt/test_driver.py
nova/virt/libvirt/driver.py
```


# I3 correction: read-only selected connector observation

Exact correction base: `25c30c067d357f47ed960b403d3efc7199de81d8`; original full Task5c base remains `db5289075e6009fe8449e74a6999f0adadfc8c1e`. This bounded correction addresses the new I3 from `task-5c-rereview.md`. I1/I2 were closed by that review; Task5c still requires independent I3 closure and root acceptance.

## Concrete defect and selected dependency chain

Installed dependency remains **os-brick6.11.1** (no dependency changes). The old observation called ordinary `LibvirtDriver.get_volume_connector`, then `os_brick/initiator/connector.py:63,230` all-protocol getters. `connectors/nvmeof.py:791` can call `utils.get_host_nqn` / `get_nvme_host_id`; `os_brick/utils.py:225,245` ensures missing identity files via `os_brick/privileged/nvmeof.py:82,120`, which writes hostnqn/hostid. This is inspected source proof, not an observed native mutation. Merely projecting away those fields after collection cannot make the old call read-only.

All three owned observation sites now call internal `LibvirtDriver.get_lun_connector(instance)`: source fresh-attachment comparison, source final predispatch drift check, and target receiving preflight (also reused at target claim/dispatch). The method calls `storage_adapters.readonly_connector_properties()` without a NativeControl or scope. It runs existing selected dependency/signature qualification, takes host/IP from configured `CONF.host` / `CONF.my_block_storage_ip`, and calls only installed iSCSI and FC static property getters. The generic and existing scoped connector routes remain unchanged for their existing callers.

The bounded installed read path inspected for this collector is:

- `connectors/iscsi.py:73` constructs ISCSIConnector with default transport and the restricted executor. BaseLinuxConnector initializes LinuxSCSI/HostDriver and executor state; default `_validate_iface_transport` at308–330 returns without iscsiadm or setup. `get_initiator:1055` reads only `cat /etc/iscsi/initiatorname.iscsi`, with `run_as_root=True` and the current Nova root helper. Missing/read-failed initiator returns None; there is no setup fallback.
- `_readonly_connector_execute` permits exactly that argv and exactly those two keyword names/values. Different commands, paths, extra options, non-True root flag or another root helper raise DeviceMutationUnsupported before rootwrap execution. It does not accept process_input, retries or arbitrary fallback commands.
- `connectors/fibre_channel.py:62` constructs LinuxFibreChannel and calls its WWPN/WWNN getters. LinuxFibreChannel→LinuxSCSI→Executor constructors only initialize state. `linuxfc.py:241` globs `/sys/class/fc_host/*`, resolves paths, and opens only port_name/node_name/port_state attributes in `rt` mode; WWPN/WWNN getters273/285 select Online entries and strip0x. No FC command, rescan, login, repair or identity creation occurs in this selected observation path.

The fixed secret-free connector projection, mandatory selected protocol identity, receiving host/IP binding, FC set ordering, fresh Cinder comparison, immutable provenance and source/target drift checks are preserved. Missing/invalid identity is a refusal at the existing projection/selected-identity boundary. No all-protocol discovery, unrelated NVMe getter, fake grant or attachment setup is introduced.

## Actual-path tests and exact evidence

`task-5c-i3-evidence-ledger.md` contains every focused selector replay command and the captured final argv. Raw logs remain adjacent. The focused RED safely replaced the generic getter with known fixture identity to expose its invocation without ever executing native/NVMe mutation. It failed because that generic getter was actually invoked twice by source and four times by target. The GREEN tests delete fixture getter overrides, use the real LibvirtDriver method and actual installed selected getters, then complete real source Session and target TargetSession receipt/dispatch consumers with their existing fake native adapters. Only low-level FC glob/open and rootwrap cat peers are replaced; generic/NVMe getters are separately spied and asserted unused. Source and target use distinct host/IP/initiator values. Collector controls verify raw evidence and canonical projection, absent/invalid identity refusal, and allowlist rejection before execution.

| Raw log | Actual outcome |
| --- | --- |
| `task-5c-i3-boundary-red.log` |2 tests,2 intended behavioral failures,1.086s: generic collector called before correction; no native mutation invoked |
| `task-5c-i3-boundary-green.log` |2/2 in1.061s: actual selected getter evidence reaches source and target, generic/NVMe calls0 |
| `task-5c-i3-collector-controls.log` |4/4 in0.189s: real getter positive, missing/invalid identity and denied-command controls |
| `task-5c-i3-style-initial.log` |3 E501 line-length findings in new test; corrected by wrapping, no policy suppression |
| `task-5c-i3-final-affected.log` |92/92 in25.774s, EXIT0; complete startup/target/new collector modules and object fingerprint checker |
| `task-5c-i3-final-libvirt.log` |31/31 in1.190s, EXIT0; all selected managed-guest/pre-live driver tests |
| `task-5c-i3-style-final.log` |current0/base0/unchanged0/introduced0 E/F/W findings against exact25c30c0 |
| `task-5c-i3-static.log` |all8 changed/new Python files compile under .venv Python3.11.15; correction/full-task diff whitespace exit0 |

Final entry commands (full expanded selector arguments are in the raw logs and ledger):

```sh
.venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5c-i3-final.py
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5c-i3-style.py
.venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5c-i3-static.py
```

The first final run uses the normal cached runner; only the second selected fake-libvirt run sets `NOVA_UNIT_SYNC_TPOOL=1`. This proves123 unit passes, not native threading or host interoperability. There are no skips or Tracebacks in these two final logs. Known pbr/distutils, Inspector and Eventlet warning counts are respectively1/2/87 and1/2/4; Darwin capability shim and missing storage_client limitations remain explicit. The RED contains its two intended assertion tracebacks. Four previously recorded independent-backend skips were not rerun or converted into passes. An inspection-only rg used the mistaken path `nova/virt/libvirt/storage_mutation.py` (actual module is `nova.compute.storage_mutation`); it returned missing-path exit2 and was not a validation run. No new product/test failure remained after the recorded GREEN/final runs.

## Contracts, downstream handoff and limits

There is no wire/object shape change in I3: **Service73, compute RPC6.9, scheduler4.6, InstanceDeviceMutation VERSION/MIN_VERSION1.10**, fingerprint `1.10-d61dc6b30b166ba97d6c8f2774443d65`, fixed trait `CUSTOM_NOVA_LUN_TARGET_V1` plus mandatory service/RPC checks remain current. Lifecycle regeneration envelopev2/native adapter intentv1 remains intact. `get_lun_connector` is an internal libvirt observation method; target receiving connector evidence and delegate/claim signatures are unchanged.

5e/f/g/h still must obtain receiver6.9 evidence, create/update actual protected destination attachments with its real receiving connector, and delegate the exact resulting bindings/evidence. This correction makes the shared observation read-only; it does not implement those attachment producers. The conductor source-only contract, exact source task-state admission, offloaded unshelve continuation, pre-transfer capture lock ordering, Placement claim ordering, incomplete PreparedVolumes continuation and generation-bound same-cell HA/exclusion remain mandatory downstream work.

Self-review covered the eight changed/new paths, all three observation replacements, selected getter constructor/read chain, strict executor arguments, configured receiving identity, actual-path source/target positives and retained drift/missing-identity controls. No source/test changes followed the final matrix. Original generic Nova connector callers were not expanded or modified. No dependencies, native storage calls, SAN, Linux/QEMU/guest/HA, deployment or power actions were performed. Independent backend skips, nested FC callback-liveness uncertainty, PVS exclusive-host NFS and held managed-LUN capacity-extension limits remain unchanged. Independent I3 review is still required.

## I3 commit and complete manifest

Local commit `686b8a4281557f9bbc688ac6223a2b4dcfa9f232`, exact parent `25c30c067d357f47ed960b403d3efc7199de81d8`. Post-commit tracked/untracked status is clean; staged whitespace check exit0. Reports, checkpoints and raw logs remain ignored. No source/test changes after final validation. Independent I3 review/root acceptance pending.

```text
nova/compute/lun_startup.py
nova/compute/lun_target.py
nova/tests/unit/compute/test_lun_startup.py
nova/tests/unit/compute/test_lun_target.py
nova/tests/unit/virt/libvirt/test_driver.py
nova/tests/unit/virt/libvirt/test_lun_connector.py
nova/virt/libvirt/driver.py
nova/virt/libvirt/storage_adapters.py
```
