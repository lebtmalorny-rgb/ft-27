# Task5d — explicit administrator legacy LUN adoption

Base: `686b8a4281557f9bbc688ac6223a2b4dcfa9f232`, branch `feature/lun-hotplug`.
Status: implementation and scoped validation complete; local commit recorded below.
Independent task review remains required. No native/cloud/power/deployment,
installation/dependency change, push, merge, default activation or child agents.

## Behavior and wire contracts

PVS2.108 remains the same unreleased fork microversion. New admin-only routes:
GET `/servers/{server_id}/os-volume_lun_adoptions/preview`; POST the collection;
GET `/servers/{server_id}/os-volume_lun_adoptions/{adoption_id}`. Policies have
prefix `os_compute_api:os-volume-lun-adoptions:` and suffix preview/accept/show.
Preview's `lunAdoptionPreview` version1 contains eligible, fixed reason_codes,
inventory_digest (null if ineligible), expected_revision, volumes and controllers.
Volume projection: volume_id, root, controller, bus, target, unit. Controller:
index, model, occupant_count. Unknown fields are stripped at both nesting levels.

POST body is exactly `lunAdoption: {version:1, inventory_digest:sha256:<64hex>,
expected_revision:null|nonnegative-int}` plus required UUID Idempotency-Key.
Booleans, extra fields, invalid digest/key and negative revisions refuse.
Null is absent topology, distinct from revision0. 202 carries Location,
OpenStack-LUN-Adoption-ID and the normalized key. Safe `lunAdoption` status:
id, instance_uuid, status, reason_code, topology_revision. Current statuses open,
succeeded, cancelled; failed remains a supported terminal representation.
Authoritative validation refusal is a cancelled read-only attempt; no topology
is published. API/status/CLI expose no CI/XML/paths/WWIDs/native errors.
Replay reauthorizes before mutable readiness and returns the original identity,
including after detach. API replay never redispatches. Lost initial dispatch
leaves open; lost postcommit response retains the terminal receipt.

Compute service74/RPC6.10; scheduler4.6 unchanged. InstanceDeviceMutation
VERSION/MIN_VERSION1.11, fingerprint `1.11-6a852ae2662f084915c1536be25e7662`.
InstanceLunTopology VERSION/MIN_VERSION1.1, fingerprint
`1.1-3e6ca6d9e7ed5ea63d137932cd3f47d7`. Destination support floor also74/6.10;
trait remains CUSTOM_NOVA_LUN_TARGET_V1. Old OVO/receiver contracts reject.
No database migration/new journal is introduced.

Topology schema2 adopted controller exact additions: identity_kind='adopted',
type='scsi', index, model='virtio-scsi', managed=False, alias=null|real ua-user
alias, pci_address={domain,bus,slot,function}, pci_multifunction='on'|'off', id.
ID is deterministic uuid5(instance_uuid,'adopted-scsi:<index>') and is never
installed as a native alias. Adopted allocation: identity_kind='adopted',
target_dev, volume_id, bdm_uuid, alias=null|real ua-user alias,
controller/bus/target/unit and verified wwid. Schema1 reads and strict managed
UUID-alias native selectors remain; managed allocations/controllers are not
rewritten while accepting additional legacy LUNs. Generated aliases are present
only in protected per-invocation native XML, not durable selection authority.

The complete serialized topology object envelope is:
`instance_uuid, schema_version, revision, active_operation_id, controllers,
allocations, machine, preserved_devices, created_at, updated_at` (the last two
are inherited object timestamps). JSON semantic candidate topology excludes DB
revision/active_operation_id/timestamps; snapshot topology includes revision.
`machine={uuid,domain_type,arch,type,pci_controllers,usb_controllers}`; PCI/USB
lists hold accepted controller XML strings. Each preserved device is
`{identity,address,model,alias,shape}`; address retains the validated original
attribute dictionary while comparison/digest normalize numeric spellings.
Shape retains device attributes (normalized numeric controller attributes),
except disk backend type; selected target/model/master child attribute maps
are retained, plus filesystem driver. Runtime interface target is excluded;
child state is excluded; video model retains only type. This is the existing
planner shape, not an arbitrary native XML payload.
Schema2 controller/allocation fields above are exhaustive for adopted entries;
unchanged managed entries retain their schema1 representation. Active operation
is null when a new adoption topology is created, revision1; updates increment
the existing revision once within the same receipt transaction.

Adoption snapshot exact keys are `instance_uuid,project_id,host,node,generation,
vm_state,task_state,metadata,topology,bindings`. Metadata is system metadata.
Bindings use unchanged storage_contract.BDM_FIELDS: `uuid,instance_uuid,
volume_id,attachment_id,device_name,disk_bus,device_type,source_type,
destination_type,connection_info,volume_size,delete_on_termination,tag,
boot_index,guest_format,snapshot_id`; connection_info is protected parsed JSON.
Candidate exact keys: `version,snapshot,topology,evidence`; evidence has storage
and native. Storage is keyed by volume with `volume,attachment,connector`;
native contains per-scope inventory hashes and per-volume physical proofs.
Existing journal request is the public accepted three-field versioned request;
`action_receipts.adoption={snapshot[,topology_revision][,disposal]}` where
`disposal={key,revision,owner}` and owner is `{role,id,generation,host}`.
No private candidate/receipt field is a public status capability.

Digest domain `nova-lun-adoption-inventory-v1` covers candidate version1,
protected snapshot, proposed whole topology and Cinder/native evidence.
Numeric address forms/controller descriptors normalize semantically before
hashing, with sorted devices/controllers. Source native hashes normalize only
known runtime aliases/tap names. Address collision/semantic drift is rejected
before hashing. Protected CI and source identity stay internal.

## Admission and publication

`lun_adopt` is an explicit exclusive InstanceDeviceMutation kind, including
before topology exists and with WAITING events. Begin uses the existing instance
barrier; it never creates empty topology to acquire exclusion. Under that one
begin transaction, `action_receipts.adoption.snapshot` saves the exact
pre-admission generation, instance/project/host/node/state/metadata, all BDM
bindings and topology absence/revision/content. The own post-begin generation
is the mutation's admission_generation; claim records its own new generation.
Check is read-only. Publication rechecks exact current owner, revision, host,
instance generation, complete current bindings, saved snapshot and digest.
Topology plus succeeded receipt commit atomically. Failed CAS rolls back all
writes. No DB transaction spans Cinder/libvirt/sysfs/RPC reads.

Existing device/lifecycle/direct instance/metadata barriers recognize adoption.
Real WAL tests cover admission both orders with disk/NIC/lifecycle, duplicate
keys, concurrent finalize and disposal/publication both orders. A paused actual
Cinder inventory callback asserts no DB transaction and rejects ordinary LUN,
ordinary disk and startup writers. Host ABA, wrong host/executor, exact replay,
absent-vs-zero revision and late publication after disposal have focused checks.

Read-only collection uses LibvirtDriver.get_lun_connector and the accepted
selected FC/iSCSI getter boundary; no generic/all-protocol collector or fabricated
NativeControl. Each LUN needs one protected BDM/current Cinder attachment,
in-use/attached state, exact project/instance/volume/attachment, eligible type,
no encryption/multiattach, false delete_on_termination, FC/iSCSI authorization,
whole-device/multipath identity and independent other-device backing. Full live
and persistent frontend/machine/controller/PCI/USB/NIC inventories must match.
No connect/rescan/repair/Cinder write/domain write/Neutron/power call is made.

Root acceptance only records topology. Journal admission and every fresh
executor BDM read independently forbid root detach, in addition to the existing
HTTP entry prohibition. First adopted non-root detach uses unchanged durable
LUN disk-live/config/disconnect/attachment-delete/BDM-destroy/allocation-release
phases, with adopted selectors integrated; there is no adoption detach engine.

## Concrete consumer matrix

- `lun_topology.adopt`: actual occupied tuples, full preserved snapshot, all
  legacy LUNs; never `plan` to allocate adoption.
- `allocation_matches`, plan, apply_config, restore_xml, release_allocation and
  saved_frontend: adopted target/tuple selection, protected BDM association,
  controller PCI/multifunction and occupancy; managed alias matching unchanged.
- NativeAdapter readiness, adoption_inventory, detach_preflight,
  detach_topology_intent, device intent/execute/observe: exact adopted selectors;
  generated aliases retained only in sealed scope XML. Backing exclusion and
  departed-device digest remove precisely the accepted adopted disk.
