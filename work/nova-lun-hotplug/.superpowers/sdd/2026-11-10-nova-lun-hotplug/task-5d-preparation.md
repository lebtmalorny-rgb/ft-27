# Task 5d preparation — legacy acceptance seams and decisions

Status: PREPARATION ONLY, 2026-11-12. Binding brief read first. Accepted reference
HEAD is `e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6`. The workspace has concurrent
Task5a2s source edits; changed integration modules were inspected with
`git show HEAD:path` for this baseline. Those edits are neither reviewed here
nor treated as release authority. Only this file and `task-5d-brief.md` are
written, both ignored. No source/test/dependency/index/HEAD edits, test suites,
native/cloud/power calls, commits or children were performed.

This is a focused map of adoption seams, not another audit of the hotplug core.
Task4a report describes the implemented API; Task4b report describes the
packaged client. Earlier `task-4-report.md` is preparation and is superseded
where their final implemented contracts differ. The approved design requires
actual legacy topology acceptance without address changes and does not define
the exact adoption route, object action or alias representation.

## Concrete existing seams

References below are relative to this Nova checkout; symbols are authoritative
anchors because the sole writer can move line numbers.

| Seam | Actual baseline contract and adoption consequence |
| --- | --- |
| `nova/api/openstack/compute/routes.py:827`, `volume_hotplug.py`, `views/lun_hotplug.py` | Existing resource is GET `/servers/{server_id}/os-volume_hotplug_operations/{operation_id}` at2.108; safe projection is attach/detach history. No adoption route exists. Reuse routing/error/view patterns, not protected journal serialization. |
| `nova/api/openstack/compute/volumes.py:720`, `nova/compute/lun_hotplug_api.py:detach` | Every-version DELETE selects durable managed routing; unadopted LUN raises conflict before legacy Cinder/compute effects. Root BDM is refused. New adoption must establish the managed allocation consumed by this path; it must not remove refusal or make DELETE implicitly accept. |
| `nova/policies/volume_hotplug.py:list_rules` | SHOW is project-reader/admin; SHOW_DELETED is admin. Neither authorizes native adoption inventory or acceptance. Add distinct admin preview/accept/status rules and policy tests; no reuse of show_deleted or tenant SHOW as authority. |
| `tools/lun-hotplug-client/nova_lun_hotplug/{cli,client}.py` | Current commands are add/remove/operation show, require exactly2.108, preserve one UUID key, whitelist status and follow only validated same-origin resources. `Client.show` accepts only attach/detach. Extend intentionally for adoption; do not inject a third kind into current operation responses accidentally. |
| `nova/compute/lun_hotplug_api.py:_admit` | Reads in-use/ownership metadata for detach, source preflight and journal admit; attach additionally requires new-attach flag, type allowlist, available/unattached volume and capacity. Adoption is not attach: already attached volume and no new slot. Reuse binding predicates where applicable, not this method wholesale. |
| `nova/objects/lun_hotplug.py` | Topology1.0 exposes only get_by_instance_uuid; Operation1.1 exposes attach/detach admission and guarded writes. No unguarded topology create/save or adoption method exists. `nova/compute/lun_hotplug_repository.py` is the established detached OVO/conductor facade; no compute SQL fallback. |
| `nova/db/main/lun_hotplug.py:admit`, `_validate_topology` | Admit accepts only attach/detach and creates empty topology under instance barrier/task CAS. Validator requires nonempty aliases for controllers/allocations and a boolean controller `managed`; `managed=False` can distinguish adopted controller but is not a complete adoption implementation. No atomic acceptance writer exists. |
| `nova/db/main/device_mutation.py:instance_barrier` | Real conditional increment of `Instance.device_admission_generation`, fresh scoped instance read, rollback on SQLite BUSY/SNAPSHOT/CAS loss. Lock order is instance, topology, mutation. This is the required serialization primitive; no new lock table. |
| Same module `begin`, `_guard_instance_owner`, `_locked`, `finish` | Ordinary pre-topology tokens can coexist and lifecycle changes invalidate them; topology-present tokens and lifecycle_stop are exclusive. Adoption must be an explicitly exclusive pre-topology kind too. `begin` checks host/task/project and recorded generation; `_locked` checks current owner/revision/state. Current finish does not publish adoption topology. |
| `nova/compute/device_mutation_contract.py:FLOWS`, `nova/objects/device_mutation.py` | Accepted HEAD supports volume_attach and lifecycle_stop flows; InstanceDeviceMutation1.1 has begin/get/list_open, handoff/claim, narrow seal/dispatch/confirm/local-write/revoke/finish actions. Adoption is absent. Add one narrow flow/actions to this authority after review rather than encode a fake volume attach or invent a second core. |
| `nova/virt/libvirt/lun_topology.py:_snapshot`, `_same_devices`, `_same_ports`, `restore_xml`, `apply_config` | Existing canonical machine and full preserved frontend inventory, occupancy/collision rules and regeneration. `_snapshot` ignores generated aliases and preserves user aliases. Reuse/extract these pure predicates. Adoption selects actual existing tuples; `plan()` currently allocates a new LUN and creates a dedicated controller when none is in saved controllers. It is not an adoption planner. |
| `nova/virt/libvirt/lun_hotplug.py:NativeAdapter._guest`, `_ready_snapshots` | Read existing running persistent domain, UUID/canonical machine/full live/config consistency and host machine support. No write needed. `_ready_snapshots` additionally expects existing allocations/controller aliases; an adoption inventory entry must build the proposed topology before validating its adopted identities. |
| Same module `_descriptor`, `_managed_device`, `detach_preflight` | Current strict selectors require a `ua-<uuid>` alias and exact one matching device in each scope. Legacy generated/absent aliases cannot pass by simply setting controller managed=False. This is a real integration gap, not evidence that all legacy LUNs are unsupported forever. |
| Same module `connection_identity`, `observe_connected`; `nova/privsep/lun_hotplug.py:inspect_device`, `observe_connection`, `inspect_backing` | Existing read-only FC/iSCSI target/LUN normalization, whole-device/DM-multipath identity and inventory. Reuse protected BDM CI plus authoritative attachment metadata; no connector call. `_independent_backing`/detach-layout checks prevent accepting a LUN whose safe subsequent detach cannot exclude other backing users. |
| `nova/compute/lun_hotplug.py:attachment_record`, `bdm_binding`, `_Invocation.detach` | Existing normalization rejects conflicting Cinder metadata copies; detach binds BDM/attachment/current CI, exact unique attachment, saved WWID and full topology. Factor shared predicates narrowly; do not instantiate a fake attach executor or fabricate completed attach phases. |
| `nova/volume/cinder.py:get_lun_volume`, `attachment_get`, `attachment_get_all` | Read-only translated volume metadata and show/list of attachment3.44 records. List plus exact show are both required; volume attachments alone miss reserved/attaching references. No attachment creation/update/complete/delete belongs in adoption. |
| `nova/virt/driver.py:get_lun_hotplug_adapter`, `nova/compute/rpcapi.py:preflight_lun_hotplug` | Unsupported drivers fail closed; existing RPC6.6 has strict source preflight/execution but no adoption reader. Add an explicit versioned read/execute-adoption contract; do not silently drop owner/digest fields to old peers. Current preflight includes attach flags/capacity, which do not authorize adoption. |

