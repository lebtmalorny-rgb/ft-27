# Task 5d — explicit legacy LUN adoption

Status: SOURCE RELEASE (2026-11-13). Task5c is independently source-scope accepted
through `686b8a4281557f9bbc688ac6223a2b4dcfa9f232`, after the full task review and
I1/I2/I3 correction reviews. This is the exact5d implementation base. The newly
dispatched5d author is sole source/test writer. This brief's completed design and
`task-5d-preparation.md` remain the preparation map; do not repeat their broad
audit or reopen the already approved public/identity design choices below.

Current accepted contracts: service73, compute RPC6.9, scheduler4.6,
InstanceDeviceMutation VERSION/MIN_VERSION1.10, fingerprint
1.10-d61dc6b30b166ba97d6c8f2774443d65. Consume the final I1/I2/I3 sections of
task-5c-report.md and task-5c-i3-review.md for exact current interfaces; old
preparation versions/line numbers are historical, not current contracts.

Actual pre-live frontend is completely validated before the first connection,
then built from protected bindings. Source startup and target preparation use
immutable per-BDM connector provenance and exact current Cinder/local identity.
Target receipts leave source BDM/CI/attachment unchanged. Regeneration intentv2
wraps unchanged native intentv1 under a real winning grant. Target connector
evidence is a canonical identity projection, not a raw Cinder connector payload
or attachment-creation authority.5e/f/g/h actual producers remain mandatory.

For adoption's needed local connector observations, use the accepted internal
LibvirtDriver.get_lun_connector -> storage_adapters.readonly_connector_properties
boundary, preserving fresh Cinder provenance comparison. It uses only selected
FC/iSCSI getters and exact read-command allowlisting. Do not call the generic
get_volume_connector/all-protocol collector during read-only preview/accept:
installed os-brick can otherwise create unrelated NVMe identity files. The old
preparation's no-connector-call wording forbids connection/setup effects; it does
not prohibit this qualified read-only identity observation. Never fabricate a
native scope for read-only adoption.

Use existing runner/cached dependencies for focused TDD and final affected checks;
NOVA_UNIT_SYNC_TPOOL=1 is only selected fake-libvirt fixtures, not native proof.
Keep short task-5d-work.md checkpoints. Write full task-5d-report.md with exact
commands/raw evidence, new schema/field/version/API/client contracts, complete
consumer and race matrix, downstream handoffs and qualification limits. Local
commits are authorized after self-review/checks; independent full task review
from this recorded base follows. No child agents, installs/dependency changes,
native/cloud/power/deployment/push/merge or default activation. Internal reports
remain ignored. The full feature is still incomplete until5e-h/6/7 are done.

## Binding outcome

Implement explicit administrator preview and acceptance of existing
`device_type=lun` BDMs before their first managed action. Read actual live and
persistent frontend inventories, unique protected Cinder attachment/BDM
bindings and whole-device FC/iSCSI identity. Publish the complete accepted
topology atomically under the same instance admission authority used by
ordinary mutation and LUN operations. Adoption must issue no domain, storage,
Cinder, Neutron or power mutation and must not rewrite guest addresses, aliases
or BDM mode to make unsupported evidence fit.

Sources of authority are `task-5-brief.md`, its legacy-adoption obligation,
`task-5-preparation.md` legacy/5d sections, and approved design paragraphs on
adopted controllers, explicit legacy acceptance and disabled-attach behavior.
Task4a/4b define the existing attachment/operation API and packaged client;
their temporary unadopted-LUN refusal must end only through safe adoption.

## Required behavior

1. Preview is read-only, administrator-authorized and instance/project scoped.
   It returns a safe review projection, a versioned canonical inventory digest,
   and `expected_revision` (`null` means topology absent; it is not revision0).
   The digest binds the complete relevant inventory and protected bindings;
   caller XML, connection data, host, WWID or a caller-computed topology never
   supplies writer authority. A preview is not a reservation or a completion.
