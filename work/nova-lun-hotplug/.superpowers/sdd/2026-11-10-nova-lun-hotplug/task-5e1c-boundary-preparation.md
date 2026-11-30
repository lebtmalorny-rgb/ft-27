# Task 5e1c boundary preparation

Preparation only; no source release, implementation, test run or feature
acceptance. Source evidence below is pinned to accepted
`294ff14ec84b56dedd286ebf203aaf5d45b34603`, read with `git show`/`git grep`.
Concurrent 5e1b edits were not used as evidence. Final release must reconcile
the accepted 5e1b LocalPowerSession and fixed journal interfaces.

Required inputs read: task-5e1c-preparation.md, task-5e1a-final-handoff.md,
task-5e1-brief.md and task-5d-final-handoff.md. No native, sysfs, power,
cloud, remote, dependency-install or network experiments were performed.

## Concrete result

The bounded implementation needs one private prepared guest object, three
explicit deferred resource lists (volume, local disk, serial console), a
fixed same-host firmware observation, and a finite boot overlay. It must
assemble the whole frontend once, validate it before resource mutation,
materialize into that same object, and expose executable XML only afterward.
The existing managed volume deferral is a useful starting point but is not
an effects-free compatibility seam.

The important additional source finding is local-image backend construction:
ordinary local-root preparation can write `disk.info` before full compatibility
validation. Serial allocation is therefore not the only missing deferral.

There are two genuine representation/provider decisions to settle at release:
the real runtime security/access evidence producer for stopped UEFI guests,
and how a completed lifecycle records/captures the consumed PVS policy receipt
without changing the exact current-boot descriptor grammar. Proposed minimal
choices are below. Neither can be replaced by caller booleans.

## 1. Actual builder and first-effect boundary

All line references in this document are relative to the pinned commit.

| Source | Actual behavior / implication |
| --- | --- |
| `nova/virt/libvirt/driver.py:7964-7998` | `_get_guest_config` loads current topology, pins image metadata, creates `ManagedGuest` and a deferred volume list. A local-power consumer must compare this topology with its captured topology, not silently accept a newer read. |
| `driver.py:8033-8036`, `7820-7843` | Assigns `instance.vcpu_model`; converter mutates the supplied existing nested VirtCPUModel. Deferring only the assignment is insufficient. |
| `driver.py:7650-7651` | `_configure_guest_by_virt_type` can mutate `instance.system_metadata['image_hw_machine_type']`. |
| `driver.py:6473-6483` | Storage builder mutates `default_ephemeral_device` and `default_swap_device`. |
| `driver.py:6417-6419`, `6502-6510`, `6373-6378` | Storage assembly mutates input disk mapping unit counters and per-volume mapping. Use a private copy during preparation. |
| `driver.py:6346-6381` | Local disk configuration calls `image_backend.by_name` before the final managed check. This is not a pure constructor chain. |
| `nova/virt/libvirt/imagebackend.py:556-598`, `654-669`, `382-437` | Flat constructor calls `correct_format`; Qcow2 constructor calls `resolve_driver_format`. Cache miss can call image inspection, `ensure_tree`, create `disk.info`, write a temporary file and rename it. |
| `driver.py:6495-6526` | Existing managed path defers volume connect/backend config and BDM save. `DeferredVolume` carries only a frontend. |
| `driver.py:7668-7685` | `_conf_non_lxc` chooses generated default OS boot order; it does not allocate the serial ports itself. |
| `driver.py:8091`, `7687-7805` | `_create_consoles` reaches `_create_serial_consoles`; allocation happens at 7797. |
| `nova/console/serial.py:27-63`, `82-90` | `acquire_port` binds a test socket and mutates process-local `ALLOCATED_PORTS`; it is an effect, and the set is not durable ownership evidence. |
| `driver.py:7739-7745`, `7776-7788` | Existing-domain serial detection returns a boolean and skips console creation entirely. For local regeneration, skipping a saved frontend can fail full-layout preservation; the boolean does not prove port ownership. |
| `driver.py:8154-8204` | Full serialization/compatibility occurs only after consoles and local disks. It then validates Session, connects volumes, replaces placeholders and serializes again. This is one assembly plus two validations, not two guest builds. Preserve that distinction. |
| `driver.py:8606-8635` | `_get_guest_xml` sanitizes logging, builds config and returns XML; it currently has no prepared-object or `lun_session` parameter. It cannot be used as the new read-only preflight entry unchanged. |