## Minimal proposed public contract — review before source release

Keep existing attachment endpoints and attach/detach operation representation
unchanged. Suggested separate admin surface under the server:

```text
GET  /servers/{server_id}/os-volume_lun_adoptions/preview
POST /servers/{server_id}/os-volume_lun_adoptions
GET  /servers/{server_id}/os-volume_lun_adoptions/{adoption_id}
```

Preview is instance-wide to avoid partial activation of legacy LUNs. No volume
selection flag or caller topology/XML input. Return200 with a versioned safe
projection, for example:

```json
{"lunAdoptionPreview": {
  "version": 1,
  "inventory_digest": "sha256:<64 lowercase hex digits>",
  "expected_revision": null,
  "volumes": [{"volume_id": "<uuid>", "root": false,
               "controller": 0, "bus": 0, "target": 0, "unit": 1}],
  "controllers": [{"index": 0, "model": "virtio-scsi",
                   "occupant_count": 3}],
  "eligible": true, "reason_codes": []
}}
```

For an ineligible complete inventory, safe fixed reasons may be shown, but no
accept-capable digest should be returned unless the complete candidate is
valid. Native/DB/Cinder read failure is503/explicit unavailable, never an empty
eligible inventory. Full internal XML, paths, connector credentials, attachment
CI and raw exceptions are not exposed. The controller can choose to show safe
frontend addresses for all occupants; that is a review projection, not a
caller-editable plan.