2. Accept uses the unchanged digest, expected topology revision and one UUID
   `Idempotency-Key` (stable action key). Reauthorize exact replay before mutable
   checks; conflicting reuse is409. Acquire exclusive durable admission before
   recollecting authoritative inventory; compare it with preview and atomically
   commit topology plus terminal receipt. No database transaction spans reads
   from Cinder/libvirt/sysfs or RPC. Lost responses preserve action identity.
3. Accept all eligible legacy LUNs on the instance as one coherent inventory;
   include every existing controller occupant (ordinary/root/CD-ROM disks and
   other applicable devices) and complete machine/PCI/USB/NIC preserved state.
   Do not adopt a controller subset while leaving another legacy LUN on the
   same VM outside the accepted contract. Existing managed allocations must be
   unchanged; this also supports explicit adoption of remaining legacy LUNs
   when a managed topology already exists, if evidence matches completely.
4. Record the actual `virtio-scsi` controller index/model/PCI address and each
   existing SCSI tuple. Use the current topology/planner/restore implementation,
   with explicit adopted identity support; never call `plan()` as if adoption
   were a new disk allocation. Preserve all occupied slots, even for devices
   that are not LUN allocations. Do not add/replace/remove controllers.
5. Prove exactly one BDM and one current protected Cinder attachment for each
   accepted volume, consistent instance/project/volume/attachment/connection
   identity, attached/in-use state, nonencrypted/non-multiattach storage and
   complete authorized FC/iSCSI target/LUN map. Inspect the existing host path
   as a whole SCSI device or verified multipath device; never connect, rescan,
   repair or infer identity from an arbitrary path/string. Missing attachment
   ID or ambiguous/contradictory records fail before publication.
6. Accepting a root LUN, if otherwise eligible, only records its topology;
   root detach remains forbidden at every entry and execution boundary.
   `delete_on_termination=true`, incompatible frontend or unsupported binding
   is reported as ineligible, not silently corrected. Root/ordinary devices on
   an adopted controller retain their exact addresses.
7. Generated libvirt aliases cannot become durable authority or be replaced
   during acceptance. Extend existing adopted-device matching to use a unique
   stable frontend identity plus protected BDM/WWID association; retain real
   user aliases when present. Test live-only/generated aliases and alias
   differences separately from address/identity drift. Do not weaken managed
   device selectors globally. Exact representation needs controller approval.
8. Adoption-versus-volume/NIC, LUN, lifecycle, direct instance write/destroy,
   metadata and startup races must use the shared instance write barrier and
   owner/revision rules. Before a topology exists, the adoption reservation
   itself must be exclusive; current ordinary pre-topology semantics are
   insufficient. Protect ABA and stale-host/executor/late-RPC paths.
9. The first accepted non-root detach uses existing durable LUN dispatch,
   observation and cleanup phases. No adoption-specific detach core, no legacy
   detach fallback, no force/unverified cleanup. Unadopted or inconsistent LUN
   detach continues to fail before effects at every microversion.
10. Disabling new attach retains preview/accept needed for safe legacy handling,
    read/status, managed detach and accepted-topology restore. Adoption grants
    no new attach permission and does not consume a new device slot. Strict
    compute/conductor/RPC/OVO support remains necessary; mixed-version partial
    activation is prohibited.

## Bounded implementation surface after release

Extend existing public API routes/schema/policies and packaged client; compute
admission/RPC/manager read adapter; `InstanceDeviceMutation` admission/receipt
and conductor bridge; existing topology validation and pure adopted inventory
helpers; existing native identity/selectors; focused API/CLI/DB/OVO/driver tests.
Do not add another journal, generic recovery engine, attachment connector,
fencing mechanism or workflow DSL. Resolve the concrete surface and authority
decisions listed in preparation before implementing. Re-read accepted Task5a2s,
5b/5c and Task6 contracts at source release.

## Required acceptance tests

- Success: HTTP preview -> same-key accept -> DB terminal receipt -> safe
  status -> first existing new-path detach; full controller/root/CD-ROM/NIC
  inventory preserved; no native write during preview/accept; flag-off
  accept/detach/restore and compatible regenerated topology.
- Pure planner: existing occupied controller with sparse tuples; no free PCI
  slot needed to adopt; generated aliases do not require XML edits; unchanged
  managed allocations; multiple eligible legacy LUNs committed together.
