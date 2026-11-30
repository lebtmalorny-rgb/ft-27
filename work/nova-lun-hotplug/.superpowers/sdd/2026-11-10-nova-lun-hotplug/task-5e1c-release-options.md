# Task 5e1c release options after root disposition

Preparation only. Original `task-5e1c-boundary-preparation.md` is unchanged.
Read-only Nova evidence remains pinned to accepted
`294ff14ec84b56dedd286ebf203aaf5d45b34603`; concurrent 5e1b work was not inspected.
No source/test/index/HEAD edits, tests, native/cloud/power actions or children.

Root decisions consumed here: use a fixed versioned **current-topology**
policy-reference anchor, not searches/chains through arbitrary old receipts;
keep the exact `machine.boot` grammar; promote schema1 only at successful actual
lifecycle finish with qualified post-native live/config evidence and unchanged
addresses. The stopped-UEFI resource producer remains a deployment decision.

## 1. Minimal topology anchor and actual repository seams

Propose one nullable Text column, `boot_policy_anchor`, on
`instance_lun_topologies`, serialized as exact versioned JSON. Do not place it
in `machine.boot`, alter the meaning of layout schema1/schema2, or add a new
policy-generation counter. Its null value explicitly means legacy-uninitialized.

Minimal initialized representation:

```text
{
  version: 1,
  policy: null | {token_id, generation, request_hash},
  publication: {token_id, owner_generation, topology_revision, boot_sha256}
}
```

`policy` identifies the actual succeeded `boot_order_replace` receipt consumed
at the terminal lifecycle publication. Its requested order, including empty
order, is available from that retained immutable receipt. `policy:null` is
known absence established for a new qualified baseline, never an interpretation
of a legacy null column. `publication` identifies the actual terminal local
lifecycle receipt which installed/confirmed this applied policy and boot.
`topology_revision` and `boot_sha256` describe that **publication**, not a demand
that every later topology revision/boot digest remain identical forever.
No extra field is needed for a chain of topology history.

Do not embed the whole policy binding/order twice. Admission captures the
current anchor plus its two referenced rows under the existing barrier,
validates their exact identities/status/instance and the terminal publication
result, and compares to the latest authoritative requested policy. Topology row
ownership plus purpose-specific writers are the authority for the anchor's
continued current status. A missing/different referenced row is a conflict;
never fall back to a timestamp/row-content/history search.

### Concrete source change points at release

| Pinned source | Required bounded extension |
| --- | --- |
| `nova/db/main/models.py:1287-1298` | Add nullable column next to topology state. Existing table deliberately survives instance deletion. |
| `nova/db/main/migrations/versions/b6d4e2a9017c_add_lun_hotplug_journal.py:29-43` | Original table shape evidence only; add a new expand migration, do not rewrite the existing migration. Existing rows remain SQL NULL, not known-none JSON. |
| `nova/db/main/lun_hotplug.py:34-44,75-84` | Add column to `JSON_COLUMNS`; `_dict` already traverses actual columns. |
| `lun_hotplug.py:179-189,285-288` | Extend topology validation with exact nullable anchor grammar and strict UUID/integer/SHA256 types. `lun_boot.validate` continues to enforce the original boot grammar. Cross-row authority checks belong to fixed DB actions, not the pure JSON validator. |
| `nova/objects/lun_hotplug.py:70-88` | Add nullable `_JSONValue` field; bump `InstanceLunTopology` VERSION/MIN_VERSION and object hash with old-peer refusal. `_from_db` at 61-65 requires every declared field to be provided. |
| `nova/compute/lun_hotplug_repository.py:21-32` | Existing deep dict snapshot will carry the OVO field; no new generic repository write API is needed. |
| `nova/compute/lun_hotplug.py:99-102` | `semantic_topology` currently selects six named fields and drops any anchor. Include the validated field in protected topology equivalence/digests; do not let request equivalence ignore consumed-policy state. Audit the nearby explicit projection at 628 as the same representation seam. |
| `nova/db/main/startup.py:48-60` | `_topology` already copies all DB fields except timestamps then validates; it will carry the anchor automatically after decoder/validator change. Shared startup/target consumers must preserve this snapshot. |
| `nova/db/main/local_power.py:18-67` | Extend admission capture to read anchor and its exact referenced policy/publication rows before task/generation mutation. Existing latest-policy capture alone does not describe consumption. |
| Future fixed local-power finish | Within the same locked writer transaction, verify confirmed native result and boot proof, CAS topology (including any schema promotion), set anchor, and mark the lifecycle terminal. No generic update-map authority. Use final 5e1b interfaces at release. |

