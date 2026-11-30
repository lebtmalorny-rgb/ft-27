# Required firmware qualification after c1–c3/d–e source completion

NOT RUN. No cloud/host/power/security/deployment actions are authorized by this
file. It records the remaining proof boundary for final verification/delivery.
Read task-5e1c-decisions.md and task-5e1c-firmware-profile.md; they name the exact
first provider and primary source evidence, not the user's installed profile.

Source gate: actual c2 PreparedGuest and c3 observer/client/helper/packaging must
exist, be connected to real d/e lifecycle bodies and pass focused tests; a pure
validator, fixture success or a written profile is not the full implementation.
Exact source/version/build and test limitations must appear in delivery.

Deployment/runtime gate:

1. Qualify actual libvirt/QEMU/kernel build against inspected libvirt10/QEMU8.2
   and kernel syscall semantics; verify helper ABI/syscall support and actual
   daemon startup/config-load provenance. No retroactive pidfile/config hash.
   The c3 native source profile now requires Linux6.8 statmount with
   STATMOUNT_MNT_BASIC/MOUNT_ATTR_IDMAP and statx STATX_MNT_ID_UNIQUE, in addition
   to openat2/faccessat2. Verify actual returned masks and matching mount IDs;
   mountinfo alone cannot prove absence of an idmapped mount. Root checked the
   tagged v6.8 UAPI headers and fs/namespace.c mnt_to_attr_flags on2026-11-15:
   https://github.com/torvalds/linux/blob/v6.8/fs/namespace.c#L4466-L4492 .
   This source check is not a Linux helper build, execution or installed-host
   compatibility result. Retain any later accepted profile refinements.
2. Verify libvirt-side root/mount/user namespaces, numeric nonroot QEMU IDs and
   exact supplementary groups, pinned config/local-files NSS and actual LSM/
   inherited-security profile. An unknown/enforcing host is not qualified by the
   first DAC-only provider. Do not recommend disabling security to force a pass.
3. Exercise real stopped BIOS no-file, stateless UEFI and existing same-host raw
   NVRAM stateful UEFI positives. Confirm loader/template identity, preserved
   mutable NVRAM and actual QEMU namespace/credentials after authorized launch.
4. Negative matrix before resource allocation/storage/native effects: missing
   ancestor search, supplementary-group difference, ACL denial, readonly mount,
   immutable/append-only NVRAM, symlink/magic path, replaced inode/loader/config/
   NSS/daemon, unknown LSM or inherited filter, wrong owner/revision/domain,
   unsupported format and NVRAM reset/copy requirement. Prove no implicit repair.
5. Verify preparation assembles once with no serial allocation, imagebackend
   construction/disk.info write, connection or lazy metadata/NUMA write before
   complete frontend compatibility; materialization uses the same prepared
   guest, accounts effects once and never exposes placeholders as usable XML.
6. Confirm actual success publishes boot/schema/consumed-policy anchor atomically
   with lifecycle completion. Lost/late/uncertain native outcomes preserve prior
   accepted boot and history; a historical clear is not reapplied. Exercise
   rollback/unknown retention independently of current-access eligibility.
7. Check first-LUN attach/adoption compatibility against known required restore
   capabilities: a missing mandatory firmware provider or an already unsupported
   host/VM profile must not silently admit a VM whose required lifecycle is known
   unusable. Distinguish this known preflight incompatibility from unpredictable
   later external file/permission drift. Inspect the actual producer/capability
   path accepted in c4 (task-5e1c4-final-handoff.md); runtime qualification prose
   alone is not that check. Native first-attach/adoption remains unqualified.

Read-only access eligibility does not prove future file open/lock, I/O health,
guest boot selection or native effect settlement. External file/config writers
and the observation-to-use interval need actual qualification. Cross-host
NVRAM transfer and source cleanup belong their later lifecycle/migration/HA
providers and require their own tests; this same-host gate cannot substitute.

If native/helper compilation or execution is unavailable locally, report the
exact unrun check. Do not equate macOS syntax/mock tests with Linux kernel/helper
validation. No installation/denied-command retries are authorized by this gate.