- DB `_validate_topology` and guarded allocation_release: schema2 validated and
  same shared selector used for exact removal; no unrelated descriptor removed.
- `lun_startup.validate_existing` and validate_connected_sources: adopted
  selectors consumed for current source/restore and source identity proof.
- Existing target/pre-live regeneration consumes `saved_frontend`, disk_config
  and apply_config; receiver qualification floor raised to74/6.10, no silent
  schema2 downconversion. All actual later5e/f/g/h producers remain mandatory.
- InstanceLunTopology1.1 and InstanceDeviceMutation1.11 carry exact JSON/owner
  fields through real conductor object actions. Compute SQL remains forbidden.
- API separate adoption projection; packaged CLI adoption preview/accept/show
  and wait; strict same-origin adoption Location validation. Existing
  attach/detach history parser and resources remain separate.

## Narrow Task6 handoff

New remotable class methods on InstanceDeviceMutation:
`adoption_snapshot(context, instance_uuid, project_id)`;
`adoption_claim(context, token_id, revision, host, executor)`;
`adoption_check(context, token_id, revision, owner)`;
`adoption_commit(context, token_id, revision, owner, candidate)`;
`adoption_dispose(context, token_id, revision, owner, action_key)`.
Begin/get reuse existing fixed object methods. Owner remains the exact
{role,id,generation,host}; public expected_revision means topology revision,
not mutation revision. API admits before compute cast; execution uses the
existing host-shared nova instance lock and genuine current process identity.

Task6 must add its authorized HTTP/client administrative surface using the
current saved token revision/owner and one stable disposal key. Disposal only
admits lun_adopt with no phases, atomically revokes the owner and closes the
attempt, preserving exact same-action replay. It cannot settle unrelated
DISPATCHED/UNKNOWN storage/domain work. No public force-clear endpoint was
invented. Completed read-only publication cannot be cancelled by a late worker.

## Evidence ledger

All logs/driver scripts below are ignored and under this report's directory.
The final driver records complete exact argv and exit status in each raw log.
Historical RED selectors retain their original method names; formatting wrapped
long def signatures without renaming. Cached `.venv/bin/python
validation/run-unit.py` used throughout; NOVA_UNIT_SYNC_TPOOL=1 only selected
fake-libvirt tests. No install or native probe.

| Raw log (task-5d- prefix) | Actual outcome / classification |
| --- | --- |
| topology-red.log |1 behavioral failure, absent adoption planner |
| topology-green.log |48pass |
| selectors-red.log |3run/1error, missing adopted apply_config behavior |
| selectors-green.log |50pass |
| admission-red.log |2run/1failure1error, missing lun_adopt contract |
| admission-green.log |2pass |
| native-red.log |1error, old strict controller alias refused adopted controller |
| native-green.log |53run/1error, selector kind mismatch |
| native-green2.log |53run/1error, PCI multifunction-off normalization |
| native-green3.log |53pass |
| publish-red.log |2 behavioral failures, absent publication module |
| publish-green.log |36run/2fixtureerrors, UUID sentinel called as function |
| publish-green2.log |36run/1fixtureerror, default legacy=True rewrote test BDM type |
| publish-green3.log |36pass, including32 inherited device tests |
| http-red.log |2 behavioral failures, missing routes404 |
| http-green.log |2pass |
| inventory-red.log / inventory-green.log |missing readonly inventory1failure /1pass |
| e2e-first.log |1pass: HTTP→receipt→existing detach→replay |
| root-red.log |2 behavioral failures, journal and executor permitted root detach |
| startup-red.log |1error, existing startup still used managed-only selector |
| e2e-green2.log |4pass, covering root/startup fixes |
| client-red.log / client-green.log |25run/2missing-adoption failures /25pass |
| cli-red.log |11existingpass; attempted test was under __main__, NOT a RED |
| cli-red2.log / cli-green.log |12run/1behavioralfailure /complete37pass |
| consumers-first.log |191run/1obsolete target-version-pin failure |
| objects-first.log |12run/1fingerprintfailure7errors: topology compatibility pin and6 Service-less old fixtures |
| conductor-first.log |4pass, real object JSON transport and compute SQL disabled |
| concurrency-first.log |14run/7errors: old Service-less fixture and obsolete instance-only pause after Service UPDATE |
| waiting-red.log |1behavioralfailure: pretopology adoption ignored WAITING |
| concurrency-objects-green.log |37pass after real Service/first-authority pause, WAITING/versions fixes; no production barrier bypass |
| multifunction-red.log |1behavioralfailure: missing explicit type/multifunction; covered extended-e2e |
| digest-red.log |1behavioralfailure: numeric XML spelling changed digest |
| projection-red.log |1behavioralfailure: unknown raw compute field leaked |
| extended-e2e.log |20pass incl digest/PCI, local+conductor controls |
| http-extended.log |37run/3fail23errors, inherited attach/history fixture missing existing Service anchor; corrected common fixture |
| disposal-red.log |1error: missing exact disposal replay; covering final DB run |
| wwid-red.log |1behavioralfailure: contradictory protected CI multipath_id accepted |
| compute-controls.log |28pass including FC/iSCSI, protected WWID, paused peer reads, Cinder ambiguity and safe503 |
| style-first.log |130 E/F/W findings, E501/unused imports; no ignore added |
| style-second.log |24 remaining formatting findings |
| style-pre-final.log |15 later-added test formatting findings; corrected |

## Final results, self-review, manifest and commit

### Actual final chronology

The main driver was `.venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5d-final.py`.
Its checked-in-selection source is an ignored reproducible driver, not product
code. Each of its three logs begins with the complete argv/environment.

| Raw log | Actual output | Scope/chronology |
| --- | --- | --- |
| task-5d-final-affected.log | Ran438 in20.720s; OK; EXIT0 | API, real DB races/publication, OVO/services/RPC, privsep unit controls |
| task-5d-final-fake-libvirt.log | Ran525 in126.156s; FAILED(errors=1); EXIT1 |524passed; only failure was test fixture assigning read-only ComputeAPI.router property; fixed by stubbing existing module _ROUTER |
| task-5d-final-client.log | Ran37 in0.051s; OK; EXIT0 | complete packaged client/CLI |
| task-5d-cinder-wwid-red.log | Ran1; FAILED(failures=1) | actual current Cinder attachment multipath_id contradiction wrongly eligible |
| task-5d-final-compute-correction.log | Ran33 in6.319s; OK | corrected router fixture and late current-Cinder WWID check, local+real conductor |
| task-5d-final-compute-control.log | Ran35 in6.629s; OK | above plus authorized alternate-path/same-WWID positive control in both transports |
| task-5d-status-kind-red.log | Ran1; FAILED(failures=1) | wrong journal kind503 instead of404 |
| task-5d-final-http-correction.log | Ran38; FAILED(failures=1) | attempted fix omitted required exception resource_id; classified implementation correction error, not accepted |
| task-5d-final-http-correction2.log | Ran38 in5.724s; OK | corrected exception resource_id |
| task-5d-final-http-control.log | Ran39 in5.655s; OK | final nonempty nested projection plus independent safe backend503 control |
| task-5d-style-last-control.log | EXIT1; E303 | extra blank line after adding path control; fixed |
| task-5d-style-http-control.log | EXIT1; two E501 | added HTTP assertions; AST-equivalent wrapping fixed |
| task-5d-style-final.log | EXIT0, no findings |33 changed/new Python files, existing E/F/W policy |
| task-5d-compile-final.log | Compiled33files; EXIT0 | cached interpreter in-memory compile, all changed/new Python |
| task-5d-diff-final.log | EXIT0, no findings | git diff --check |

The original438 run preceded two late production corrections, and the original
525 is **not** claimed wholly passing. Later production edits were exactly:
`nova/compute/lun_adoption.py:inventory` verifies current Cinder CI multipath_id
against the authoritative observed whole-device WWID; the33 then35 compute runs
exercise this collector through actual HTTP and both local/SQL-disabled real
conductor routes, positive FC/iSCSI and refusal. `nova/api/openstack/compute/
lun_adoption.py:show` maps wrong journal kind through DeviceMutationNotFound to
404; the final39 API run covers that path, safe503, authorization/replay and
nested projection. Other production paths were unchanged after the main runs.
Final formatting changes preserve identical ASTs. No broad rerun is claimed.