- Negative: malformed/duplicate/missing addresses, controller or BDM;
  live/config drift; wrong UUID/machine; unsupported driver/frontend; duplicate
  attachment, stale binding, wrong WWID, partition, unrelated target path;
  no Cinder attachment ID; unsupported peer; root detach; changed digest,
  expected revision or same-key payload. Every failure proves no partial
  published topology and zero native writes.
- Real DB concurrency: separate sessions and paused peer reads prove both
  admission orders against ordinary disk/NIC and lifecycle paths, first LUN,
  duplicate/conflicting adoption keys, stale owner, ABA and concurrent finalize.
  Rollback/CAS loss cannot publish a partial topology or release another owner.
- Lost/late RPC and post-commit response loss: one receipt/topology revision,
  replay does not redispatch or detach, stale receiver cannot publish. Recovery
  of abandoned read-only adoption uses the reviewed narrow disposal interface.
- Serialization and security: real conductor/OVO JSON roundtrip with compute
  SQL disabled; old contract rejects; unauthorized/cross-scope requests do no
  native read; protected CI/XML/paths/WWID material excluded from API/errors/CLI.

Use meaningful RED/GREEN on the released source, existing runner and targeted
regressions. No tests were run during this preparation. Later local test results
must not be described as Linux/QEMU/SAN, firmware or operational HA qualification.

## Controller design resolution for source release

Use the proposed separate admin preview/accept/status route family and packaged
CLI adoption subcommands from the companion preparation. This local unreleased
feature extends PVS2.108; it does not allocate another upstream API number.
Keep existing attach/detach history schemas separate and extend documented
route discovery/strict Location validation deliberately. Acceptance is202 after
durable admission, with exact replay returning the same adoption identity.
Use an explicit exclusive lun_adopt kind on InstanceDeviceMutation, including
before topology exists; no empty topology merely to acquire a lock.

Adopted stable selectors (BDM/volume-bound target plus exact SCSI tuple, and
controller type/index/model/PCI) are accepted as the bounded representation.
Use an explicit topology schema revision for this additional identity rather
than reinterpreting schema1 aliases. Preserve schema1 reads and strict managed
ua-UUID selectors; optional user alias belongs only to explicitly adopted
identity, and generated runtime aliases are invocation observations only.
Update every concrete existing selector/restore/release consumer together. A
new schema on old OVO/receiver contracts must reject rather than lose identity.
Do not require a libvirt-generated alias to survive recreation or rewrite it
during acceptance. Pin exact serialized field names in the implementation's
contract tests before coding consumers.

Adoption is a read-only acceptance of an already connected eligible LUN; it
does not require available state or new device capacity. Keep the new-attach
flag independent. Require the qualified native/backend contract and configured
volume type eligibility before adding managed state; preview gives an explicit
ineligibility reason for a type outside that policy. No automatic config change
or exemption from protocol, whole-device, encryption/multiattach and protected
binding checks. Existing completed managed detach/restore must continue after
the operator later changes the new-admission allowlist.

The preview digest may bind the pre-admission generation, but acceptance's own
barrier increments must not make the digest unmatchable. Retain the exact
pre-admission snapshot under the atomic begin transaction and distinguish it
from current execution revisions; do not guess a generation after arbitrary
claim/local-write calls or waive unrelated ABA. No native transaction spans
external observations. Read-only adoption abandonment can be revoked through
its narrow current-owner publication barrier without pretending to settle an
unrelated mutating helper. Task6/public disposition remains a required consumer.

These choices are implementation design within the approved feature; no new
user permission question or source release is implied.

Dependency clarification: Task6 is a later consumer, not an already implemented
public adoption-recovery contract.5d owns the narrow read-only adoption disposal /
publication barrier needed by its acceptance tests; reuse existing reviewed
owner/revision/action-receipt mechanisms and state exact Task6 HTTP/client handoff.
Do not wait for nonexistent Task6 code or infer authority to settle a mutating
native helper. Completed5b Service publication ordering must be preserved where
an adoption consumer actually joins local-volume mutation authority; read-only
inventory itself must not manufacture connection or cleanup permission.