Accept sends `Idempotency-Key: <UUID>` plus exactly:

```json
{"lunAdoption": {"version": 1,
                 "inventory_digest": "sha256:<digest>",
                 "expected_revision": null}}
```

`null` asserts no topology row; integer0 asserts an existing row at revision0.
Reject booleans, negative revisions, unknown fields and malformed digest/key.
Use stablekey as the existing mutation token/action identity, scoped to exact
instance/project/kind/canonical request; another scope's token does not reveal
its data. Stablekey is not a secret or authorization credential.

Recommended asynchronous acceptance uses202 only after durable admission,
with normalized key, adoption ID and same-origin Location to the new status
resource. Status projection is explicitly adoption status/reason/result
topology revision and safe identifiers; no native-effect success is implied by
202. A committed terminal receipt returns the same adoption identity/result
on exact replay, even if a later valid detach has changed current topology.
Same-key changed digest/revision or cross-scope reuse is conflict. Do not
redispatch on API replay. Lost initial dispatch remains pending for the narrow
admin disposition contract; a status read never invokes inventory/recovery.

CLI proposal:

```text
nova-lun-hotplug adoption preview SERVER_UUID
nova-lun-hotplug adoption accept SERVER_UUID --inventory-digest DIGEST \
    --expected-revision absent|INTEGER --idempotency-key UUID [--wait]
nova-lun-hotplug adoption show SERVER_UUID ADOPTION_UUID [--wait]
```

Accept may generate/print a key once if absent, matching existing CLI behavior;
explicit key is required for manual retry after an unknown transport outcome.
Preview must not auto-accept, and accept must not silently refresh a stale
digest. Reuse Keystone transport/retry/Location validation and exit behavior;
add a distinct whitelisted adoption parser. Preserve2.108 behavior. Decide with
Task4 whether this unreleased fork extends2.108 or uses the next microversion;
until decided, no hardcoded new version or claim of published API compatibility.

## Canonical inventory and protected evidence

The digest covers schema/canonicalization version, instance and project,
admitted host/node and relevant admission generation, expected topology
presence/revision/content, machine/PCI/USB/frontend descriptors and complete
controller occupancy. It includes each legacy volume/BDM/attachment association,
protected relevant BDM metadata and CI hash, normalized Cinder volume/attachment
state, authorized FC/iSCSI target/LUN mapping, normalized whole-device WWID and
the mapping of live/config source identity to that WWID. Use server canonical
JSON and domain-separated SHA256, never hash only selected LUN XML. If raw CI
contains secrets, hash the protected binding internally and expose only the
aggregate digest. No raw source path or credentials in durable topology.

Exclude volatile counters, guest runtime tap names and generated aliases from
semantic equality. Preserve user aliases and address semantics (including PCI
multifunction and root-port/USB descriptors). Normalize ordering and numeric
formats; a textual XML difference alone is not drift. A changed protected
binding/path may deliberately invalidate the preview and require another one,
even if later whole-WWID checks permit the path at restore. Digest is stale
review protection, not authentication or a Cinder/native transaction lock.

Acceptance re-reads the current owning instance and all BDMs; requires exactly
one matching BDM per volume and unique frontend-to-BDM association in both
scopes. It reads get_lun_volume, attachment_get_all and exact attachment_get;
requires one current attached record, one in-use volume reference, exact
project/instance/volume/attachment match, encrypted=False, multiattach=False,
supported protocol and complete current connection authorization. Missing or
contradictory IDs, wrong owner, duplicate reservations or partial attachment
state cannot be repaired by adoption. Retain `delete_on_termination=false`;
do not rewrite a legacy true flag as a side effect of acceptance.