Exact bounded commands (cwd is this worktree; output redirected to the named
raw logs above):
```sh
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_adoption.LunAdoptionIntegrationTest.test_cinder_declared_wwid_cannot_contradict_whole_device
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_adoption
.venv/bin/python validation/run-unit.py nova.tests.unit.api.openstack.compute.test_lun_adoption.LunAdoptionHTTPTest.test_status_for_different_journal_kind_is_not_found
.venv/bin/python validation/run-unit.py nova.tests.unit.api.openstack.compute.test_lun_adoption
```
The compute module command produced correction33 and control35; the API module
command produced correction38/error1, correction2 38pass and control39pass.
Sync tpool applies only to fake-libvirt compute/native selections, never DB/API
or client selections, and does not qualify native behavior.

`task-5d-command-ledger.json` preserves all raw log paths, captured command
headers, exact expanded test identifiers and result tails. Early historical
shell argv/grouping was not embedded in logs; expanded selectors are reconstructed
from the actual runner output and labeled replay_argv, not represented as a
captured original command. The raw RED/GREEN outputs are retained unchanged.
This is an evidence-recording limitation, not hidden successful execution.
Client historical commands used PYTHONPATH=tools/lun-hotplug-client and unittest
discovery in tools/lun-hotplug-client/tests; final exact command is in its log.

No tests in these final selections were reported skipped. The warning ledger
`task-5d-warning-ledger.json` records exact warning text/counts: affected257,
fake-libvirt394, client0, compute-correction35, compute-control37,
HTTP-correction44 (includes failed attempt logs), correction2 41, control42.
Warnings include pbr distutils, SQLAlchemy Inspector, Eventlet deprecations,
policy JSON/redundant policy messages in failure logs; environment shim banners
explicitly say native syscalls fail closed and vendor storage_client absent.
Unselected backend qualifications below are not represented as skips or passes.

### Self-review and remaining boundaries

Reviewed actual journal state/CAS and separate-session admission/publication/
disposal tests, conductor OVO transport, native stable selection, current5c
startup/target receiver consumers, API projections and packaged client parsing.
Self-review found and fixed semantic numeric digest instability, nested output
whitelisting, contradictory protected/current Cinder WWIDs and wrong-kind status
mapping. My earlier progress claim that nested sentinel controls had already
passed in438 was inaccurate: that earlier fixture used empty nested arrays.
The final39 run explicitly supplies nonempty volume.connection_info and
controller.source_path sentinels, asserts exact surviving safe fields, and
proves the input sentinels existed. Status/accept replay use only explicit
scalar status fields and never copy receipt snapshots or raw compute objects.

Pure planner and real DB tests cover complete two-LUN atomic adoption and
mixed managed/adopted identity; full HTTP→Cinder→receipt→existing detach proof
uses one connected legacy LUN, executed through local and conductor transport.
No simultaneous live external Cinder/domain authority is claimed. Admin status
is scoped to a live server; no deleted-server scatter/gather surface is added.
No novel force-clear/native settlement or automatic replay is added.

### Complete changed-file manifest

- `doc/source/user/lun-hotplug.rst`
- `nova/api/openstack/compute/lun_adoption.py`
- `nova/api/openstack/compute/rest_api_version_history.rst`
- `nova/api/openstack/compute/routes.py`
- `nova/compute/device_mutation_contract.py`
- `nova/compute/lun_adoption.py`
- `nova/compute/lun_adoption_contract.py`
- `nova/compute/lun_hotplug.py`
- `nova/compute/lun_startup.py`
- `nova/compute/lun_target.py`
- `nova/compute/manager.py`
- `nova/compute/rpcapi.py`
- `nova/db/main/device_mutation.py`
- `nova/db/main/lun_adoption.py`
- `nova/db/main/lun_hotplug.py`
- `nova/objects/device_mutation.py`
- `nova/objects/lun_hotplug.py`
- `nova/objects/service.py`
- `nova/policies/volume_hotplug.py`
- `nova/tests/unit/api/openstack/compute/test_lun_adoption.py`
- `nova/tests/unit/api/openstack/compute/test_lun_hotplug.py`
- `nova/tests/unit/compute/test_lun_adoption.py`
- `nova/tests/unit/compute/test_lun_target.py`
- `nova/tests/unit/db/main/test_device_mutation_concurrency.py`
- `nova/tests/unit/db/main/test_lun_adoption.py`
- `nova/tests/unit/objects/test_lun_hotplug.py`
- `nova/tests/unit/objects/test_objects.py`
- `nova/tests/unit/virt/libvirt/test_lun_hotplug.py`
- `nova/tests/unit/virt/libvirt/test_lun_topology.py`
- `nova/virt/libvirt/lun_hotplug.py`
- `nova/virt/libvirt/lun_topology.py`
- `tools/lun-hotplug-client/README.md`
- `tools/lun-hotplug-client/nova_lun_hotplug/cli.py`
- `tools/lun-hotplug-client/nova_lun_hotplug/client.py`
- `tools/lun-hotplug-client/tests/test_cli.py`
- `tools/lun-hotplug-client/tests/test_client.py`

Ignored evidence is under this report directory: work checkpoint, report, final
runner, AST formatting helper, command/warning ledgers, full manifest and all
raw task-5d logs. No ignored evidence is included in the source commit.

Commit: `1c3cd50a62e62c05a92882af29dd296cd96c4b48`
`Add explicit administrator adoption for connected legacy LUNs`.
Parent is exact recorded BASE `686b8a4281557f9bbc688ac6223a2b4dcfa9f232`.
36 files changed,2487 insertions,94 deletions. `git diff --cached --check`
passed before commit (`task-5d-staged-check.log`); postcommit `git status --short`
empty. No push/merge/deployment. Independent full task review is next.

## Qualification limits retained

No Linux/QEMU/os-brick/SAN/guest/hardware/HA or firmware qualification. The cached
macOS runner has a capability import shim whose actual native syscalls fail
closed, import-only absent vendor storage_client, and selected synchronous tpool
for fake peers only. It is not scheduling or native cancellation proof.
Four independent backend source-publication cases remain unqualified and are
not converted into passes: SourcePublicationBackendTest.test_prior_read_view_
cannot_hide_source_from_lun, test_prior_read_view_cannot_hide_source_from_ordinary,
test_snapshot_publication_waits_for_lun_admission and
 test_snapshot_publication_waits_for_ordinary_admission. Authorized disposable
MySQL/MariaDB REPEATABLE READ and PostgreSQL READ COMMITTED runs remain required.
Nested installed FC custom-BaseException callback liveness remains inconclusive.
PVS exclusive-host NFS/access-principal qualification remains administrative,
not proven here; shared CephX last-deny remains held. Managed LUN capacity
extension remains held before native observation/dispatch. No external Cinder
resize rollback or universal QEMU limitation is claimed.

Nova reservations cannot linearize external Cinder administrators or out-of-band
libvirt writers; subsequent detach/restore always revalidate. New attach remains
disabled by default. Actual tasks5e-h,6 and7 remain necessary for the full feature;
this source task does not claim their native/lifecycle/HA producer completion.

# Task5d I1 correction — protected current boot and firmware

Correction source base `1c3cd50a62e62c05a92882af29dd296cd96c4b48`; full task base
remains `686b8a4281557f9bbc688ac6223a2b4dcfa9f232`. Read the released fix brief and
entire independent review. I1 is the sole Important finding; this correction is
ready for independent review, not self-accepted. No native/sysfs/firmware file
access, dependency change, cloud, power, child agent, push/merge or deployment.

## Descriptor, normalization and durable contract

Unreleased topology schema2 now requires `machine.boot`, an explicit version1
protected JSON descriptor. Schema1 does not gain observed boot guarantees;
its strict managed identity and prior restore semantics remain unchanged.
Missing boot on schema2 refuses; it is never interpreted as an empty BIOS
observation. The existing nested JSON OVO contracts already preserve it exactly:
service74, RPC6.10, scheduler4.6, mutation1.11 and topology1.1 remain unchanged.
No previously released receiver is qualified, no silent downconversion is added,
and no gratuitous object field/version or DB migration is needed for this
completion of the unaccepted schema2 contract.

Exact descriptor fields:

- `version`: integer1.
- `os`: exact `firmware,boot,loader,nvram,bios,bootmenu,features,smbios`.
  `firmware` is null/bios/efi; `boot` is ordered unique hd/network/cdrom/fd names.
  `loader` is null or `{path,attributes}` with supported readonly yes/no,
  type rom/pflash, secure yes/no, stateless yes/no. `nvram` is null or
  `{path,attributes}` with optional template path, format raw/qcow2 and
  templateFormat raw/qcow2. Explicit `type=file` normalizes to the text-file
  form; nested/network NVRAM is unsupported. Loader/NVRAM/template paths must
  be absolute, normalized and NUL-free, and remain protected internal data.
  File NVRAM requires pflash. No file contents are observed or frozen.
  `bios` is null or supported useserial/rebootTimeout attributes;
  `bootmenu` null or enable/timeout attributes; numeric timeouts normalize.
  `features` is a name-sorted unique list of `{name,enabled}` firmware features
  secure-boot/enrolled-keys, yes/no. `smbios` is null or supported mode
  sysinfo/emulate/host. Unsupported OS children/attributes refuse, including
  direct kernel/init forms, non-hvm OS mode and root bootloader/bootloader_args.
- `devices`: stable-identity-sorted `{identity,order}` entries for disk/interface
  boot children. Order is a positive integer, duplicate order/identity refuses,
  and unknown attributes such as loadparm refuse. OS and per-device order may
  not coexist. Decimal `02` and `2` normalize identically.
- `bindings`: map from boot disk stable frontend identity to `{uuid,volume_id}`
  for a protected matching BDM. Actual collector supplies *all* snapshot BDMs,
  including ordinary/root volumes. Native order is independent of BDMboot_index
  and desired InstanceBootDeviceList. Nonvolume devices retain frontend identity.
  Saved-front-end consumers recheck association; publication validates it against
  the exact protected snapshot. No caller order supplies authority.
- `origin`: accepted `{instance_uuid,host,node}` from the source instance.
  Node preserves the existing nullable binding semantics. Pure synthetic helper
  results may have origin null, but database publication requires exact equality
  with the admitted source snapshot. Origin identifies the accepted configuration;
  it is not a file existence, readability, ownership or relocation proof.

The descriptor is in the candidate topology and therefore the existing versioned
adoption digest. Native whole-inventory `_devices_digest` now also hashes OS
attributes and ordered OS child fingerprints; it previously omitted them.
Per-device numeric boot order normalizes before native hashing. Firmware
configuration is compared across scopes exactly except these stated canonical
forms; arbitrary live/config defaults or path differences are not excused.
The existing source snapshot continues to bind BDMs, host/node, metadata and
instance generation. No public preview/status/client field was added.

## Actual shared consumers and producer handoff

`lun_boot.observe/capture` reads supported actual XML without IO. `adopt` compares
both scopes and records the descriptor without changing native XML. DB topology
validation round-trips the supported nested grammar and atomic adoption commit
checks boot BDM association and exact origin. OVO/conductor round-trip retains
paths internally. `NativeAdapter._ready_snapshots` rejects boot drift; planner
checks existing schema2 boot and retains it for later allocations. Confirmed
allocation release removes only that disk's saved boot entry/association.

`restore_xml` validates current schema2 boot before restoring device addresses;
changed OS order/loader/NVRAM configuration refuses. Existing startup
`validate_existing` consumes this actual shared restore path. `saved_frontend`
applies the descriptor to synthetic compatibility XML and checks bindings;
this XML is not domain authority. `ManagedGuest.format_dom` preserves accepted
current order instead of generated defaults. Actual `_get_guest_config` calls
`prepare_guest` before the first deferred storage effect, verifies local origin
for resource-bearing configuration, and can fill an existing same-host NVRAM
path when the generated template matches. Rebuild then requires exact generated
firmware/loader/NVRAM identity, preserves supported BIOS/menu/SMBIOS state and
revalidates the full boot descriptor. A changed selected loader path refuses.
The builder tests exercise this seam with new attach disabled.

Existing desired PVS boot policy is still a local future-policy action, never
current XML evidence. `_get_guest_config` marks an explicitly supplied future
policy; if its actual generated order differs from accepted current order,
rebuild refuses before connection. **Task5e must add an explicit protected
boot transition/overlay** bound to source topology revision, current descriptor,
PVS boot-policy revision and exact device/BDM associations; completion must
publish the resulting accepted descriptor under the actual lifecycle authority.
No existing local policy receipt is repurposed as native dispatch permission.

**Target compatibility and resource readiness are separate.** Actual
`NativeAdapter.target_preflight` remains domainless/read-only, validates saved
frontend and checks domain capabilities for selected loader path, pflash and
secure support. It does not require any file-preparation effect and therefore
does not create a preflight/ownership cycle. Supported UEFI compatibility passes
with the source NVRAM configuration still present and no destination file work.
Capability loader-path membership is only compatibility, not ownership proof.

Actual target use is held at `_get_guest_config` before deferred connections,
managed `pre_live_migration` after read-only compatibility but before connections,
`TargetSession.check_binding`, and common startup `connect_volume`. A firmware-
resource descriptor whose accepted origin is not the current instance/host/node
raises the fixed internal `ResourceUnavailable` condition. Public errors remain
safe generic unsupported responses. BIOS configurations without such resources
are unaffected; ordinary same-host UEFI restoration is positively tested.

**There is currently no destination firmware-resource receipt input.** Tasks5f/g/h
(and relevant5e same-host file-readiness work) must extend the protected lifecycle/
destination receipt and its DB/OVO validation with an exact source descriptor
hash/revision, source and destination instance/host/node, immutable loader image
identity/configuration, NVRAM source identity and selected destination path/
format/template, destination ownership/access/resource preparation evidence,
and the winning owner/generation/revision/phase. Mutable NVRAM bytes must remain
mutable; their contents are not this immutable descriptor digest. A later typed
receipt must connect compatibility, authorized preparation, observed completion
and actual guest use, with explicit path relocation and invalidation handling.
A bare boolean or matching path cannot satisfy that extension. This correction
neither invents that producer nor claims cross-host firmware support complete.

## Exact evidence and failure classification

All paths below are relative to this ignored report directory. Exact commands,
argv and environment for every focused attempt are recorded in
`task-5d-i1-command-ledger.json` from the actual executor commands (not inferred
pass counts). The final driver is `task-5d-i1-final.py`; it writes full command
headers and exit status. No original438/525 blanket rerun was performed.

| task-5d-i1 raw log | Actual result and classification |
| --- | --- |
| boot-red.log |3 actual behavioral failures: OS scope mismatch accepted, unchanged native hash, restore retained changed boot |
| descriptor-red.log |10run/6fail: above plus missing UEFI/per-device saved representation and unsupported-form refusal |
| boot-green1.log |10pass |
| consumer-red.log |2run/1fail1error: new collector rejected initial empty schema2; builder fixture missing import |
| consumer-red2.log |2run/1fail1error: readiness ignored boot drift; generated SMBIOS unsupported |
| consumer-green.log |2run/1error: generated SMBIOS remained unsupported after kernel fixture cleanup |
| consumer-green2.log |2pass after explicit SMBIOS support and readiness binding |
| builder-red.log |2errors: origin field not yet accepted; test future-policy fixture used wrong keys |
| builder-red2.log |2run/1fail1error: actual future policy silently overwritten; same-host generated NVRAM lacked accepted file path |
| consumers-green.log |51pass, actual builder4, pure10, complete adoption local/conductor37 |
| schema-red.log |1behavioralfail: schema2 publication accepted missing boot descriptor |
| schema-green.log |41run/2errors: new origin validator incorrectly excluded existing nullable node binding |
| schema-green2.log |41pass after retaining nullable node semantics |
| target-controls.log |3run/1error: new native test missing local topology import |
| target-controls2.log |3pass: read-only UEFI capability positive/negative, actual target config refusal, semantic order digest and BDM association |
| style-first.log |15formatting findings; no warning policy/dependency changes |
| style-second.log |2remaining E501 findings |
| final-normal.log |146 in12.163s, OK, EXIT0 |
| final-fake.log |276 in39.417s, 275pass+1error, EXIT1: malformed XML reached new plan boot parse before existing _snapshot normalization |
| osmode-red.log |1behavioralfail: non-hvm OS mode/root bootloader remained unrepresented |
| final-correction.log |159 in9.836s, OK: full topology/native/adoption modules plus5 actual-builder controls |
| style-final.log |EXIT0; no findings,14changed/new Python files |
| compile-final.log |Compiled14files, EXIT0; cached interpreter in-memory compilation |
| diff-final.log |fix diff and full686b8a4 diff --check both EXIT0 |