### Smallest useful seam

Proposed private API names, not implemented interfaces:

```text
_prepare_guest_config(..., session, boot_inputs, source_observation)
    -> PreparedGuest
_materialize_guest_config(prepared, session)
    -> completed ManagedGuest
```

`PreparedGuest` is a finite local object containing exactly the assembled guest,
copied disk mapping, explicit deferred-volume/local-disk/console entries,
candidate CPU/default-device metadata outputs, captured topology binding,
firmware evidence and boot transition. It has no generic phase registry,
arbitrary callbacks/values map, public wire constructor or power method.
Its public XML serialization must refuse until materialization has completed.
Provide a private frontend validation method rather than exposing its temporary
XML. The existing normal `_get_guest_config` can preserve its return contract by
using prepare plus materialize internally where authorized; local power calls
prepare explicitly before later effects. Unmanaged behavior remains on the
ordinary path.

Preparation uses copied inputs or specifically deferred writes: clone the
nested vCPU model before conversion, retain the finite three instance outputs
(`vcpu_model`, `default_ephemeral_device`, `default_swap_device`) and the one
machine-metadata delta without changing the caller's instance. These are
outputs for later fixed lifecycle writers, not permission to save an arbitrary
Instance diff. A private clone can be used for assembly only; never pass that
clone as a substitute invocation-bearing instance to an effectful helper.

For volumes, keep the accepted `DeferredVolume` scheme and the existing
`lun_startup.connect_volume(..., configure)` callback shape. Local power must
use its own fixed action/native guards through the approved Session subclass.
Do not call startup admission or manufacture a startup request. The existing
`topology`, `source_binding`, `bindings` accessors remain the shared contract.

For local disks, defer `image_backend.by_name` itself. Build a source-less
logical disk from the copied disk mapping using the same target/type/bus/unit,
boot semantics and frontend driver options; record its exact disk name,
mapping entry and backend selection. Resolve the backend only once, after
full frontend approval, replacing the same node and retaining its approved
address/order/IOMMU settings. This avoids broad imagebackend changes and catches
`disk.info` writes under the later effectful continuation. The backend may still
need separate read-only compatibility evidence; backend construction is not
allowed during the preparation path. Reject a post-materialization frontend
shape change before define/launch and retain effect uncertainty/resources.
Local-root positive is mandatory; making all local disks unsupported is not a
solution. RBD config-drive fallback (`driver.py:6359-6372`) is a concrete
selection that must resolve under the same deferred local-disk entry, not be
guessed from the default backend. This is not a new generic storage engine.

For serial consoles, add an explicit optional deferred-console argument down
the actual `_create_consoles` chain. Construct the target/log/type/frontend
nodes immediately; postpone only the endpoint allocation. A private frontend
node can omit its TCP service during validation; it must never reach define,
launch, logs claiming complete XML or a caller as executable config. Saved
frontend preservation needs concrete target type/port/model/address, not merely
`console.port = n`. `lun_topology._identity` and `_shape` inspect target attributes
(`lun_topology.py:25-55,70-90`); backend TCP source is not the saved shape.
Reuse a protected existing source console frontend where available, or recreate
the exact saved frontend with a deferred endpoint. Do not use
`_serial_ports_already_defined` as a reason to omit it.

