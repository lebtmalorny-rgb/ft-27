# Task5e1c1 implementation report

Status: implemented for independent BASE..HEAD review; NOT self-accepted.
BASE: `fb68b4649daec738b0373dcb435e03a02e07bfc7`.
Branch: `feature/lun-hotplug`; isolated existing clone:
`/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`.
Final source commit: recorded below after the local commit.

## Delivered boundary

Protected complete boot input capture, current-topology consumed-policy anchor,
fresh protected PVS intent binding, strict pure boot transition, and private pure
schema1 promotion comparison. There is no start/hard/soft reboot body, native
power action, actual terminal boot publisher, builder, firmware observer or
publication during preparation. c2/c3 and d/e remain mandatory actual consumers.
No child agents, dependency installs, network, adjacent-repository changes,
host/cloud/power/security action, deployment, push or merge were performed.

## Persistence and version contracts

* Expand migration `d8f6a4c1239e`, parent `c7e5f3b0128d`, adds nullable Text
  `instance_lun_topologies.boot_policy_anchor`; existing rows remain SQL NULL.
  Original migrations were not rewritten. The live model and migration match.
* `InstanceLunTopology` VERSION/MIN_VERSION **1.2**, fingerprint
  `b987d898d9a7514712d7a47337a68d86`. `_BootAnchorValue` validates assignment,
  deserialization and serialization (including nested mutation). Peer 1.1
  cannot silently lose this field.
* `InstanceDeviceMutation` VERSION/MIN_VERSION **1.14**, fingerprint
  `08d46db70100a38971996baafe77f57d`.
* Service **77**, compute RPC **6.12**. Actual local-stop RPC floor follows
  `local_power_contract.RPC_VERSION`, and DB publication barrier requires77.
  Snapshot v1 is refused; it is not reinterpreted as v2. The existing lifecycle
  request/flow remains version2 and the stop native profile remains unchanged.
* Protected `action_receipts.local_power.version=2`; new `boot_inputs.version=1`.
  Source/topology/current storage bindings/current desired policy/rows retain
  their separate purposes. Full boot inventory is not substituted for current
  connection/attachment/CI authority.
* New PVS boot producer emits request version2 and probes PVS contract2 through
  conductor/compute. Shares continue contract1; historical boot request1 is
  still decodable but is never fresh legacy consumption authority.
* `machine.boot` retains exactly its original five keys and version1:
  `version/os/devices/bindings/origin`. Layout schema1/2 meanings are unchanged.

Initialized anchor is exactly:

```text
{version:1,
 policy:null|{token_id,generation,request_hash},
 publication:{token_id,owner_generation,topology_revision,boot_sha256}}
```

UUIDs, positive integer references (bool rejected), exact key sets and lowercase
SHA256 strings are validated. SQL NULL means unknown consumption history;
initialized `policy:null` is distinct. c1 never initializes/moves either state.
Historical publication revision/digest are validated against the retained
publication, not required to equal every later current topology revision/boot.

### Exact future d/e publication grammar

The retained `InstanceDeviceMutation` row must identify the anchored token and
instance, kind `lifecycle_start`, `lifecycle_reboot_hard` or
`lifecycle_reboot_soft`, flow2, `status=succeeded`, non-null `closed_at`, matching
owner_generation, and intact canonical request hash. Its
`action_receipts.boot_publication` must be exactly:

```text
{version:1,
 policy:null|{token_id,generation,request_hash},
 owner_generation:positive_int,
 topology_revision:positive_int,
 boot_sha256:canonical_SHA256(boot),
 boot:<exact existing five-key supported boot descriptor>}
```

Its policy/reference/revision/digest must equal the anchor. Boot is validated
with the existing strict boot grammar. When policy is nonnull, the exact named
retained policy row must be succeeded/closed, match instance and reference,
have a valid request, intact sealed intent hash, confirmed/result-hash-checked
boot-order output and fixed PVS intent/result grammar. There is no generic
publisher or setter for this shape. d/e must derive it from actual confirmed
native outcome and atomically publish topology/power/terminal result under the
winning owner/revision; these fixture records do NOT prove such a writer exists.

## Capture and policy semantics

The existing instance-before-topology admission barrier captures authoritative
nondeleted BDM identities (`uuid,volume_id,attachment_id,device_name,device_type,
disk_bus,source_type,destination_type,image_id,snapshot_id,no_device,boot_index`),
NIC UUID/MAC/network, and actual instance image/kernel/ramdisk/root/architecture/
OS/VM/default-ephemeral/default-swap/config-drive/root-size/ephemeral-size fields
plus system metadata. Local image/blank/no_device/CDROM are included separately
from volume connection bindings. No native/filesystem/network lookup is added
to the transaction. `_locked` recaptures and compares the v2 before-image.

The resolver reads only the exact two anchor references (publication and optional
policy), in addition to the pre-existing latest desired policy lookup. Missing,
wrong-instance, malformed, nonterminal or mismatched referenced rows conflict.
`anchor_records` is a bounded projection: exact terminal identity, revision,
owner/admission generations, request hash, closed time; publication payload;
and policy intent/result hashes. It never recursively copies old local-power
before-images. Pending policy attachment replacement ignores only the historical
attachment_id when comparing stable selected identity; current storage authority
still comes from the independently captured current BDM/CI binding.