The existing `_cas` (`lun_hotplug.py:149-168`) increments the revision and
updates only explicitly supplied columns. That is suitable for preserving a
separate anchor during nonboot changes. It is not itself permission to publish
one: derive the anchor exclusively in the fixed local-power terminal writer.

### Nonboot writers and bounded exceptions

* Generic LUN topology update (`lun_hotplug.py:576-595`) writes four JSON
  columns, not schema_version or a new anchor. Keep the anchor DB-owned and
  require a supplied topology snapshot to carry the same anchor; reject altered
  or omitted initialized anchors instead of ignoring forged input.
* Reservation/finish/allocation changes (`479`, `761`, `822`) use partial CAS.
  They must preserve anchor bytes. Pure `plan`/`release_allocation` deep-copy
  topology and can preserve the new field without reconstructing it.
* Actual device-mutation completion (`device_mutation.py:1395-1410`,
  `1425-1427`, `1466-1494`, `1513-1518`) modifies descriptors/revision directly.
  These are explicit checks that byte-for-byte anchor preservation is covered,
  not reasons to add a new generic writer layer.
* LUN allocation release (`lun_hotplug.py:872-888`) uses the sealed exact pure
  result; `lun_topology.release_allocation:687-705` can remove boot entries via
  `lun_boot.release`. That accepted narrow boot removal does **not** unconsume
  a policy. Retain the anchor's applied policy/publication reference, even if
  the current accepted boot differs from the historical publication digest.
  Validate the removal under its existing receipt; no chain lookup is needed.
  A later power request must independently validate current policy device
  bindings; a removed selected device is not silently restored/reapplied.
* Administrator adoption (`db/main/lun_adoption.py:150-163`) has create/update
  paths outside the generic update. Creation must explicitly retain null for
  unknown history. Existing initialized anchors can be carried only if the
  adoption proof establishes continuity of accepted boot; otherwise refuse or
  require the separately authorized reinitialization rule. Never silently
  clear an initialized anchor. The existing schema2 checks already compare
  saved boot; implement preservation at this actual writer seam.

The initialized anchor never needs to track every current topology revision.
Its historical publication digest is checked against its retained terminal
receipt; current topology/boot are separately checked by lifecycle admission
and preparation. This avoids both arbitrary receipt chaining and accidental
reapplication after ordinary topology churn.

### Exact legacy and clear behavior

| Current state | Permitted interpretation |
| --- | --- |
| SQL NULL / legacy-uninitialized | Consumption history unknown. No boot-row equality, boot-XML equality, receipt timestamp or admission generation alone can establish whether an old clear was applied. |
| Initialized anchor with policy P; current desired receipt P | No pending policy. Preserve current accepted order, including after consumed clear or approved boot-device removal. |
| Initialized anchor with P; current desired receipt Q != P | Pending Q only after exact successful-receipt, instance and current device-binding validation. Empty order is a new clear; nonempty order is replacement. |
| Initialized known-none; no desired receipt | Preserve accepted current boot. |
| Missing/corrupt referenced terminal/policy receipt | Conflict, never reset to null or infer pending/no-pending. |