Main command:
```sh
.venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5d-i1-final.py
```
Exact superseding command:
```sh
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.virt.libvirt.test_lun_topology nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.compute.test_lun_adoption nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_adopted_current_boot_overrides_generated_default nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_adopted_uefi_same_host_restore nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_adopted_uefi_changed_path_refuses_before_use nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_adopted_future_policy_needs_explicit_transition nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_adopted_target_resources_need_provenance
```

Do not label original276 wholly passing. Late production corrections after that
matrix were exactly `lun_topology.plan` moving its new boot check after existing
XML validation, and `lun_boot.observe` refusing non-hvm/unknown OS-type attributes
and root bootloader forms. The159 rerun covers both full affected helper/native
modules, actual collector/publication/local+conductor, and all5 new builder
consumers. Unchanged remaining startup/target/driver selections passed in276;
DB/API/OVO/concurrency passed in146. No source edit followed159 except reports.

Warning ledger `task-5d-i1-warning-ledger.json` records exact texts/counts:
normal122, fake135, correction41 warning lines; zero reported skipped tests.
These include cached pbr/distutils, SQLAlchemy Inspector and Eventlet warnings;
failed-attempt logging also exposes existing JSON/redundant policy warnings.
Capability and absent vendor storage_client shim banners remain explicit.
Sync tpool only applies to selected fake-libvirt peers, not native execution.
No warning suppression or dependency installation occurred.

## Self-review, qualification limits and correction manifest

Reviewed descriptor grammar, default/explicit-policy distinction, strict source
restore versus generated config, origin association, source path confidentiality,
read-only compatibility versus later resource readiness, retained old schema
semantics, and exact publication/OVO transport. No read of firmware/NVRAM contents
or file-preparation authority was added. Boot index is not equated with actual
native order. Existing scope warnings and gates in the original report remain:
backend isolation qualifications, installed nested-FC liveness, PVS access-
principal/NFS/shared-CephX constraints, managed LUN extension, actual5e-h/6/7,
and Linux/QEMU/guest/SAN/native/operational qualification are still outstanding.

Complete I1 changed-file manifest (15paths, including new boot module):

- `doc/source/user/lun-hotplug.rst`
- `nova/compute/lun_adoption.py`
- `nova/compute/lun_startup.py`
- `nova/compute/lun_target.py`
- `nova/db/main/lun_adoption.py`
- `nova/db/main/lun_hotplug.py`
- `nova/tests/unit/compute/test_lun_adoption.py`
- `nova/tests/unit/db/main/test_lun_adoption.py`
- `nova/tests/unit/virt/libvirt/test_driver.py`
- `nova/tests/unit/virt/libvirt/test_lun_hotplug.py`
- `nova/tests/unit/virt/libvirt/test_lun_topology.py`
- `nova/virt/libvirt/driver.py`
- `nova/virt/libvirt/lun_boot.py`
- `nova/virt/libvirt/lun_hotplug.py`
- `nova/virt/libvirt/lun_topology.py`

Correction commit: `4a84762d9a5df8c4991f04786edd46fe9ae3e779`; parent exact correction base
`1c3cd50a62e62c05a92882af29dd296cd96c4b48`. Staged diff check passed;
postcommit worktree clean. Exact commit/parent/status evidence:
`task-5d-i1-commit.log`. No push/merge/deployment. Ready for independent I1
review; no Task5d acceptance asserted.

## I2/I3/M2 correction from 4a84762 — 2026-11-13

Correction base: `4a84762d9a5df8c4991f04786edd46fe9ae3e779` (the reviewed I1
correction: original I1 closed, Task5d still unaccepted). Full task base remains `686b8a4281557f9bbc688ac6223a2b4dcfa9f232`.
This appendix supersedes the prior claim that all nonvolume boot devices retain
only frontend identity: matched image/local and blank/local BDMs now have the
explicit association below. No Task5d acceptance or Task5e release is asserted.
Root authorized both additional transport corrections in the I2/I3 brief after
the actual complete-BDM conductor consumer reached them; neither was hidden by
mocking a returned record, serializing a caller cell marker, or bypassing a guard.

### Result and exact contract

**I2:** `db.main.lun_hotplug.write_detach` independently derives the permitted
release with `lun_topology.release_allocation(before, volume_id)` from the sealed
before topology. It requires exact equality of the supplied after topology,
matching BDM UUID, actual current topology equal to sealed before, absent BDM,
confirmed BDM destruction, and all existing owner/revision/seal guards. The same
transaction/CAS persists allocations, preserved_devices **and machine** plus the
operation receipt. Only the departing disk's boot entry/association is removed;
other root/NIC order, firmware/origin, controllers and addresses remain exact.
No extra physical phase, effect retry or reconstruction from the removed BDM.
Actual HTTP adoption → normal detach succeeds locally and through the real
conductor serializer; remaining root order1 and NIC order3 survive, departing
LUN order2 disappears, empty controller remains, allocation release is confirmed,
and active operation clears. Sealed unrelated boot-order and firmware changes
reach the real DB writer, fail, retain topology and CAS revision atomically,
and leave the normal executor in reconciliation after already-confirmed BDM
removal. This is correct refusal, not physical rollback or replay.

**I3:** Schema2 `machine.boot` retains version1 and the full I1 descriptor
`{version, os, devices, bindings, origin}`. The OS/firmware/resources/origin and
selector fields are unchanged. `bindings` is keyed by exact `disk:<target_dev>`:

```json
{
  "disk:sdb": {"uuid": "<BDM UUID>", "volume_id": "<volume UUID>"},
  "disk:sda": {"uuid": "<BDM UUID>", "volume_id": null,
               "source_type": "image", "destination_type": "local"}
}
```

