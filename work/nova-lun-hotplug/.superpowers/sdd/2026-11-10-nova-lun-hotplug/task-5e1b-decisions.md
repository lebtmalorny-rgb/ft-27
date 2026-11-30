# Task5e1b root dispositions after bounded preparation

PREPARATION. No source release until5e1a acceptance. Root read the entire
113-line boundary preparation and checked actual Guest state mapping,
NativeAdapter._guest/adoption_inventory and cpu API/core source.

1. Adopt the proposed stop→serial→CPU→share ordering and atomic final share
INACTIVE writer. Existing serial release is bookkeeping; release only the sealed
original endpoints after the domain-stop result. No cleanup after uncertainty.
This implements existing stop semantics without permitting early resource reuse.

2. clean_shutdown=True with effective timeout0 keeps the existing configured
immediate-stop behavior: seal the actual resolved image/config timeout and a
fixed pre-send shutdown_disabled_by_timeout decision, then exactly one original
nonclean destroy. No shutdown is sent. Negative/malformed timing refuses before
send. Reuse of pre-send no-method fallback is also allowed for explicit stop,
with the SAME actual qualified fresh live ACPI-off AND no-QGA-channel predicate
already approved for soft reboot; no caller-selected fallback boolean or error
inference. Preserve default Guest.shutdown selection when a method may exist.
Any sent/unobserved request remains UNKNOWN with no fallback, retries or later
current-power success. Positive timely clean and explicit nonclean paths remain.

3. Preserve CPU helper's existing best-effort behavior using typed actual per-core
returned outcomes/readback under the parent. A known returned DeviceBusy/False
or observed non-applied governor is recorded explicitly as completed best-effort,
not a physically-off success and not domain-stop evidence. An exception, delayed
worker, lost privsep result or ambiguous call remains UNKNOWN and stops later
children. No arbitrary catch and no inferring success from legacy None. Minimal
scoped typed adapter is permitted; preserve other callers' existing behavior.
No runtime sysfs/power operations during development.

4. Persistent clean and already-off positives suffice for the current admitted
LUN matrix: NativeAdapter._guest at1fe710b requires
has_persistent_configuration(), and adoption_inventory calls it. Transient
managed source cannot be silently treated as absence-success or converted to
persistent. No new transient event subsystem is required by this stop slice.
Preserve ordinary/unmanaged paths; do not use this managed qualification as a
fleet-wide prohibition. Loss of persistent source or unexpected transient state
is a refusal/UNKNOWN according to whether a send occurred.

5. Original run identity is QEMU I/O lifetime. Keep on_reboot=restart for the
source-qualified libvirt10/QEMU8.2 same-process reset behavior; fresh live/native
identity is mandatory because retained Guest.id may be cached and virDomainPtr
operations resolve UUID. Raw SHUTOFF AND inactive, joined workers and exact live
invocation continuity are required; Nova mapped SHUTDOWN is insufficient.
No broad new event engine. Actual installed version/vendor, lifecycle/autostart
policy and exclusion/draining of ALL other lifecycle writers remain Task7
qualification; local UUID lock alone is not fencing. No tenant/admin Boolean
can certify native settlement, physical I/O exclusion or absent old requests.
Unexpected connection replacement or possible QEMU respawn invalidates proof.

6. This source profile plus deployed exclusion permits concrete bounded
positive stop implementation; it is not a universal libvirt destroy-if-run CAS
or live hardware qualification. Never claim storage/cache durability from
acknowledged process termination. Source absence after an error does not replace
acknowledged synchronous destroy or clean persistent inactive observation.

Final5e1b brief must bind accepted5e1a methods/versions and finite stop-only phases,
actual producer/RPC/receiver/direct-driver/error wrappers, report/test files and
exact BASE. All later start/reboot/lifecycle/migration/HA/recovery units remain.

## Omitted lock-failure policy clarification during implementation

Author source checks show omitted on_lockfailure is provider DEFAULT, not
universal poweroff. Root accepts fixed normalization stock_default_no_respawn
only for the selected stocklibvirt10 nop/lockd/sanlock source profile: nop inert,
lockd owner/lease cleanup has no guest creation, official sanlock default kills
domain on lost lock. Do not assert which manager is actually installed or rename
this to an observed action. Explicit restart remains outside this profile; raw
pause/nonoff after a sent request is UNKNOWN. Installed/vendor drivers and
external hooks remain Task7 deployment qualification. No caller profile boolean
or physical settlement inferred from the enum. Keep source links and the failed
raw sanlock cache fetch limitation in report; primary sanlock docs are evidence,
not a claim raw source was fetched or runtime tested.

## Ordinary sibling source proof for stop-only

Root does not require a new ordinary-backend-to-CI adapter in this stop unit:
stop connects/rebuilds/disconnects no ordinary backend. Require exact frontend
identity set and current BDM UUID/target/device/category binding, protected full
normalized live/persistent backend fingerprints, recheck at relevant native
boundaries and final unchanged BDM/attachment/CI. Keep the actual strict managed
LUN identity proof. Do not fabricate startup connect receipts or apply its
block-only source validator to ordinary RBD/NFS/encrypted siblings. Actual new
backend-to-CI use proof remains mandatory in start/rebuild consumers.

## Stop CPU inputs avoid lazy NUMA migration writes

Root verified InstanceNUMATopology.obj_from_db_obj may persist legacy cpuset or
unversioned migrations via instance_extra_update_by_uuid. Use a fixed protected
raw-NUMA inputs receipt read under current owner, pure current-version OVO
reconstruction, then assign in memory before CPU planning. No ordinary lazy DB
loader or general migration writer in preflight. Validate exact expected object
name/namespace/version/data; report supported current schemas.

When CPU management is disabled, derive/seal actual disabled no-op without a
lazy NUMA read, so legacy NUMA does not create a new stop prohibition. Absent raw
NUMA is no-op. When enabled and needed schema is legacy/unknown, refuse before
power rather than write an opportunistic migration. Test actual migration hooks
remain uncalled, negative enabled/legacy and positive disabled/legacy. This does
not authorize a schema migration, generic values patcher or physical CPU action.