For legacy null with historical policy rows/receipts, the recommended explicit
resolution is a **fresh protected PVS policy intent**, even if its order equals
the old order or is empty. Extend its sealed server-side binding with the
observed null anchor/topology binding under the existing barrier, using the
new contract version; this makes it distinguishable from pre-extension
historical receipts. Do not merely call an old idempotency token fresh. The
new intent is desired policy, not a claim about the past. A later authorized
power finish consumes it and installs the first anchor atomically.

If root permits legacy power with no policy resolution, it must explicitly
preserve observed current boot and leave the anchor NULL/uninitialized; it
cannot claim a historical clear was applied or silently implement requested
pending policy. Recommended release behavior when the operation would need
to decide ambiguous historical policy is a bounded conflict requesting a fresh
existing PVS policy update. This is not a new public clear API. Schema promotion
and policy initialization are distinct: successful promotion can establish
current boot while consumption history remains unknown.

For truly new topology with a proved new-instance/no-prior-policy baseline,
known-none can be installed by its first successful actual boot publication.
Do not apply that rule to migrated legacy rows merely because no rows are found;
history retention may not establish absence of earlier policy.

### Retention and compatibility

Pin exactly the referenced terminal lifecycle receipt and, when nonnull,
policy receipt for as long as the current anchor references them. No cascade
or ordinary journal purge may remove them. If the anchor moves on a later
terminal boot publication, old references can be released only after commit
and subject to other recovery/audit retention. Never retain an unbounded chain
just for this feature. Instance deletion is not permission to discard retained
topology/resource evidence. If a housekeeping path exists, add a direct
reference exclusion; no such purge behavior was assumed or broadly audited.

Schema migration/OVO changes require the actual release floor, conductor
serialization and focused compatibility checks. Do not name the next service
or object version before the accepted 5e1b base is known. The strict field
validator must accept legacy null but reject a malformed initialized anchor.

## 2. Narrow schema1 to schema2 promotion is viable

Existing pure helpers already expose the necessary comparison primitives:
`lun_topology._snapshot:191`, `_same_device/_same_devices:253-263`,
`_same_ports:277-279`, `allocation_matches:296-303` and
`lun_boot.capture/observe/check_bindings`. `_snapshot` enforces the supported
KVM/x86 canonical machine and occupied-address grammar. `restore_xml:518-590`
restores the accepted frontend addresses and checks collisions, but does not
prove native acceptance.

`adopt:306-404` shows how to observe live/persistent boot and build schema2;
however it may add adopted allocations/controllers and refresh preserved
devices. Its DB action belongs to administrator adoption. Calling that action,
or treating its broad result as automatic lifecycle promotion, is not the
approved transition.

Add one private pure lifecycle comparison helper with fixed inputs: captured
schema1 topology, approved candidate boot/full frontend, complete captured boot
bindings, and **distinct qualified post-native live and persistent reads**.
It must:

1. Require the source schema1 topology/revision and current owner recorded by
   the local-power admission. The private candidate may have schema2 boot for
   builder validation, but DB stays schema1 during preparation/native work.
2. Check both post-native reads belong to the confirmed newly created/current
   domain/run identity; exact source/destination exclusion is the local power
   body's responsibility. An inactive read cannot stand in for a live read.
3. Compare canonical machine, controller/device identities, aliases, addresses,
   occupancy and supported shapes with the approved preserved frontend and
   captured source. Controllers and allocations remain exactly equal; no
   adopted identities, new controller reservations or alias relaxation.
4. Require live/config boot semantics equal each other and the approved desired
   descriptor; capture exact supported associations/origin. Backend device paths
   may change only under existing confirmed same-WWID/storage authority.
5. Return only the fixed candidate: schema_version=2 and machine.boot inserted,
   with all other existing fields preserved. If existing schema1 representation
   lacks evidence needed to validate a shape, refuse; do not fill it from an
   unrelated domain or silently accept new devices.
6. Let the later fixed terminal DB writer repeat source/owner/revision checks,
   validate schema2, publish promotion + boot + applicable anchor + power result
   atomically. Any native/observation uncertainty leaves schema1/current boot
   and the original anchor unchanged, with the operation unsettled.