Whether the existing endpoint is retained or a fresh one is allocated is
determined from the fixed power continuation's protected domain/port receipt.
No port reuse from path/domain-name equality. Only newly acquired ports belong
to this invocation's finite allocation list; cleanup cannot release another
domain's or an unsettled invocation's endpoint. Acquisition/release stays in
the later accounted body, after frontend validation, with the actual one-use
owner. In particular, process-local `ALLOCATED_PORTS` is not a restart receipt.

`ManagedGuest.format_dom` currently rebuilds saved boot and calls `restore_xml`
on every serialization (`lun_topology.py:603-615`). Full frontend validation
must use an operation-private candidate topology/boot view; otherwise a valid
desired policy will be rejected against the old current boot. Keep the original
captured topology intact. Materialization then uses the same approved guest,
replaces all three deferred classes, revalidates complete XML and only then
permits ordinary serialization. Two serializations are fine; a second whole
assembly is not. Include an explicit no-placeholder assertion at the boundary.

## 2. Same-host firmware observation actually consumed by this builder

### Existing evidence, and its limits

* `lun_boot.py:1-7` explicitly promises no firmware/NVRAM opens.
  `require_local_resources` (`251-260`) compares origin only;
  `prepare_guest` (`263-271`) fills a saved
  NVRAM path when the template matches. These prove neither access nor ownership.
* `driver.py:7617-7638` calls `Host.get_loader`, assigns pflash/secure/stateless,
  NVRAM template and SMM. `host.py:2047-2095` returns only executable path,
  template path and SMM, from cached loader dictionaries (`2025-2045`).
* `host.py:93-119` reads firmware JSON but drops descriptor filename/provenance.
  It does not establish immutable executable/template bytes or runtime access.
* `lun_boot.target_compatibility` (`321-334`) checks advertised loader path/type/security
  capability, not on-disk readiness.
* `config.py:3203-3227` emits loader attributes and NVRAM path/template only.
  Saved grammar can also contain NVRAM `format`/`templateFormat`, OS firmware
  features and other current-boot fields. Current `rebuild` compares generated
  firmware fields before applying saved XML. An exact supported saved descriptor
  can therefore fail because the generic config object cannot represent it.

### Fixed observation shape

Add a narrowly named internal producer, for example
`observe_local_boot_resources(driver, instance, session, accepted_boot)`.
Its result is protected local evidence, not a caller-supplied dictionary accepted
on trust. A minimal fixed result binds:

| Part | Required concrete content |
| --- | --- |
| Operation | token, winning owner and owner generation, checked journal revision, admitted instance/host/node, source topology revision/hash and accepted boot hash, purpose `same_host_reuse` |
| Domain/config association | protected source-domain identity/run binding as appropriate, inactive/current XML boot observation hash, exact source origin, canonical arch/machine; not merely UUID/name/path |
| Immutable loader selection | selected firmware descriptor source and digest/canonical mapping, executable path and resolved file identity plus SHA256, loader attributes, formats, required security/SMM features, matching host capability observation |
| Immutable template | selected template path/format and resolved file identity plus SHA256 when applicable; template is distinct from current mutable NVRAM |
| Existing NVRAM | exact accepted path, resolved device/inode/file type, observed owner/group/mode and qualified access evidence, configured format/template/templateFormat; read-only header/format observation where needed, never a contents hash used as immutable identity |
| Access/security context | observed effective QEMU/libvirt principal, relevant supplementary groups, security model/labels and filesystem namespace/config identity used to evaluate access; observation provenance and fixed checks, not `readable=True` from Nova/root |
| Outcome | fixed `reuse_existing` / BIOS-no-file-resources result only; missing or unqualified resources are a refusal, never an instruction to copy, create, relabel, chown or overwrite |

Use actual open/fstat/stat identity checks with safe resolution to bind reads;
reject file replacement or symlink/namespace substitution. Loader/template
identity may be hashed. NVRAM ownership/access and device/inode are re-observed;
mutable guest updates must not fail an immutable-content comparison. Normal
NVRAM content/mtime changes alone are not configuration drift. A format probe
must not use repair-capable commands or update the file. Do not require the
template bytes to equal the NVRAM bytes.