Root's consumed-detach clarification is implemented explicitly: if the latest
policy reference equals initialized anchor.policy, `current_binding=None` means
retained consumed history, not fabricated current devices. Removed historical
selected BDMs do not re-pend or reapply it. Full current inventory is still
checked. Distinct pending/new intent must resolve every selected identity and
refuses a missing/type-changed/duplicate disk or NIC.

Fresh PVS request2 seals `boot_context={version:1,topology:<semantic topology plus
revision>|null}`. The actual seal, apply and finish seams repeat the relevant
protected binding; preview reads acquire no topology-first lock. An old receipt
with the same order/clear is not upgraded to fresh intent. Legacy NULL with no
authoritative desired intent preserves qualified observed current boot and stays
NULL. Ambiguous historical intent refuses pure application until a fresh existing
PVS update. Fresh legacy intent must still match its captured topology context.

## Actual writers and retention

`semantic_topology`, attach's explicit plan projection and guard compare carry
the anchor. Generic topology update rejects a forged anchor and omission of an
initialized anchor. Its update map does not write the field. Existing partial
CAS/allocation/descriptor/device-mutation updates likewise leave it untouched.
Actual NIC attach/detach descriptor writers and actual LUN detach are exercised.
Adoption creation cannot install an anchor; existing anchor can be carried only
with exact saved schema2 boot continuity, and cannot be omitted or cleared.

The actual consumed-policy detach chain initially reached needs_reconciliation:
`release_allocation` removed boot only through preserved-device matches, but an
existing managed allocation promoted without descriptor padding may lack that
entry. Root explicitly approved the narrow correction: also release the exact
accepted boot association `{uuid:allocation.bdm_uuid,volume_id}`. No inferred
identity, descriptor padding, controller/address/anchor modification or adoption
is introduced. Pure red and subsequent real detach/capture/transition evidence
are retained. A new token selecting that removed BDM still refuses.

Concrete housekeeping inspection was limited to the retained journal models,
migrations, actual DB archive/purge selectors and journal write sites. The
retained tables have no instance FK/cascade, deleted columns or shadow tables;
ordinary archiving skips them when no shadow exists, and purge targets shadow
only. Actual archive/purge tests retain the exact referenced records. No new
journal housekeeping framework or broad purge functionality was added. Any later
housekeeping addition must preserve these exact current references.

## Pure interfaces and later consumers

`lun_boot.prepare_boot_overlay(snapshot_v2,current_boot,generated_default_boot,
frontend)` returns `BootTransition(current,desired,mode,policy_reference,
topology_binding,device_bindings)`. `frontend` is the later builder's complete
map of protected boot identities, each with exact device(type,id), frontend
identity, actual device category and full captured binding. Local implicit root,
ordinary volume, managed LUN, local image/CDROM and NIC are covered. no_device
rows remain captured but do not become frontends. BDM boot_index is used only to
identify the implicit-root case, never as evidence of current accepted boot.

Modes: preserve accepted current boot with no pending intent; replace gives
selected devices1..N and removes old OS/device orders; clear uses the one
ordinary generated default (including OS boot); consumed preserves current boot
even if defaults drift. New identical clear is a distinct token/generation.
Firmware/origin and unrelated addressing are not changed. The transition is
finite copied data, no callbacks, grants, state engine or terminal methods.

`_promote_schema1` compares captured source, desired descriptor, approved frontend
and two distinct qualified live/config read records with a common current
run/owner/revision binding. It compares complete supported machine, devices,
controllers, ports, addresses and boot associations against preserved source.
It returns only source plus schema2/boot; it never calls adopt or adds allocations.
The existing synthetic saved_frontend is used solely for comparison, never
returned as executable/live evidence. Actual observation provenance and terminal
CAS remain d/e's obligations. Schema1 UEFI is observed, not assumed BIOS.

c2 must supply a real single-assembly frontend/default map and copied/deferred
inputs; it must not use desired policy for ordinary startup restoration.
c3 must supply the real qualified same-host firmware observer/provider and
packaging. d/e must check winning authority, obtain actual post-native distinct
reads and publish terminal boot/anchor/power atomically. No placeholder production
start path was added to satisfy these pure tests.

## Validation and raw evidence

All runs used cached `.venv/bin/python` (Python3.11.15) and
`validation/run-unit.py`. Exact argv/env and raw output filenames are in
`task-5e1c1-evidence/initial-commands.jsonl` and `commands.jsonl`.
Initial commands redirected test output then ran tail, so original runner exit
codes were not separately captured; the raw unittest results remain intact.
Later commands explicitly record return codes. No run was repeated merely to
reconstruct evidence. `versions.log` records SQLAlchemy2.0.51,
oslo.versionedobjects3.6.0, oslo.db17.2.2, eventlet0.39.0, lxml5.3.1,
flake8 6.1.0, pycodestyle2.11.1 and pyflakes3.1.0.