Historical source integration gap identified2026-11-15, CLOSED IN SOURCE by
accepted c4 dd627da on2026-11-16; the original finding below is retained as
provenance, not an open-code instruction. Native qualification remains UNRUN:
new topology admission in db/main/lun_hotplug.py creates schema1 with no machine;
Coordinator._attach -> NativeAdapter.preflight -> lun_topology.plan copies an
existing boot descriptor only, it does not capture a new boot descriptor.
PreparedGuest/firmware currently require an accepted schema2 boot before-image.
Thus an actual first-LUN-attach -> compute restart/missing-domain restoration
must be tested and wired, not inferred from schema2/adoption-seeded positives.
This is required CODE before whole-feature acceptance, not a hardware skip.
Design a bounded initial boot/source capture + known restore-capability check
under actual first attach authority after c3 exists. Distinguish initial empty
placeholder initialization from promotion of an established schema1 topology;
retain c1's strict legacy promotion/anchor rules and do not use adoption as a
fake native-success publication. Attach still must not stop/reboot/pause the VM.
Include normal first attach, adopted topology and legacy schema1 cases in actual
integration tests; preserve current boot and leave consumed-policy anchor NULL
unless the proper real terminal publisher establishes it. Resolve exact producer
and writer contracts before source release; no concurrent c2 edits are requested.

C4 closure: actual first attach captures separate live/config observations and
full protected inventory, qualifies known restore/controller-slot requirements,
then atomically initializes only the original empty topology as schema2 with
current boot/NULL anchor before attachment effects. BIOS and UEFI use actual cell
mapping+writer proof; file firmware adds finite running initial_lun_attach and
lun_adoption observer purposes. Actual API/conductor/DB -> firstattach -> missing-
domain resume BIOS/UEFI/multipleephemeral tests use no schema2 SQL seed. Safe
prepublication failures retire only untouched original placeholders, preserving
ordinary startup/history; established schema1 still needs real d/e promotion.
Independent source review approved; final277/277 plus39source static/hash checks.
This closes the code gap, not actual host/helper/broker/guest/SAN runtime proof.

C3 correction1785462 adds concrete deployment qualification obligations (source
re-review accepted; task-5e1c3-final-handoff.md carries final refinements):
- Build/install the exact CPython3.11 fixed direct-script launcher with
  /usr/bin/python3.11 -I -B -S and qualified dependencies staged under
  /usr/lib/nova-lun-firmware/python. Verify real __main__ loader/spec/filename,
  isolated stdlib+fixed-root sys.path, mandatory12 own/14 external parser captures
  and actual module/source association in the installed process. Unit source
  peers fake argv/flags/file/process identity and do not run service main.
- Qualify actual interpreter/frozen startup/native parser and mapped-library
  build identities. Exercise same-path changed dev/inode, source/loader/origin/
  search-root replacement, uncaptured/preloaded/ambiguous dependency and changed
  installed package refusal. Source repository SHA lists are not deployment proof.
- Exercise Linux O_PATH directory/regular-object proof, held proc-fd stat/xattr/
  fstatvfs semantics and verified immutable reopen before content reads. Mutable
  NVRAM must remain metadata-only. Actual special-device/FIFO controls belong a
  separately authorized isolated native lab, never this local mock-only run.
These refine the existing native/package gate, not permission to install/start
services or test devices here. Existing local166/166 plus final9/9 correction
selections and37path static checks establish only the documented source paths.


D source design qualification addition (implementation active, not accepted):
retained-resource explicit start/HARD must separately account original-domain
managed-save removal/no-save after confirmed OFF and before define/create. In a
future authorized native lab verify suspended/HARD boots freshly, no saved memory
is restored, and original mutable NVRAM survives. Exercise removal uncertainty,
original/replacement identity and no retry/cleanup. This is distinct from firmware
access readiness and is not granted by a pathname or current OFF alone. Source
basis: Guest.delete_configuration currently requests MANAGED_SAVE+NVRAM undefine;
Guest.launch uses createWithFlags(0/PAUSED), which can restore managed save. Root
checked https://libvirt.org/html/libvirt-libvirt-domain.html#virDomainCreateWithFlags
on2026-11-16. No real suspend/reboot/save removal was performed here.

## Accepted d1 source — 2026-11-16
Managed start/HARD and explicit original managed-save disposal accepted93c65ce after independent full original-range review. Actual NVRAM preservation, libvirt saved-memory behavior and installed firmware/native qualification remain UNRUN. See task-5e1d1-final-handoff.md for all five qualifications and retained M1/M2 final-review debt; no whole-d or runtime acceptance.