The builder consumes this exact observation before applying the saved
loader/NVRAM subtree. For selected managed local reuse, the observation supplies
the approved firmware representation, including formats/features absent from
the generic config object; it must not merely bless independently reselected
cached `get_loader()` paths. Bind the evidence to the generated canonical
machine and required SMM/security feature layout before the full frontend check.
Preserve the entire accepted firmware subtree, not only loader/NVRAM text paths.
BIOS has a real positive no-file-resources branch. Stateless UEFI requires the
loader proof but no invented NVRAM. Same-host stateful UEFI requires reuse of
the actual existing mutable NVRAM. Foreign origin remains outside this unit.

Later materialization/define must recheck owner and resource identity/access
immediately before use; a stored observation is not a timeless native grant.
This closes ordinary stale-preparation errors but does not prove immunity to
out-of-band administrator replacement between probe and libvirt path opening.
Deployment qualification must cover exclusion of such external writers.

### Exact provider decision still required

There is no current helper in the inspected chain that proves the effective
QEMU/libvirt principal and mandatory-access/security context for an inactive
guest. `os.stat`, `os.access` as Nova/root, matching origin, a cached JSON loader,
and a new `firmware_ready` flag cannot supply this proof. A live QEMU process
observation alone also cannot establish a stopped-start positive after restart.

Recommended minimum is a fixed qualified local-file profile whose producer
derives the effective principal/security configuration from trusted local
runtime/configuration evidence and evaluates path traversal, file read and
NVRAM write access in that context. The implementation must enumerate the
supported security model(s), namespace assumptions and actual observation
source. A DAC-only profile is an implementable first choice only if the producer
also establishes that mandatory access controls/namespaces do not invalidate
that result; it is not a hidden assertion that mode bits suffice on all hosts.
If SELinux/AppArmor profiles are required, they need their real evidence path,
not a fake success boolean. Root should fix this producer/profile at source
release. This preparation does not assert any installed-host qualification.

Two bounded alternatives, for root disposition:

| Approach | Code that would supply evidence | Still missing / qualification boundary |
| --- | --- | --- |
| Actual native principal/namespace/security observation for a fixed profile | A narrow privileged observer binds the libvirt daemon incarnation/config source and filesystem namespace, domain source identity, effective QEMU user/group and security context; resolves loader/template/NVRAM in that namespace and performs the fixed access/identity checks. For an active source, process/domain observations can corroborate the principal. | An inactive guest has no QEMU process to inspect. The fixed profile must give a verifiable prospective principal/configuration for its next launch and establish the relevant LSM policy. Reading an arbitrary qemu.conf file is not proof that the current daemon loaded it. Host/package/container/LSM profile and daemon-reload conventions need qualification. |
| Existing libvirt-managed resource reuse | Protected inactive XML and actual existing NVRAM identity bind the same local domain; verified descriptor/loader/template and libvirt security observations establish configuration provenance. Existing lifecycle/resource receipts can establish who retained the file. | There is no inspected read-only libvirt call that guarantees future access to every resource. Defined XML or former successful execution does not prove present access. Letting start perform copy/chown/relabel is an effectful continuation, not a read-only readiness test; it cannot replace early incompatibility checks. This option still needs the narrow access observation/profile, or it must report readiness as unproven. |