Inspect all actual LUN sources against that authorization and require matching
whole-device WWID in live/config. For block-backed other disks/root/CD-ROM,
reuse independent-backing inspection to reject shared underlying adopted WWID.
A partition, unverified DM target, file/qcow2 LUN source, unexplained path,
wrong target/LUN, missing source or unknown backing remains ineligible. Never
take the first available WWID or treat a matching serial alone as proof.

Current running-domain helper supports ACTIVE/running persistent instances.
The first bounded contract should advertise that requirement explicitly;
stopped/shutoff adoption needs a separate inactive-only evidence contract and
must not be implemented by powering on the guest. Root LUNs may be inventoried
and accepted when all constraints hold, but remain nondetachable. Ordinary
root disks sharing a controller must be preserved regardless of allocation.

## Adopted alias representation — focused required extension

At the baseline, `_snapshot` drops generated aliases while `_descriptor` and
`_managed_device` demand `ua-UUID`; `apply_config` identifies disks by allocation
alias and `release_allocation` removes a preserved descriptor by alias. Merely
writing an adopted controller and a generated alias breaks readiness, restore
or detach. Inventing a user alias would require a prohibited XML mutation.

Recommended design: extend the existing topology schema/selectors with an
explicit adopted frontend identity (disk target plus exact SCSI tuple; controller
type/index/model/PCI), with optional preserved user alias. Bind a disk selector
to BDM/volume and verified WWID before any detach. Generated aliases can be
captured in protected per-scope snapshots for that invocation's native XML,
but never serve as cross-reboot identity. A unique full match is mandatory;
ambiguous, reused or changed tuple/target/binding fails. Managed-created
`ua-UUID` selectors retain their strict existing rules.

Apply the same representation to readiness, plan occupancy checks, restore,
apply_config, detach-preflight/observation and release_allocation. Regeneration
must find the BDM-bound disk and preserve actual existing tuple without
requiring an adopted generated alias to survive. Retain whole-machine preserved
descriptors; only the confirmed departed disk descriptor is removed on detach.
Do not make every device on an adopted controller a managed LUN allocation.
Schema/OVO version strategy and alias compatibility are controller decisions,
not permission to loosen all existing topology checks.

## Atomic admission and publication call shapes

Names below are proposed narrow methods on the existing repository/OVO
authority; they do not exist at the accepted HEAD:

```python
preview_legacy_luns(context, instance) -> safe_preview
# Owning compute internally returns protected normalized evidence;
# API emits only a whitelisted projection.

begin_lun_adoption(context, stable_key, *, instance_uuid, project_id,
                   admitted_host, inventory_digest, expected_revision,
                   initial_owner) -> (mutation_snapshot, replay)

inspect_legacy_luns(context, instance, *, token_id, expected_token_revision,
                    owner) -> protected_candidate

commit_lun_adoption(context, token_id, *, expected_token_revision, owner,
                   inventory_digest, expected_topology_revision,
                   candidate) -> (terminal_receipt, topology_snapshot)
```

Use `expected_token_revision` and `expected_topology_revision` distinctly;
public `expected_revision` means only the latter. OVO methods must transport
exact owner role/id/generation/host and protected evidence, with compute SQL
disabled. The commit loads the stored exact request and validates candidate
against it; caller candidate/owner data is not an unrestricted write map.

1. Authorize live owning instance and admin policy. Look up exact durable
   replay before new mutable checks. Preview itself obtains no reservation
   and can race; acceptance always repeats it.
2. Begin uses the common instance write barrier, current host/project/task/vm
   predicates, topology lock and all open mutation records. Reject any pending
   or unknown ordinary/LUN/lifecycle owner. Add an explicit `lun_adopt` kind
   exclusive even with no topology, and make ordinary begin and protected
   lifecycle writes recognize that kind. Do not create an empty topology merely
   to obtain exclusion: that would activate managed behavior before acceptance.
