# Task5d I2/I3 correction — boot release and ordinary boot BDMs

Source RELEASE to existing sole author lun_adoption_executor from exact
4a84762d9a5df8c4991f04786edd46fe9ae3e779. Full5d BASE remains686b8a4.
Read complete task-5d-i1-review.md first. Root read full report: original I1
closed in source, two Important I2/I3 remain, no Critical. Same reviewer idle.
This is a bounded correction to adopted boot consumers, not a new lifecycle
engine or release of5e. Original/fix briefs and global invariants still apply.

## I2 — exact atomic normal-detach boot release

Reviewer sole actual changed-fixture HTTPadopt→normaldetach probe with nonroot
LUN native bootorder2 returned needs_reconciliation, not succeeded. Pure
release_allocation removes machine.boot device/BDM association, but DB
write_detach allocation_release requires unchanged machine and persists only
allocations/preserved_devices. Fix the existing authoritative transition and
persistence together, derived from the sealed original allocation/topology.

Permit exactly removal of this disk's boot entry/association and preserve every
other boot/firmware/origin field, controller/address and device association.
Persist the resulting permitted machine state atomically with allocation release
and receipt/CAS. Do not trust caller-provided after topology, allow arbitrary
machine replacement, relax owner/revision, reconstruct bindings from already
removed live BDM, or add/replay native phases. Schema1/no-boot behavior remains.

Actual HTTP/local+conductor normal detach positive must include remaining ordered
devices and verify stored topology plus succeeded receipt. Add a negative sealed
unrelated-boot/firmware edit against actual DB transition, demonstrating retained
CAS/rollback. Root-LUN detach remains forbidden. Preserve previously accepted
OS boot/UEFI/no-public-path contracts and same-origin/future producer boundaries.

## I3 — coherent local/image-root boot association

capture currently creates {uuid,volume_id:None} for matching nonvolume BDMs,
while validate requires UUID volume_id. Define a single supported representation
across capture, publication/validation, check_bindings, synthetic frontend and
actual regeneration. Preserve ordinary local/image-root per-device boot support;
keep volume-backed UUID association strict, ambiguous/rebound devices refused.
If retaining nullable volume_id, bind/validate actual source/destination semantics;
if using frontend-only identity for qualified nonvolume category, do not confuse
malformed volume-backed BDM with legitimate local storage merely because ID is
missing. Existing protected snapshot remains authoritative, not caller data.

Add actual preview→publication→OVO/restore positive for local/image-root ordered
boot with eligible legacy LUN, and ambiguous/rebound association negatives. Avoid
passing only a synthetic descriptor or bypassing real DB publication checks.

## M2 / retained warnings

Minor M2 is bounded and directly related: descriptor canonicalizes supported
file-NVRAM type=file and timeout spellings, while native OS hash remains raw.
Align semantic hashing for these supported forms with positive equivalent and
changed-value controls, retaining schema1/unsupported-form semantics; if a
concrete compatibility obstacle prevents correction, document it explicitly for
root disposition rather than silently discarding the finding. M1 dependency/
policy warnings remain classified; no dependency/install/suppression changes.

## Verification and handoff

Focused true RED→GREEN on actual failed consumers, then one affected correction
selection. Likely modules: compute/test_lun_adoption, db/main/test_lun_hotplug,
libvirt/test_lun_topology,test_lun_hotplug; relevant DB/OVO/actualbuilder selectors
only as changed contract needs. Existing runner/cached dependencies; sync-tpool
only fake libvirt. No whole prior146/276/159 blanket rerun without new concern.
No native/cloud/power, dependencies, child agents, push/merge or activation.

Append full I2/I3/M2 correction report to task-5d-report.md, including exact schema
and consumer changes, commands/raw results/warnings/failed attempts, changed-file
manifest, self-review and unchanged downstream obligations. Keep work checkpoint.
Changed-path style/compile/full+fixdiff, local commit authorized. Same independent
reviewer reads full correction from4a84762 only after root checks report/proof.
No5dacceptance/5erelease until findings and cross-task dispositions are closed.

## I3 complete BDM observation clarification

Author identified that startup/target connection request.bindings intentionally
contains only source_type=volume BDMs. Preserve that connection list. A bounded
existing BlockDeviceMappingList OVO read for complete boot associations at actual
builder/source validation and target preflight is permitted, under the already
resolved authoritative source-cell context, exact instance and existing owner/
revision/generation guards. Fresh current data cannot waive saved association,
replace immutable source evidence or supply target authority. Target must not
read a target-local cell or caller-substituted instance. Check associations before
connection/config use; retain the existing guarded progression/revalidation.
No compute SQL or transaction over native/peer IO. Include a real conductor
SQL-disabled control and report exact seams/guards, rather than inventing new
connection phases or treating frontend-only data as volume authority.

## Concrete conductor proposal serialization correction — source release

The new actual SQL-disabled target consumer proof exposed an existing5c transport
seam: NovaObjectSerializer recursively reconstructs embedded target_request
Flavor/ImageMeta primitives to objects. require_request/receive compare those
against proposal(spec) primitives; TargetSession reconstructs primitives; DB
startup.target_request also requires dict primitives at ingress. Root verified
these exact named paths and author captured actual failed target-source5.log.

Root authorizes this bounded shared-consumer correction in the same batch:
canonicalize the exact fixed target proposal at actual ingress and returned
record consumers, preserving immutable exact proposal equality, expected object
types/versions and owner/source-cell/current-revision checks. No arbitrary
obj_to_primitive/values bypass, new workflow or effect authority. Real conductor
SQL-disabled reference→require/receive plus relevant TargetSession reconstruction
must reach the complete-BDM read, with changed proposal/wrong object type refused
before effects. Do not hide serialization using mocked source records. Record
exact changes/tests and necessary integration reason in correction report.

## Concrete serving-cell transport correction — source release

After proposal normalization, actual conductor TargetSession proof reached a
second existing transport gap: RequestContext RPC serialization drops local
cell_uuid/db/mq bindings, while DB lun_target.delegate/claim require that marker.
Root verified these methods, RequestContext and conductor/rpc routing source;
author preserves exact target-complete2.log. No fake marker/guard bypass allowed.

Root authorizes a bounded trusted serving-cell check: authoritative Instance/
Host/Cell mappings plus actual selected serving DB binding, and existing target
ComputeNode/Service/root-provider and source owner/revision checks. Do not trust
or serialize a caller cell UUID, change global RequestContext serialization,
add a new cell-identity table/platform, or silently fall back when proof is absent.
Resolve/check API mapping outside the held cell writer transaction; ensure actual
writer binding still matches before mutation. Keep URLs/credentials internal,
never logs/errors/receipts. Exact configured/resolved DB identity may refuse
unqualified aliases; document the compatibility boundary. Real conductor with
lost marker must pass in the qualified configuration; wrong serving DB/source/
host cell must refuse. Existing source/target qualification already depends on
API mappings; record that operational dependency rather than hiding it.
If this cannot be implemented with the existing DB/context boundary, present the
exact helper/boundary limitation to root before expanding scope. No new user
mechanism question or broad redesign authorized.