The official API documents `virDomainGetSecurityLabel` and
`virDomainGetSecurityLabelList` for **active** domains. They are not a stopped
guest readiness oracle. This is an API limitation, not a claim about an installed
version. [libvirt security-label API](https://libvirt.org/html/libvirt-libvirt-domain.html#virDomainGetSecurityLabel)

libvirt documents NVRAM template population at domain start, stateless firmware
without NVRAM, and version-specific NVRAM format/template-format support. Thus
materialization and file readiness cannot be inferred merely from the XML
representation. Keep the already accepted parser subset; the newer documentation
does not authorize adding new grammar or claim the local provider supports it.
[libvirt guest firmware/NVRAM](https://libvirt.org/formatdomain.html#guest-firmware)

Root supplied a relevant deployment source; a targeted read confirmed these
facts under
`/Users/dmitry/Desktop/RBAC/work/v5-update-2026-10-21/source/kolla-ansible-pvs`:
`ansible/roles/nova-cell/templates/qemu.conf.j2:3-4` sets user/group `nova`;
`ansible/roles/nova-cell/defaults/main.yml:5-12,55-63` declares privileged
nova-libvirt with host PID mode and privileged nova-compute with host IPC mode;
the compute service block does not give host PID mode. Its volume lists
(`385-392,436-442`) share libvirt/Nova storage and `/run` paths. A
`ansible/roles/selinux-profiles/files/selinux-profiles/kolla_nova_libvirt.cil`
profile exists. These are static template facts only. They neither establish
runtime numeric uid/gid/LSM labels nor make `/usr/share/...` firmware identical
across compute/libvirt containers. In particular, the actual observer must run
in or prove equivalence to the libvirt filesystem namespace; a Nova-container
loader digest can identify the wrong file. Same user names and privileged
container settings are not an unconfined-access proof.
Root separately reported byte-for-byte read-only archive comparison of the two
named nova-cell files against `kolla-ansible-pvs_19.10.tar.gz`: qemu template
SHA256 `fb1e90ed060ca25589b107b4d0439b6eb859f61fcc829b0031b69d16e3e5d058`,
defaults SHA256
`310aeb30f97a74a340d5fb0ffad4670242585678cb3fe1ec6c914cb8e2cec9ba`.
That archive comparison is root-provided provenance, not a check repeated here.

Recommendation: retain libvirt-managed file/domain provenance as one part of
the narrow actual observation, not as a competing boolean shortcut. Implement
and unit-test the fixed evidence producer/consumer; qualify one realistic
Kolla host profile, including inactive-start principal/config provenance,
before claiming runtime UEFI readiness. Source fake-peer UEFI positives remain
mandatory while deployment remains explicitly unqualified.

## 3. Finite current-to-desired PVS boot overlay

### Existing authoritative inputs

`nova/db/main/local_power.py:18-67` captures the topology and current volume
bindings before its own task/generation mutation. It selects the latest succeeded
`boot_order_replace`, verifies its result against actual policy rows and stores
`token_id`, admission `generation`, `request_hash`, requested `order`, historical
`binding` and `current_binding`. Stable comparison excludes only historical
`attachment_id`; actual current attachment/CI authority remains the volume
snapshot. Preserve that accepted distinction.

`nova/db/main/pvs_mutation.py:21-76` provides `_boot_rows`, `_boot_values`,
`_boot_inputs`, `check_boot`, `replace_boot`, `check_completion`.
`nova/compute/pvs_contract.py:177-200` binds selected devices to:

* `disk/root`: actual instance image_ref when no real boot-index-zero BDM exists;
* BDM UUID: exact UUID, volume/attachment, name/type, source/destination,
  image/snapshot identity; LUN is exposed as disk;
* NIC UUID: address and network_id.

These are useful selected identities, but `local_power.capture.bindings` selects
only `source_type='volume'` and `policy.current_binding` includes only selected
devices. They are not a complete local-root/CDROM/NIC/default-order snapshot.

`lun_boot.current_bindings` reads all actual BDMs for existing saved boot
associations, but the short-circuit when there are no associations is not a full
boot inventory capture. `storage_contract.bdm_binding` omits `image_id` and
`no_device`; a complete overlay inventory must not accidentally lose these.
Exact boot helper locations: `saved` 161, `check` 172, `apply` 179, `rebuild`
221, `_association` 274, `check_bindings` 293, `current_bindings` 305 and
`validate` 337 in `nova/virt/libvirt/lun_boot.py`.

### Minimal protected capture extension

Add one fixed `boot_inputs` record under local-power admission, in the same
transaction and barrier: full nondeleted BDM boot identities (including local
image/blank, CDROM, no_device, image/snapshot, name/bus/type, boot_index), full
NIC UUID/MAC/network identity, image/root/kernel identity used by default
selection, and the existing policy receipt/rows. Keep connection-volume bindings
separate. Capture enough source metadata to check the assembled disk mapping and
network configs exactly, rather than letting caller-provided BDI/network_info
become policy authority. Version this protected snapshot at actual release;
do not silently reinterpret the accepted version-1 receipt or prescribe a
version number before 5e1b is accepted. No external I/O in this transaction.

Proposed private pure interface:

```text
prepare_boot_overlay(current_boot, captured_boot_inputs,
                     generated_default_boot, frontend_identity_map)
    -> BootTransition(current, desired, mode, policy_reference,
                      topology_binding, device_bindings)
```

All arguments derive from checked protected inputs and the one prepared guest.
The result is finite data; it has no dispatch/finish/power authority. `current`
is retained unchanged. `desired` differs only in supported boot order and its
exact BDM associations; firmware/origin remain the accepted approved values.

| Mode | Meaning and deterministic action |
| --- | --- |
| No pending policy | Preserve accepted schema2 current OS/per-device order exactly. Do not infer it from BDM boot_index. |
| Replace | Real unapplied successful receipt with nonempty order: resolve every selected identity exactly once to prepared disk/NIC; set per-device order 1..N and clear OS boot order. Clear old per-device orders, including unselected devices. Missing/duplicate/type-changed mapping refuses before effects. |
| Clear | Real unapplied successful receipt with `order=[]`: restore the builder's ordinary Nova/libvirt generated default boot behavior captured before PVS override; clear stale explicit per-device orders. It is not necessarily an empty OS boot list. |
| Already applied/equivalent | Keep current accepted boot; record no transition or an equivalent checked result, never claim a power operation succeeded. |

Explicit clear semantics are already public behavior documented by
`nova/compute/api.py:5747-5759`; no new clear API is needed.
`driver._apply_instance_boot_order` (`6542-6631`) is not a strict overlay
validator: it returns on falsey order, silently skips missing mappings, and
does not clear all old device orders. Its mapping rules can be factored/shared,
but the new finite transition must reject those cases rather than inherit them.
`blockinfo.get_boot_order` (`733-744`) describes generated default categories;
BDM boot indices may feed an explicit requested clear's default, never stand in
for observed current boot. Keep the raw default before applying saved current
boot or desired PVS order; do not call the whole builder a second time.

### Applied-policy watermark gap

The latest succeeded policy receipt may already have been consumed by an earlier
power cycle. Current exact `machine.boot` grammar has only
`version/os/devices/bindings/origin`; there is no consumed-policy reference.
Treating every latest receipt as pending repeats a historical clear and can
change accepted order when generated defaults later change. Semantic equality
alone cannot distinguish a historical clear from a new clear with identical
policy rows.

Recommended minimal persistence is a fixed field in the later successful
local-power finish receipt: applied policy `{token_id,generation,request_hash}`
plus resulting accepted boot digest and topology publication binding. Subsequent
admission captures the validated current applied reference under the same
barrier. Preserve it across topology-only changes whose boot stays unchanged;
do not accidentally lose it merely because the topology revision increments.
The lookup/retention rule must prove continuity of accepted boot, not trust an
arbitrary older matching digest. This keeps the existing five-key boot grammar
and does not add a public caller revision. Root must choose the durable anchor
and retention rule with the later finish publication. For predecessor records
without a consumed marker, explicitly define the first protected-consumption
case; do not pretend the old schema supplied that history. Policy rows without
an authoritative receipt cannot authorize a new managed overlay.

A concrete receipt-only lookup proposal is:

1. Atomically publish the successful power result with a fixed `boot_publication`
   result containing before/after boot digests, before/after topology revisions,
   consumed policy reference (nullable only for no policy), and prior accepted
   publication reference. Preparation has no right to create this result.
2. At admission, choose the newest terminal successful publication by protected
   admission/publication ordering for this instance, not by timestamps or a
   caller token. Require its source/publication identity and policy reference to
   be valid. Its after boot must be the accepted current boot or connected to
   it by complete protected boot-preserving topology transitions; a revision
   inequality or matching digest alone does not establish continuity.
3. No newer policy than that consumed reference means no pending policy,
   including after an already consumed clear. A newer actual policy receipt
   with empty order is a new clear, even if both policy-row sets are empty.
   A newer nonempty receipt is replacement. Same receipt with different hash,
   or missing continuity, refuses instead of reconstructing authority.
4. Retain the current successful publication, its referenced policy receipt,
   and required continuity receipts while the instance/topology depends on
   them. No archive/purge may remove those dependencies without atomically
   preserving the fixed accepted reference in a durable replacement anchor.
   This is a new explicit retention obligation, not an assertion that existing
   housekeeping already provides it. A missing retained row is an error, not
   no pending policy and not permission to apply the clear again.

This receipt-only option minimizes schema changes but requires continuity
coverage from every relevant topology writer. If that coverage is not already
available, the smaller *operational* alternative is an explicitly versioned
fixed current-topology policy-reference anchor written atomically with the same
terminal receipt and carried by existing topology writers. It must not be an
unvalidated extra `machine.boot` key. Root should choose between that bounded
schema extension and retained receipt continuity; do not implement an ad hoc
history search or a generic revision engine in 5e1c.

### Device/schema/firmware rows

* Ordinary volumes and managed LUNs: resolve by BDM UUID and current exact
  volume identity/name/type; use current attachment/CI for storage, never the
  historical policy attachment. Desired boot associations use the accepted
  `{uuid,volume_id}` shape.
* Local root/ephemeral/swap: qualified image/local or blank/local associations
  use the existing four-key shape from `lun_boot._association`. Implicit
  `disk/root` is bound to captured image/root mapping and a unique frontend;
  do not invent a BDM UUID for it.
* CDROM: preserve device category. A volume-backed CDROM gets volume association;
  a qualified local CDROM gets local association. Mapping a cdrom policy to a
  disk merely because target names match must fail.
* NIC: map captured VIF UUID to captured MAC/network and exactly one prepared
  interface; saved XML frontend identity is lowercased MAC
  (`lun_topology.py:35-38`). Same MAC with another VIF identity is not sufficient.
* Schema2: validate saved boot via `lun_boot.saved/validate/check`, associations
  and exact current observation; create a private candidate topology differing
  only in desired boot for `ManagedGuest` validation. Keep actual accepted
  topology unchanged until later lifecycle finish.
* Schema1: `lun_boot.saved` returns None, not empty BIOS. Preserve its legacy
  layout semantics. A current descriptor requires a real protected domain XML
  observation; stopped config is config evidence, not fictional live evidence.
  The pure overlay can carry that observed descriptor transiently while keeping
  source schema1. Do not silently upgrade schema or route through administrator
  adoption merely to satisfy the builder. `lun_topology.adopt` (`306-340`)
  demonstrates explicit observation and promotion, but its live/config equality
  and adoption purpose cannot be replaced by passing inactive XML twice.
  Later finish must explicitly choose a qualified schema1-to-schema2 publication
  or retain schema1 with its separate protected transition receipt; 5e1c itself
  publishes neither. Missing required observation is a refusal, not default BIOS.
* UEFI: order overlay preserves loader/features/NVRAM identity and contents;
  libvirt XML boot order is the prepared configuration, not proof of the guest
  firmware's eventual boot selection. BIOS and same-host UEFI positive tests
  are required. Foreign resource preparation belongs to 5e3/f/g/h.

## 4. Integration and bounded tests for the released author

Existing shared consumers to preserve:
`nova/compute/lun_startup.py:46-142` Session accessors/action/native boundary;
`397-472` `connect_volume` provenance, current binding, WWID and ordinary crypto
branch; `nova/compute/lun_target.py:292` destination bindings override;
`driver.py:8154-8204` actual managed builder. LocalPowerSession must remain a
fixed subclass using local lifecycle grants. Do not weaken `isinstance`,
attachment/provenance, source identity or owner checks to make preparation pass.

Suggested focused additions, with real producer/consumer calls and fake peers:

1. Actual builder with serial enabled and a deliberately incompatible late
   frontend: zero acquire/release, zero volume connect, zero image backend
   construction/`disk.info` writes, caller instance and disk mapping unchanged.
   Positive asserts one assembly, stable addresses and no escaped placeholders.
2. Existing-domain serial frontend preserved; deferred new allocation; partial
   allocation failure and stale owner cannot release unowned/unsettled ports.
3. Local-root Flat/Qcow2 missing `disk.info`: preparation does not construct the
   side-effecting backend; materialization reaches the existing behavior once
   under authorized continuation. Keep CDROM and config-drive fallback controls.
4. BIOS positive; stateful and stateless same-host UEFI positive through the
   actual builder. Same path with changed loader bytes/config, wrong NVRAM inode,
   missing file, unqualified security context, wrong origin/owner/revision and
   changed resource before materialization must refuse. NVRAM content changes
   alone must not be treated as immutable digest drift. Format/template features
   must survive actual serialization.
5. Real admission capture includes local BDMs and NICs. No policy, nonempty
   replacement, explicit clear, already-applied clear and a new identical clear
   stay distinct. Tests use generated defaults differing from saved boot so
   falsey-order shortcuts cannot pass accidentally.
6. Missing selected device, duplicate frontend, changed BDM image/source/type,
   NIC UUID/MAC/network drift, stale policy receipt and topology/boot mismatch
   fail before allocation. Historical attachment replacement retains accepted
   stable-policy semantics while current attachment/CI remains authoritative.
7. Schema1 without boot is not observed BIOS; real schema1 observation path;
   schema2 local-root/ordinary volume/LUN/NIC/CDROM overlay; OS and per-device
   orders never coexist. Prepared transition does not mutate DB current boot,
   power/vm/task state or claim terminal success.
8. Existing startup/TargetSession and ordinary nativeLUKS1/externalLUKS2 controls
   still consume the same accessors and qualified storage adapters. If fixed
   protected OVO/snapshot contracts change, add their targeted old-peer/real
   conductor checks; no whole Nova suite.

Natural existing test homes are `test_lun_topology.py` (including schema1 test
749-755 and firmware roundtrip 681-703), `test_boot_order_lun.py`,
`test_lun_local_power.py`, `test_lun_startup.py` and focused actual driver tests.
These are proposed tests, not executed evidence.

## 5. Release handoff decisions and limitations

Recommended decisions already supported by the task and source:

* Use one prepared guest plus finite resource slots; defer local backend
  construction as well as volume connection and serial allocation.
* Keep prepared XML private; preserve full frontend/address/boot validation;
  materialize in place with the real current owner and revalidate.
* Extend authoritative boot capture, retain strict current-versus-desired
  separation, and use real receipt identity for clear/replace.
* Bind real same-host firmware observations to the exact prepared object and
  later use; never hash mutable NVRAM as immutable identity.
* Leave power bodies and accepted-boot/consumed-policy finish publication to
  the later 5e1d/e continuation. No start/hard-reboot implementation here.

Genuinely unresolved at preparation time: exact runtime principal/security
provider and supported profile for stopped UEFI; durable consumed-policy
continuity anchor/retention; eventual schema1 descriptor publication rule.
These are concrete release decisions, not requests to reopen the whole design.

Source reasoning and future fake-peer tests do not qualify libvirt/QEMU versions,
LSM behavior, filesystem namespaces, SAN, running firmware, backend DB locking
or deployment. Official primary documentation was consulted only for the
active-domain security-label API and firmware lifecycle semantics above; it is
not installed-host proof. No tests were run.