3. Receiver claims via existing owner handoff/CAS and host-shared instance
   exclusion, then performs only native/Cinder reads outside DB transactions.
   Late RPC, wrong host/executor or stale generation cannot publish. Required
   task-state/manager lifecycle wiring belongs to5a/5b; a DB guard alone does
   not protect earlier lifecycle side effects.
4. Re-read complete evidence under reservation, compare canonical digest and
   preview revision, and revalidate owner after blocking reads. The instance
   barrier's own admission-generation increment must not make every digest
   stale: store/bind the preview generation and the admitted generation
   separately, recognizing only this invocation's expected increment. Any
   unrelated generation change/ABA must reject or force a fresh preview.
5. Commit locks instance then topology then token, checks the stored request,
   exact owner/revisions/current BDM bindings, candidate schema/identity and
   expected absence or revision. Publish all controllers/allocations/machine/
   descriptors and the terminal receipt in one transaction; close only this
   token. Preserve existing managed allocations. No observer can see accepted
   topology with the acceptance token still releasable by a stale owner, or a
   successful receipt without its topology. Retry reads receipt; no second
   topology revision increment.
6. Definitive validation refusal before publication closes only the current
   read-only adoption attempt with a safe rejection receipt. If local commit
   response is lost, query the durable receipt; never assume failed commit and
   create another key. Read-only worker abandonment can use narrowly proven
   revocation: atomic revocation prevents late publish, and adoption has no
   native mutating dispatch to settle. This must be distinguished from an
   unrelated interrupted ordinary Cinder request, whose guard cannot be cleared
   by adoption. Task6 owns the reviewed non-SQL disposal integration.

The reservation serializes Nova writers, not external Cinder administrators or
out-of-band libvirt edits. Repeated/final authoritative reads reduce snapshot
drift but cannot constitute cross-service linearizability. Record this limit;
first detach and subsequent restore must perform their existing fresh binding
and WWID checks. No runtime qualification or universal exclusion of untracked
writers is claimed. Upgrade drain/settlement and all-writer activation contracts
from Task5 remain prerequisites.

## Tests to implement after release

Use existing module conventions and runner; candidate additions belong beside
`nova.tests.unit.api.openstack.compute.test_lun_hotplug`, policy tests,
`nova.tests.unit.db.main.test_device_mutation` / `test_lun_hotplug`,
`nova.tests.unit.objects.test_device_mutation` / `test_lun_hotplug`,
`nova.tests.unit.compute.test_lun_hotplug_conductor`,
`nova.tests.unit.virt.libvirt.test_lun_topology` / `test_lun_hotplug`, and packaged
client transport-double tests. Verify actual module names on source release.