Focused red/green details are in the checkpoint and every corresponding raw log.
This includes initial fixture mistakes (legacy BDM format/service row, inherited
fixture property, PolicyFixture name collision), corrected red reruns, OVO nested
serialization and malformed JSON, adoption continuity, schema1 comparison,
sealed policy corruption, exact seal binding, and root-approved detach correction.
The transition implementation was temporarily removed for corrected red3b after
the test-name fixture collision; red3b has10 actual missing-function failures,
then green3b10pass. Retained failed test outputs are not represented as green.

ONE affected cover: `cover-selection.txt` and `cover.log`:
**231 tests in33.412s =228pass +3errors**. It includes20 input/anchor tests,
19 transition/promotion/removal tests,30 local-power,65 actual-stop,60 pure topology,
1 boot-order,6 topology OVO,1 object hash,4 service,5 migration/model sync,
4 adoption,2 actual detach,1 NIC descriptor,7 PVS boot,4 existing startup and2
existing target controls. This is not the old264 run or whole Nova suite.

The three errors were the selected existing PVS tests calling first-LUN admission
without a compute Service row in their fixture, failing the existing
`lun_source_cleanup.publication_barrier`. Source inspection identifies the missing
fixture; no independent BASE rerun was done, so this is not a baseline-proven
failure claim. Added only the fixture Service row and reran the seven selected
PVS tests: **7pass in0.630s**, raw `pvs-fixture-correction.log`. The whole231 was
not repeated and must not be reported as a pristine231pass run.

Final checks after formatting only: **31 changed Python paths**, configured
`flake8 --select E,F,W` exit0 (project tox.ini ignores unchanged), in-memory
Python3.11 compile31paths exit0, `git diff --check` exit0. Raw final logs and exact
argv are retained; initial lint failures are retained as well. These checks do
not establish host/runtime readiness.

Known runner limits/warnings retained: macOS capability shim fails Linux syscalls
closed; unavailable vendor storage_client is import-only; NOVA_UNIT_SYNC_TPOOL=1
used for the selected fake-libvirt cover/writer runs, with no scheduling/async
proof; pbr/distutils, SQLAlchemy Inspector.from_engine, oslo_concurrency Eventlet
and legacy/redundant policy warnings remain visible. No dependencies were added.

## Compatibility and remaining gates

The floor bump prevents a peer that only understands v1 captured inputs or drops
the topology anchor from executing the new contract. Service76/compute6.11 are
accepted predecessors but cannot advertise this v2 snapshot. This does not broaden
stop's phases or authorize start. Existing managed-state selection when new-attach
flags are off remains in place; current cover includes those actual stop controls.
Ordinary unrelated-device concurrency/first-LUN exclusion is not widened by new
policy context checks; PVS boot remains its already-exclusive mutation kind.

Feature flags remain disabled by default. Required c2builder, c3 real firmware
provider, d/e actual local-power bodies/publication, remaining5e2–4/f/g/h,6/7 and
runtime qualification remain open. Prior accepted stop evidence is not deployment
proof. The known deletion-error/cleanup-hang regressions stay assigned5e4/final;
no waived test or passing claim for them is made here. No libvirt/QEMU/SAN/kernel/
Galera/HA, native concurrency, actual firmware access or installed-host acceptance.

Independent full `fb68b4649daec738b0373dcb435e03a02e07bfc7..FINAL_HEAD`
review is required before bounded c1 acceptance; full5e1c/feature remain open.

## Exact source manifest (31 paths)

```text
nova/compute/boot_policy.py
nova/compute/device_mutation_repository.py
nova/compute/device_mutation_wire.py
nova/compute/local_power_contract.py
nova/compute/lun_hotplug.py
nova/compute/manager.py
nova/compute/pvs_contract.py
nova/compute/pvs_mutation.py
nova/compute/rpcapi.py
nova/db/main/device_mutation.py
nova/db/main/local_power.py
nova/db/main/lun_adoption.py
nova/db/main/lun_hotplug.py
nova/db/main/migrations/versions/d8f6a4c1239e_add_boot_policy_anchor.py
nova/db/main/models.py
nova/db/main/pvs_mutation.py
nova/objects/device_mutation.py
nova/objects/lun_hotplug.py
nova/objects/service.py
nova/tests/unit/compute/test_lun_boot_inputs.py
nova/tests/unit/compute/test_lun_hotplug.py
nova/tests/unit/compute/test_lun_local_power.py
nova/tests/unit/compute/test_lun_stop.py
nova/tests/unit/compute/test_network_mutation.py
nova/tests/unit/compute/test_pvs_mutation.py
nova/tests/unit/db/main/test_lun_adoption.py
nova/tests/unit/db/main/test_migrations.py
nova/tests/unit/objects/test_objects.py
nova/tests/unit/virt/libvirt/test_boot_transition.py
nova/virt/libvirt/lun_boot.py
nova/virt/libvirt/lun_topology.py
```

Final source commit: `32301989bb10fecb2c4fd1bded2bc4c8d186c570`.
