# Task5c bounded source notes: managed regeneration identity

Read-only root inspection on2026-11-12 at accepted e813a94, while5a2 storage
implementation is in progress. These notes supplement task-5-preparation.md;
they do not release source or replace later5c/5g implementation/review.

Concrete current seams in nova/virt/libvirt/driver.py:

* `_get_guest_config`7624+ loads InstanceLunTopology, pins image metadata and
  builds one ManagedGuest with deferred volume placeholders. At7811+ it validates
  all frontend XML before the first storage effect, then connects each volume,
  obtains backend config, replaces the placeholder, and saves CI. It currently
  does not recheck the saved allocation WWID/current BDM and Cinder attachment
  against the actual resulting physical device before using that backend. The
  later shared5c hook must run before domain use and account for the CI save
  under lifecycle authority. Preserve one whole-guest build and existing
  frontend validation, boot order, device address and IOMMU propagation.
* `pre_live_migration`11800+ directly loops over BDI and `_connect_volume`
  before plugging VIFs; it does not necessarily pass through the regeneration
  loop first.5g must consume the same managed-LUN identity contract here, with
  destination-specific authority/capability preflight before source effects.
  A hook only in `_get_guest_config` cannot cover this direct connection path.
* `_connect_volume`2115+ is shared: connector then encryptor, with legacy
  disconnect rollback on encryption failure.5a2 owns bounded ordinary scoped
  adapters;5e/5f/5g must supply lifecycle authority instead of invoking an
  untracked fallback for managed guests. New LUNs themselves exclude encryption.
* Other `_connect_volume` sites2379/2505 are existing attach/swap storage paths
  assigned to5a2. `_create_domain_setup_lxc`8287 is LXC root setup, outside the
  accepted KVMx86 LUN target; do not expand this feature into LXC support.

Required actual outcome tests later: a changed host path resolving to the exact
saved whole-device WWID is accepted; a different WWID, mismatched attachment/BDM,
wrong protocol/target or missing physical identity yields zero domain launch /
migration use, without claiming that path equality establishes identity. Current
new backend connections remain real effects and need retained authority and
unknown-outcome handling; fresh XML alone cannot settle those calls. Target
preflight is distinct from source RUNNING admission and cannot require an
existing target domain or perform an early connect.

No source/test changes or test/native/cloud action in this inspection. Line
numbers are evidence for this baseline and may move during5a2; use the named
methods. Native hardware and complete lifecycle integration remain unverified.

## Bounded target-trait integration notes

Additional read-only named-seam inspection on the same working branch:

* `ComputeDriver.capabilities_as_traits`1279+ emits only capabilities present
  in CAPABILITY_TRAITS_MAP. The current `supports_lun_hotplug` boolean alone
  does not publish the required custom Placement trait. Do not mistake this
  flag for full target/rollout qualification.
* ResourceTracker `_get_traits`1220+ merges driver-owned capability traits and
  removes one when reported false. The provider update1304+ deliberately
  preserves unrelated externally managed custom traits. The new exact owned
  trait needs both add and removal semantics, including stale prior reporting;
  never clear all custom traits or let the new-attach enable flag disable
  completed-topology restoration capability.
* Existing scheduler filters add trusted constraints using
  `request_spec.root_required.add(...)` (for example ephemeral encryption430+);
  the property uses existing request_level_params, avoiding mutation of a
  shared Flavor.extra_specs or image. ALL_REQUEST_FILTERS dispatches these
  before Placement. New constraints must come from authoritative cell topology
  and admitted lifecycle intent, with correct cell context/OVO path; a global
  scheduler context cannot be assumed to address the source cell table.
* Placement selection alone does not protect forced/direct/alternate targets.
  Keep the already-required receiving service/RPC contract and target-native
  preflight before source effects or destination storage/native work. No new
  trait name/version is frozen by these notes; later5c release owns that
  explicit compatible contract and final closure validation.

No test suites or source edits were performed for these notes.