| Case | Observable assertions, not helper-mock-only coverage |
| --- | --- |
| End-to-end acceptance | Real HTTP/controller policy + conductor JSON/OVO + real cell DB + stateful read-only peers. Preview no writes; accept creates one terminal receipt and exact complete topology; volume/BDM unchanged; all Cinder/native mutation counters zero. |
| Existing controller occupancy | Legacy LUN plus root, ordinary disk and CD-ROM on one virtio-scsi controller; sparse units and nonzero target/bus. Preserve every tuple and PCI address, no new controller. Later new attach avoids every occupied slot. |
| Alias behavior | No alias/inactive absent generated alias/live generated alias differences succeed when stable binding is unique; explicit user alias drift, duplicate identities or ambiguity fail. Restore and first detach must work for accepted generated-alias fixtures. |
| Machine/inventory | i440fx/q35, PCI multifunction, root ports and USB companion groups, missing addresses, duplicate SCSI/PCI tuples, different live/config controller/ordinary NIC/disk, malformed XML and unknown frontend extensions. Rejection has no partial DB topology. |
| Identity | Both FC and iSCSI, whole path and multipath fixtures; two LUNs with same/unrelated WWID, partitions, unauthorized target/LUN, contradictory CI, duplicate attachment refs, stale attachment ID, wrong project/instance, incomplete show/list and transient read failure. No connector/rescan/attachment mutation. |
| Full instance scope | Multiple legacy LUNs, one ineligible member, existing managed allocation plus legacy member. All-or-nothing commit; no partial adoption and no changes to prior managed binding. |
| Root/retention/flag | Accepted root remains forbidden to detach by API/compute/executor even with admin; true delete-on-termination remains ineligible. Flag-off new attach denied, adoption/read and non-root detach/restore remain functional without capacity reservation. |
| Real DB ordering | Separate sessions: pause ordinary disk/NIC reservation after admission then adopt; reverse pause adoption reader then ordinary/LUN/lifecycle begin. Losing operation makes zero external writes. No held DB transaction at peer reads. |
| Lifecycle/backstops | Adoption pending before topology: task-state save, force-delete/direct destroy, protected metadata, startup and host/node move cannot bypass owner. Observation-only writes remain possible. Include host/task ABA and stale instance object. |
| Duplicate/revision races | Same key equal requests, same key changed digest, distinct keys same preview, absent-vs-existing revision0, topology revision change and concurrent terminal commit. Exactly one publication, owner-specific release and no resurrection. |
| Lost response/revocation | Commit then drop response; query/replay returns same terminal result with no second inventory/commit. Drop initial RPC; status remains pending. Revoke read-only attempt then release delayed worker: commit refused. Unrelated UNKNOWN token stays blocking. |
| First detach | Adopt then normal Task4 DELETE through existing executor; no legacy detach; root/siblings preserved; retained empty controller; detach replay survives BDM removal. Unknown native detach outcome retains existing guard/receipt semantics. |
| Wire/security | Old OVO/RPC/service rejects, no missing-field downgrade or direct SQL; admin policy before native reads; project/server/key scoping; statuses/errors/CLI contain no protected topology/CI/XML/source path/secrets. |

No new test runs are claimed here. The existing `test_auto_alias_live_only_is_ignored`
and occupancy/restore tests prove only pure-helper behavior in their existing
fixtures; they do not prove accepted legacy detach works. Future source-level
positive tests must exercise the new public-to-durable-to-existing-detach path.

## Missing cross-task authority and release decisions

1. **Controller + Task4:** approve concrete route, admin policies,202/status
   resource, microversion and CLI spelling. The proposed shapes are reviewable,
   not implemented APIs. Keep attach/detach operation kinds stable.
2. **Controller + Task5a/5b:** approve narrow exclusive `lun_adopt` admission and
   atomic publish/receipt methods in the existing mutation authority; reserve
   pre-topology lifecycle exclusion and expected-generation semantics. Current
   ordinary pre-topology invalidation is insufficient for adoption. Reuse the
   reviewed final5a2s contracts; do not edit them concurrently.
3. **Controller + Task2/5c:** approve adopted stable frontend identity/schema
   and all selector/restore consumers, including generated-alias legacy LUNs.
   Preserve managed strictness. Use5c's factored authoritative binding/WWID
   predicates when released, rather than maintaining a second validator.
4. **Task5b/5e:** provide all-writer lifecycle/startup exclusion and actual
   flag-off topology regeneration integration.5d can test its contract and
   existing restore helpers, but must not claim those later lifecycle paths
   complete from adoption alone.
5. **Task6:** agree read-only adoption cancellation/status through existing
   token/owner revocation and receipt machinery. No new generic force-clear,
   timeout expiry, native request settlement or power/fencing machinery.
6. **Eligibility choices:** proposed ACTIVE/running initial scope, all legacy
   LUNs atomically, root accepted but nondetachable, no repair of DoT=true and
   flag-off adoption. Confirm allowlist treatment separately: new-attach flag
   and capacity must not gate adoption; whether current type allowlist is an
   adoption eligibility constraint must not accidentally strand existing
   otherwise valid LUNs after an operator changes that list. Existing detach
   does not require type allowlist membership.

Preparation is complete once these two ignored documents are reviewable.
Implementation, tests, operational qualification and source release remain
separate work; no native or cloud acceptance is asserted.