The second form also permits protected `source_type="blank"`. It permits no
other source/destination pair. Volume associations retain the exact two-key
shape and require both UUIDs; actual protected BDM source/destination must be
volume/volume. The two-field serialized association has implicit volume
semantics (the helper's defaults also preserve existing minimal pure fixtures).
Missing volume UUID on source_type=volume is not reclassified as local. Matching
is by stable target device name, then requires exactly one BDM and exact saved
association, so duplicate devices, BDM UUID changes and source/destination drift
refuse. Actual native boot order remains separate from BDM.boot_index and desired
InstanceBootDeviceList. Capture, publication validation, OVO JSON roundtrip,
check_bindings, synthetic frontend and real generated guest configuration agree.

`lun_boot.current_bindings(topology, context, instance_uuid)` uses the existing
BlockDeviceMappingList OVO read for **all** BDMs of the exact saved instance,
checks saved associations and returns this observation. It does not replace the
protected snapshot or add connection authority. Schema1 and descriptors without
associations do not need this read. Existing volume-only `request.bindings` and
target connection bindings remain unchanged.

Actual complete-BDM consuming seams:

| Consumer | Context/guard and use |
|---|---|
| `lun_startup.validate_existing` | Existing session-owned instance, saved topology, session context; association check before native guest read/validation. |
| `lun_startup.connect_volume` | Existing session action/check_binding first; exact saved instance complete-BDM check before resource gate and volume effects. |
| `LibvirtDriver._get_guest_config` | Managed topology, session context (otherwise supplied/instance context), complete association check before prepare_guest, XML validation and deferred volume effects. Actual DB-backed local-root restore and durable UUID rebind refusal exercised. |
| `lun_target.receive_preflight` | `source()` first resolves authoritative InstanceMapping/cell and validates owner/revision/source instance; complete-BDM OVO read occurs inside explicit source-cell context, before target frontend compatibility; existing source() recheck follows peer read. |
| `NativeAdapter.target_preflight` | Optional internal `boot_bindings` supplies complete associations to saved_frontend; volume connection list is preserved. |
| `TargetSession` and actual pre-live consumers | Source/target receipt authority and complete boot binding checks remain before target connection/config use. Existing actual pre-live connection/unknown/drift tests are covered by target module. |

The actual SQL-disabled conductor control deliberately starts receiving from the
wrong caller cell, asserts the complete-BDM OVO request is routed to authoritative
source cell2 and exact instance UUID, and reaches real source/reference/require,
receive_preflight, target_delegate, TargetSession claim and repeated preflight.
Only domain capability/native access is fake. No compute SQL, caller-substituted
instance, target-local BDM read or transaction held across the peer read is used.

**M2:** Protected native normalization now agrees with the supported descriptor
forms for childless file NVRAM (`type=file` equals omitted type), BIOS
rebootTimeout and bootmenu timeout decimal spellings. Actual HTTP previews have
equal digest for `12/012`, `3/03`, file-NVRAM type spellings, and different digest
for timeout4. No file/content reads. Invalid integer text stays raw; a late
focused RED also found out-of-range negative timeouts were being canonicalized.
They now retain distinct raw spellings (`bios -02/-2`, `bootmenu -01/-1`). Existing
unsupported descriptor forms remain ineligible; schema1 is not given a fabricated
boot descriptor, and existing strict managed/adopted device selectors are intact.

### Bounded transport corrections needed for the actual I3 consumer

1. **Fixed target proposal:** NovaObjectSerializer recursively reconstructs nested
Flavor/ImageMeta objects on RPC ingress and returned receipts. The previous DB
writer required dictionaries and source/receive compared those reconstructed
objects against primitives. `lun_target.canonical_proposal` handles only exact
`{flavor,image}`; exact Flavor/ImageMeta object types or their fixed current-version
Nova primitives, expected namespace/name, permitted primitive keys, field names,
and changes-list field names. Image alone may be null. It serializes exact typed
objects and sorts the changes field list before immutable equality. No arbitrary
object-to-primitive or generic dictionary bypass. DB `startup.target_request`
normalizes ingress and replay equality; `source()` normalizes returned receipt;
TargetSession's repeated preflight normalizes before reconstruction. Real
conductor tests use Flavor plus nested ImageMetaProps, reject a changed flavor,
wrong object kind, and version999.0 before destination effects/publication.

2. **Trusted serving cell:** RPC RequestContext intentionally loses local
cell_uuid/db_connection/mq_connection; the former delegate/claim marker test
refused the real qualified conductor call. No global context serialization change.
`db.main.lun_target._serving_cell` first enforces DISABLE_DB_ACCESS, captures the
**actual** selected writer manager/engine, and finishes a cell reader observation
of the durable source record. Outside the cell writer transaction it resolves
InstanceMapping and target HostMapping plus source HostMapping when source host
exists; their CellMappings must agree, be non-cell0, match requested target cell
and any protected source_cell_uuid, and contain a database connection identity.
Missing mappings (including HostMappingNotFound, which is an Invalid subtype)
become the fixed conflict; there is no bare-context-marker fallback.

The authoritative CellMapping resolves its database URL/templates through the
existing object/context mechanism. The helper obtains that mapping's writer
engine and compares it with the captured serving writer: **same engine object**
is sufficient; distinct SQLite engines are always refused even if their in-memory
URLs are equal; distinct non-SQLite engines require exact SQLAlchemy URL equality
(including connection parameters). Aliases, credentials, differing driver/URL
spellings and unqualified equivalent databases may therefore conservatively
refuse. This is not a generalized database identity platform or production
backend qualification. URLs/credentials remain internal variables, never error
messages, logs, records or receipts. The private verified context is derived from
authoritative mapping, retains the **original serving manager**, and does not
retarget a mismatched call to a different database. Inside the writer transaction
`context.session.get_bind() is captured_engine` is checked again before mutation.

The same wrapper applies to delegate, claim, check, connection, dispatch, confirm
and unknown, so subsequent receipt progression cannot waive serving identity.
Existing source owner/revision/generation, instance/topology/BDM barriers, exact
target/connector and phase/grant checks remain in their writer. Existing external
target ComputeNode/Service74/root-provider/trait qualification remains unchanged.
The API DB mapping dependency already exists in source()/target_identity and is
now explicit at target receipt progression too; no API mapping reads occur under
the cell writer lock (the real-conductor observer asserts absent engine context
at HostMapping reads). Tests exercise lost-marker positive and mismatched
InstanceMapping, source HostMapping, target HostMapping, missing HostMapping and
serving engine. The wrong-serving-engine case makes all API mappings agree with
cell1 while the actual record/serving writer remain cell2. Revision and absence of
destination receipt are checked after each refused delegation.

These are bounded internal compatibility fixes, not a new lifecycle engine.
No wire/OVO/schema/API/CLI version increment in this unreleased Task5d correction:
service74, compute RPC6.10, scheduler RPC4.6, unchanged conductor object-class
calls targeting RPC3.0, mutation OVO1.11 and topology OVO1.1 continue to carry the fixed nested JSON contract. The previously documented API,
client, feature flag, public projection and root detach prohibition are unchanged.

### Verification, failed attempts and late changes

All paths below are under
`.superpowers/sdd/2026-11-10-nova-lun-hotplug/` in this worktree. All unit invocations
use the existing cached `.venv/bin/python validation/run-unit.py`; no install or
harness/dependency change. Fake-libvirt selections alone use
`NOVA_UNIT_SYNC_TPOOL=1`; this is not concurrency/native scheduling evidence.

| Raw log | Actual result and classification |
|---|---|
| `task-5d-i2-i3-red.log` | 3 tests, 3 intended behavioral failures: boot-ordered normal detach, local/image root publication, equivalent NVRAM/timeout digest. |
| `task-5d-i2-i3-green.log` | 3 tests: 2 pass, 1 fixture lookup error (idempotency key supplied as operation ID). Fixed to actual get_replay; not a successful 3-test run. |
| `task-5d-i2-i3-green2.log` | 45/45 adoption module at that stage. |
| `task-5d-i2-i3-negative.log` | 4/4: actual sealed DB release edits, ambiguous/malformed local boot and rebound preview. |
| `task-5d-i3-consumers.log` | 3: local/conductor publication + source restore pass, target fixture missing actual driver capability errors. |
| `task-5d-i3-target-source.log` | 1 error: target proof fixture lacks required compute service version. |
| `task-5d-i3-target-source2.log` | 1 error: strict adoption fixture Cinder attachment missing server_id. |
| `task-5d-i3-target-source3.log` | 1 error: fixture InstanceDeviceMutation.get missing exact instance/project scope arguments. |
| `task-5d-i3-target-source4.log` | 1 actual transport error: returned Flavor object fails primitive equality. |
| `task-5d-i3-target-source5.log` | 1 intended diagnostic equality failure exposing that exact object/primitive mismatch. |
| `task-5d-i3-target-ingress-red.log` | 1 actual transport error: DB target_request rejects reconstructed typed Flavor ingress. |
| `task-5d-i3-target-source6.log` | 1/1, real reference→require→receive with complete source-cell BDMs after fixed proposal canonicalization. |
| `task-5d-i3-builder.log` | 1 fixture error: second builder call reused already-mutated disk_info. |
| `task-5d-i3-builder2.log` | 1/1, copied pristine second-build fixture; actual local boot restore/rebind refusal. |
| `task-5d-i3-target-complete.log` | 2: wrong-version refusal passes; TargetSession fixture missing destination delegation errors. |
| `task-5d-i3-target-complete2.log` | 2: wrong-version refusal passes; actual conductor delegation fails at lost cell marker. |
| `task-5d-i3-cell-red.log` | 5: 1 actual lost-marker error, **4 fixture assertion failures**, because reconstructed cell_uuid exists and is None rather than absent. These are not four independent production defects. |
| `task-5d-i3-cell-green.log` | 41/41 complete target module after serving-cell binding. |
| `task-5d-i2-i3-final-normal.log` | **82/82**, exit0: affected DB and OVO modules. |
| `task-5d-i2-i3-final-fake.log` | **268 total =266 pass+2 errors**, exit1: no-TX observer incorrectly omitted classmethod cls argument; missing HostMapping refusal escaped as HostMappingNotFound rather than fixed conflict. Not wholly passing. |
| `task-5d-m2-bounds-red.log` | 1 intended behavioral failure: unsupported negative timeout spellings collapsed. |
| `task-5d-i2-i3-final-cover.log` | **100/100**, exit0: complete target42 + native56 + actual local/conductor digest controls2, after all three late corrections. |

The original focused RED command was:

```sh
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_adoption.LunAdoptionIntegrationTest.test_boot_ordered_detach_atomically_preserves_remaining_boot nova.tests.unit.compute.test_lun_adoption.LunAdoptionIntegrationTest.test_local_image_root_boot_publishes_and_restores nova.tests.unit.compute.test_lun_adoption.LunAdoptionIntegrationTest.test_supported_nvram_and_timeout_spellings_have_same_digest
```

The same three selectors produced first green; `green2` selected the complete
`nova.tests.unit.compute.test_lun_adoption` module as it then stood. Exact runnable
selector sets for every historical focused attempt, derived from the raw log's
recorded test IDs where the original argv was not embedded, are in
`task-5d-i2-i3-attempt-commands.md`; they are explicitly reproduction commands,
not invented claims of captured argv. The final selection script and final raw
logs do capture expanded exact argv:

```sh
.venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5d-i2-i3-final.py
```

The normal selection is DB main test_lun_adoption/test_lun_hotplug and objects
test_lun_hotplug/test_device_mutation. Fake selection is native test_lun_topology/
test_lun_hotplug, compute test_lun_adoption/test_lun_startup/test_lun_target, and
six actual managed guest boot builder selectors. The full expanded command is
first line of each final-normal/final-fake log and the saved script is unchanged.
This is the affected selection, not a rerun of the earlier I1 146/276/159 suites.

Exact late RED and superseding command:

```sh
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.virt.libvirt.test_lun_hotplug.NativeAdapterTest.test_unsupported_negative_boot_timeout_hashes_remain_distinct
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_target nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.compute.test_lun_adoption.LunAdoptionIntegrationTest.test_supported_nvram_and_timeout_spellings_have_same_digest nova.tests.unit.compute.test_lun_adoption.LunAdoptionConductorTest.test_supported_nvram_and_timeout_spellings_have_same_digest
```

Only two production paths changed after the 82/268 selection:
`nova/db/main/lun_target.py` explicitly catches HostMappingNotFound;
`nova/virt/libvirt/lun_hotplug.py` retains out-of-range timeout text. The observer
signature correction is test-only, and the unsupported timeout test was added.
The 100-test superseding selection covers both entire changed production modules
and actual HTTP digest controls. The other original 266 passing scenarios retain
their earlier coverage; this report does not imply they ran after those edits.
There were no further semantic changes after100. A subsequent full style pass
fixed only E302/W503 whitespace in DB lun_target with AST equality asserted;
current style/compile/diff checks ran after that formatting.

Static records: `task-5d-i2-i3-style-first.log` (14 formatting findings),
`style-second.log` (6 E501 +1 unused fixture import), `style-full.log` (6 E302
+1 W503), and `style-final.log` (exit0). Prefix each shortened name with
`task-5d-i2-i3-`. Final command is full changed12path flake8
`--isolated --select=E,F,W --ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731`;
its exact expanded argv is in style-final.log. Ignored indentation categories
match the existing task check profile, not new suppression. Earlier narrow
E9/F63/F7/F82/F401 check also passed, separately recorded in static.log. Python
compile of all12 changed files passed; `git diff --check` and full-task
`git diff --check 686b8a4281557f9bbc688ac6223a2b4dcfa9f232` both exit0. No dependency,
policy warning or runtime shim was suppressed.

### Self-review, limits and handoff

Reviewed all12 changed paths and consumer boundaries. The actual DB writer does
not trust after-machine replacement; nullable associations cannot turn malformed
volume storage into local storage; fresh complete BDMs must equal saved boot
association; proposal normalization does not add target authority; serving-cell
proof is independent of caller context flag and rechecked against writer binding.
No source CI/BDM rewrite, aliases/address rewrite, public path expansion, new
schema migration or effect engine. Root LUN detach remains forbidden. Existing
flagoff read/status/restore behavior and legacy schema1 tests remain covered.

Retained warnings are the cached macOS native capability shim, absent vendor
storage_client, synchronous fake tpool, pbr/distutils and SQLAlchemy/Inspector/
Eventlet deprecations, and inherited policy JSON/redundant-rule warnings. All are
unit-environment limits, not source/native acceptance. No tests were skipped in
the final selections. SQLite proves these deterministic DB/CAS branches; it does
not qualify MariaDB/PostgreSQL locking, connection aliases or live multi-cell
routing. Real serializer/handler/object/DB execution with fake transport does
not prove broker/network deployment. The actual-conductor positive here is the
cold-migration receiving contract; this is not blanket native lifecycle support.

The I1 resource handoff is unchanged: readonly target compatibility can pass
before target file preparation. Actual target config/connection use for foreign
origin loader/NVRAM remains held by require_local_resources until later5e/f/g/h
supply the protected resource receipt extension specified in the I1 appendix;
current receipts do not already contain that proof. No source-path copying,
bare boolean readiness, or blanket UEFI ban. Same-origin UEFI restore remains
covered by the actual builder selection. Future PVS desired-policy overlay and
transition stays5e, distinctly from captured current XML boot. Remaining task5e-h,
6/7, vendor backend/native PVS/nested-FC/principal/LUNextension qualification and
disabled-default gates all remain mandatory. No native/cloud/power work occurred.

Complete changed-file manifest relative to correction base (12 paths):

- `nova/compute/lun_startup.py`
- `nova/compute/lun_target.py`
- `nova/db/main/lun_hotplug.py`
- `nova/db/main/lun_target.py`
- `nova/db/main/startup.py`
- `nova/tests/unit/compute/test_lun_adoption.py`
- `nova/tests/unit/compute/test_lun_target.py`
- `nova/tests/unit/virt/libvirt/test_driver.py`
- `nova/tests/unit/virt/libvirt/test_lun_hotplug.py`
- `nova/virt/libvirt/driver.py`
- `nova/virt/libvirt/lun_boot.py`
- `nova/virt/libvirt/lun_hotplug.py`

No new tracked file. Report/checkpoint/scripts/raw logs are ignored task artifacts.
Commit/parent/clean-state evidence follows after the local commit.

Correction commit: `2ba5d9b7d242eaa7f07938972c6c96e9e0a96678`; parent `4a84762d9a5df8c4991f04786edd46fe9ae3e779`.
Staged and committed diff checks exit0; postcommit worktree clean. Evidence:
`task-5d-i2-i3-commit.log`. No push/merge/deployment/default activation.
Ready for independent full correction review from4a84762; Task5d unaccepted.

## I4 correction — fresh mapping identity before cache equality, 2026-11-13

Correction base: `2ba5d9b7d242eaa7f07938972c6c96e9e0a96678`; full task base
`686b8a4281557f9bbc688ac6223a2b4dcfa9f232`. Read the complete I4 brief and prior
I2/I3 review. Original I1/I2/I3/M2 are closed by that review; Task5d remains
unaccepted pending independent I4 review. The reviewer's import-order failure,
nondiagnostic preliminary conductor refusal, and discriminating helper probe
remain classified in task-5d-i2-i3-review.md; they are not claimed as author runs.

### Identity correction and retained boundary

The sole production change is in `nova/db/main/lun_target.py::_serving_cell`:

1. Existing SQL prohibition, actual selected writer manager/engine observation,
   source journal observation and authoritative Instance/Host/Cell mapping checks
   still precede the writer transaction.
2. Parse the **freshly resolved** `cell.database_connection` with SQLAlchemy's
   `make_url`. This is local parsing only: no plugin load, URI dereference,
   connection or arbitrary file read. Missing/empty identity is already rejected;
   invalid argument, type or value parses become the fixed conflict. The conflict
   is raised **outside** the parser exception scope, so a parser exception that
   contains URL/credential text is not attached as exception context.
3. Require `actual_serving_engine.url == freshly_parsed_mapping_url` **before**
   calling set_target_cell or accepting any same-engine shortcut. A warm UUID
   cache therefore cannot replace current authoritative identity. A changed URL
   refuses before cache lookup/engine creation, rather than refreshing the cache
   or redirecting the write to make the request appear valid.
4. If the existing context/cache mechanism supplies an expected engine, require
   its URL to equal the same fresh mapping URL too. Retain the prior independent
   SQLite-engine refusal, exact non-SQLite engine URL comparison, original serving
   manager pin and actual session bind identity recheck inside the writer.

Comparisons use SQLAlchemy URL value equality, including driver, credentials,
host/port/database and query parameter values; this is not an alias resolver or
network/database-equivalence probe. Equivalent configured aliases, differing
credentials/driver names and unqualified routing configurations may conservatively
refuse. SQLite still requires **the same engine object**, even when two independent
SQLite engines have identical URLs. No URLs/credentials enter public errors,
receipts or new logging. The malformed-URL control checks fixed conflict text
and absent exception context with synthetic sentinel input. The global CELL_CACHE,
RequestContext serialization and DB context factory are unchanged.

All seven existing target receipt methods continue to use the same wrapper:
delegate, claim, check, connection, dispatch, confirm and unknown. No owner,
revision, generation, instance/BDM, connector, target node/service/root provider,
source-cell or phase/grant barrier was weakened. API mapping reads remain outside
the cell writer, compute SQL stays disabled, and actual serving bind is checked
again before mutation. The API DB mapping dependency and deployment qualification
limits described in the previous appendix continue to apply. No wire/OVO/API/CLI,
boot descriptor, selector, schema, feature flag or lifecycle contract changed.

### Matching fixture and discriminating regression proof

The existing CellDatabases fixture uses logical UUID connection identifiers while
its actual engines have SQLite URLs. Production validation must not accept those
logical names as database identity. The target test class now persists cell2's
actual engine URL as its mapping database_connection and registers that same URL
as another routing key for the **same existing fixture manager**. It does not
replace/mock engine.url, the authority helper, an API mapping getter, or a global
production context/cache function. Schema/real SQLite DBs and real object loading
are retained; actual set_target_cell warms the normal cache.

The new helper regression first obtains a successful unchanged-mapping baseline,
asserts persisted URL equals actual engine URL, and asserts the real cache holds
that engine. It saves a different database URL on the same CellMapping UUID,
reloads InstanceMapping to confirm the changed authoritative value, and confirms
the old cache still holds the old engine. The corrected helper refuses; the whole
source record and events remain unchanged. The replacement path is an inert test
identifier; no database file is opened for it.

The actual conductor regression requires successful real target_delegate first,
with compute SQL disabled, actual context/OVO serialization and a canonical
connector_evidence envelope. It snapshots the complete serialized source record,
updates the same-UUID mapping via the real object/API DB path, confirms fresh
mapping and unchanged cache, then calls actual target_claim. Before the fix this
claim **succeeded and returned a changed destination-owner receipt** (the true
RED). After the fix it refuses and the complete serialized record is unchanged:
revision, phases, existing destination/local receipts and all other fields. The
baseline destination receipt remains present with its original state; this is
not a claim that no baseline receipt existed. The wire context has no trusted
cell marker and no native/storage effects occur.

The other-cell negative fixtures now persist that other engine's real URL too,
prewarming its actual cache through set_target_cell, and explicitly assert two
independent engine objects with equal SQLite URLs. In the serving mismatch case,
all API cell identities agree while actual writer and cached expected engine are
distinct; refusal therefore retains the independent-engine condition. Source,
target and instance mapping drift controls likewise use valid unchanged data.

**Correction to the earlier evidence claim:** the previous mapping-negative
fixture passed a raw connector dictionary where target_delegate expects the
canonical connector_evidence envelope. Its observed refusal alone could therefore
be satisfied by the unrelated connector-shape guard. The helper source checks
were present, but those negative results were not discriminating evidence for
all mapping guards. This batch fixes the fixture through the existing production
connector_evidence constructor; no storage-contract source change. The successful
actual delegate baseline and the entire target module with these strengthened
controls now pass. The original helper-positive/conductor-positive evidence and
prior raw logs are retained, not silently relabeled.

### Exact commands, attempts and results

All raw logs are under `.superpowers/sdd/2026-11-10-nova-lun-hotplug/`.
Working directory is `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`.
The same exact focused command produced `task-5d-i4-red.log` and
`task-5d-i4-green.log`, before/after the implementation respectively:

```sh
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_target.TargetContractTest.test_same_uuid_changed_mapping_refuses_cached_serving_helper nova.tests.unit.compute.test_lun_target.TargetContractTest.test_same_uuid_changed_mapping_refuses_conductor_receipt nova.tests.unit.compute.test_lun_target.TargetContractTest.test_invalid_current_mapping_refuses_without_url_in_error
```

- **red:** 3 tests1.711s, 2 failures. Actual helper stale identity and malformed
  mapping acceptance fail as intended. The initial conductor refusal passes but
  is nondiagnostic because of the raw connector fixture described above.
- **green:** 3 tests1.677s, OK, exit0. This uses the strengthened conductor test,
  including successful delegate before same-UUID change and refused later claim;
  malformed, invalid-port and empty identity controls all pass.

The strengthened conductor test was run twice before implementation with this
exact command:

```sh
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_target.TargetContractTest.test_same_uuid_changed_mapping_refuses_conductor_receipt
```

- `task-5d-i4-conductor-red.log`: 1 test0.974s, 1 **fixture error**, baseline
  target_delegate rejects raw connector shape at validate_connector_evidence.
  This is not evidence of a database-identity regression or successful baseline.
- `task-5d-i4-conductor-red2.log`: 1 test0.983s, 1 **behavioral failure** after
  canonical connector correction: baseline delegation succeeds, persisted mapping
  changes, then actual conductor target_claim succeeds instead of refusing. This
  is stronger evidence than the reviewer's helper-only probe; the old-code
  destination-owner mutation was actually returned through the real serializer.

Final covering command, captured in `task-5d-i4-cover.log`:

```sh
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_target
```

**45 tests16.888s, OK, exit0, no skips.** Covers the three new cases plus existing
actual lost-marker/complete-BDM/proposal receiving controls, source/target/cell
negatives, target receipt progression, pre-live connection/drift/unknown paths
and existing offloaded/local target contracts. No prior whole82/268/100 selection
was rerun. Sync tpool is used only for this fake-libvirt test module; no scheduling,
physical SAN or installed native proof is implied.

Static first attempt `task-5d-i4-static.log`: full changed-path style finds two
E501 lines; compile2 and correction/full-base diff checks pass. The two formatting
changes after45 are one comment shortening and one assertion line wrap; AST
identity before/after was asserted for each file. No semantic source change
followed the passing45. Current checks in `task-5d-i4-static-final.log`:

```sh
.venv/bin/python -m flake8 --isolated --select=E,F,W --ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/db/main/lun_target.py nova/tests/unit/compute/test_lun_target.py
git diff --check
git diff --check 686b8a4281557f9bbc688ac6223a2b4dcfa9f232
```

All exit0. Python `py_compile.compile(path, doraise=True)` passes both changed
paths. Style profile is unchanged from the prior accepted check profile. No new
warning/dependency suppression. Retained capability/vendor/tpool banners and
pbr/distutils, SQLAlchemy, Eventlet and policy deprecations remain unit-environment
limitations. Every author failed/fixture/nondiagnostic attempt is recorded above.

### Self-review, manifest and handoff

Read both changed-file diffs completely. The fresh identity check executes before
cache equality and independent of the actual/cached engine being the same object;
parser failures leave no raw exception context. The cache is neither rewritten
nor used to retarget a mismatched writer. Current expected-engine identity is also
validated; equal-URL distinct SQLite engines still refuse. Matching positive
fixtures represent real persisted engine identity. Other invariants and fixed
boot/BDM/proposal consumers remain intact under the covering target module.

Complete changed manifest relative to2ba5d9b (two files, no new tracked file):

- `nova/db/main/lun_target.py`
- `nova/tests/unit/compute/test_lun_target.py`

No backend, native/cloud/power, dependencies, push, merge or activation. Exact
non-SQLite URL rules are source-checked, not qualified against a live database
server; SQLite/serializer proofs do not certify deployment aliases or broker
routing. All existing Task5e–h/6/7 and native/backend/nested-FC/principal/LUNextension
gates remain. Future PVS desired-policy transition and foreign-origin firmware
resource receipt producers remain mandatory and held exactly as documented;
this cache correction adds no producer or lifecycle authority. Task5d remains
unaccepted until root's independent correction review.

I4 correction commit: `1fe710bb5484e12afa41972f48d04e196bdafcef`; parent `2ba5d9b7d242eaa7f07938972c6c96e9e0a96678`.
Staged/committed diff checks exit0; postcommit worktree clean. Evidence:
`task-5d-i4-commit.log`. No further source edits after checks/commit.
Ready for full independent2ba5d9b..1fe710b review; Task5d unaccepted.