Existing DB topology validator permits schema2 (`lun_hotplug.py:179-189`) and
managed schema1 aliases remain valid in schema2 when not marked adopted.
There is therefore no need for new adopted identity semantics. The generic
topology update does not write schema_version (`576-595`), so the purpose-built
terminal writer is necessary. The adoption transaction (`lun_adoption.py:158-163`)
is an example of atomic schema update and terminal receipt, not authority to
reuse administrator admission. No stopped-only successful promotion before
the real start/hard-reboot body's post-native proof.

## 3. Two concrete UEFI observer deployment options

Static PVS19.10 evidence is limited to the named files already inspected:
`qemu.conf.j2:3-4` configures user/group `nova`;
`nova-cell/defaults/main.yml:5-14` gives nova-libvirt privileged host PID/cgroup
mode; `55-65` gives privileged nova-compute host IPC but no host PID mode.
Volume lists at `385-392,436-442` share libvirt/Nova storage and `/run`, not
the whole container filesystem. SELinux profile files exist. This is not live
uid/gid, namespace, LSM or loaded-config evidence.

The libvirt docs distinguish system-driver configurable QEMU credentials and
resource permission management; matching the client identity is not assumed.
[libvirt POSIX user/group model](https://libvirt.org/drvqemu.html#posix-users-groups)
Static and dynamic security labels have different resource-labeling behavior;
multiple security drivers may be active. Inactive next-run labels cannot be
invented from a former live label. [libvirt security labels](https://libvirt.org/formatdomain.html#security-label)

Both options below are narrowly implementable packaging proposals, not current
helpers or deployed components. Neither is an arbitrary privileged command
service. They expose only same-host firmware observation for a protected
instance/domain and return the fixed evidence from the original report.

### A. Observer packaged alongside libvirt (recommended)

Package a small fixed observer in the **nova-libvirt container image**, launched
by its supervised entrypoint, using the actual libvirt filesystem/user namespace.
Expose one owned Unix socket under the already shared `/run` subtree. Socket
permissions plus peer credentials restrict the Nova client; the request carries
the current operation/domain binding, not arbitrary shell, PID, namespace or
file-read instructions. Derive paths from the checked domain/firmware descriptor
and confine operations to the fixed loader/template/NVRAM purpose. Bind replies
to request nonce and daemon/observer incarnation; the Nova session still checks
winning owner/revision before recording/consuming them.

Minimal packaging/configuration additions:

* observer executable/dependencies in nova-libvirt image, entrypoint supervision
  and a fixed socket directory/permissions; Nova-side socket client and timeout;
* a root-owned launch manifest for the actual libvirt daemon incarnation: boot
  identity, PID/starttime, executable/package/config digest, namespace identities
  and the explicit profile version; bind it to process creation rather than
  accepting a config file read after the fact;
* locked or otherwise qualified configuration deployment/reload discipline so
  the manifest identifies the config the daemon actually loaded; invalidate
  evidence on restart/reload/config mutation. The wrapper records intent to
  launch with those files; package/version-specific qualification must establish
  parsing/startup behavior and all included config sources;
* an explicitly supported security profile with observed active LSM modes,
  domain seclabels, runtime numeric principal/groups, namespace/mount properties
  and actual relevant file access/security evidence.

The observer reads immutable loader/template bytes in the correct container,
binds current NVRAM inode/format/owner and never hashes its mutable contents as
identity. An active source can corroborate QEMU credentials/labels with the
actual process and libvirt domain. For an inactive source it derives prospective
credentials from the incarnation-bound loaded configuration and static domain
overrides, and must have a qualified security profile covering next-launch
access. A privileged observer's own successful open is **not** that evidence.

This location avoids forcing nova-compute into host PID/mount namespaces and
avoids treating its `/usr/share` firmware as libvirt's. A plain sidecar sharing
only named volumes would not be equivalent; it must really execute alongside
libvirt with the necessary namespace identity or provide the explicit equivalent
proof.

### B. Qualified host observer with narrow namespace worker

Package a root-owned host service (or separately qualified host-PID privileged
container) exposing the same fixed Unix protocol. It identifies the trusted
nova-libvirt daemon/container incarnation from a fixed administrator-installed
service association, validates PID/starttime/executable/cgroup/namespace against
that association, and runs a **short-lived child worker** in the correct libvirt
filesystem/user context. This describes future implementation process isolation,
not delegation or commands performed during this preparation.

Minimal additions beyond option A's evidence contract:

* host package/service lifecycle and pinned association to the libvirt service;
  a protected socket transport accessible to nova-compute;
* visibility of host process/namespace metadata and the narrowly required
  namespace capabilities; never accept caller-selected PID/setns targets;
* a worker which binds every opened path to the verified libvirt namespace/root
  and terminates after observation. Merely entering a mount namespace does not
  establish root directory, user namespace, effective credentials or LSM domain;
* the **same** daemon launch/config manifest cooperation as option A, or an
  equivalent supported runtime configuration evidence producer. Host privilege
  cannot recover a daemon's historical loaded config from the current file;
* explicit verification of the worker's own LSM context and prospective QEMU
  context/access. A host-root helper usually has different access from QEMU.

This option can inspect multiple process namespaces but costs more packaging
and privileges; it does not remove the inactive-principal/security evidence
problem. No Docker socket, generic container-exec service or broad management
platform is required or proposed. A numeric container PID supplied by Nova is
not a trusted service binding.

### Shared inactive-security limit and the remaining decision

`virDomainGetSecurityLabel[ List ]` documents labels of an **active** domain;
it does not prove stopped-start access.
[libvirt domain security-label API](https://libvirt.org/html/libvirt-libvirt-domain.html#virDomainGetSecurityLabel)
An inactive domain with dynamic sVirt/AppArmor labels and future libvirt relabel
work lacks a current QEMU execution context. Future copy/chown/relabel is an
effect and cannot be presented as read-only observed readiness.

The smallest implementable positive profile is one in which the next QEMU
numeric credentials and relevant confinement are deterministically established
without resource changes: for example, an actually observed DAC-only host with
all relevant mandatory confinement/namespace restrictions accounted for, or a
specific static-label profile with a real prospective access check against
loaded policy. These are profile alternatives to qualify, **not** instructions
to disable LSM or change existing domain labels. Detecting the supported profile
must use real evidence; an administrator boolean is insufficient. DAC checks
must include directory search, supplementary groups/ACLs and read-only mounts,
not just the leaf mode bits. A static-label profile additionally needs the
actual policy/domain label/permissions producer; naming SELinux/AppArmor does
not implement it.

Code can provide: fixed observer/client, incarnation/nonce binding, safe file
identity/digest/format reads, finite credential/namespace/profile checks,
refusal cases, actual builder consumption and owner revalidation. Deployment
qualification must prove: actual daemon startup/config-load discipline,
container namespace mapping, numeric credentials and groups, LSM profile and
prospective access behavior, version-specific firmware handling, and absence
of unaccounted external replacements. A qualification result cannot replace
fresh per-operation file/owner/incarnation observations.

**Concrete unresolved root decision:** select option A or B **and** the exact
inactive security profile/evidence producer plus loaded-config manifest
integration. Recommendation is A for supplied PVS packaging. Without that
small packaging/entrypoint cooperation, neither current Nova-only code nor
host privilege can prove the stopped-UEFI requirement from the supplied
templates. With a fixed qualified profile this does not require a generic
security platform; with unrestricted dynamic-label profiles it remains a real
unresolved provider boundary. Keep same-host UEFI positive as mandatory and
keep runtime acceptance pending; do not substitute all-UEFI refusal or a fake
readiness result for the required implementation.

No installed host, runtime credential, security policy or file access was
observed in this preparation. Official docs constrain API/semantic claims;
they do not qualify the user's deployment.
