# Historical addressless metadata source inventory

Root read-only lookup 2026-11-19 after current producer selectorv3. This is
source context for the existing required row, not an implementation release.

The actual original _build_disk_metadata selects the tagged BDM by target_dev
and sets DiskMetadata.serial to its current volume UUID. The larger producer
_build_device_metadata reads current BDMs and live Guest XML. Original attach
rebuilds/saves that metadata. In contrast, manager._do_swap_volume updates BDM
and connection_info but does not rebuild device metadata. The selected private
SwapCall also leaves InstanceExtra.device_metadata unchanged. Thus a genuine
old metadata UUID can survive a successful swap; Guest serial is independent.

Current evidence cannot retroactively authenticate such metadata:

- ordinary_nvme_swap request v1 retains old/new volume, BDM, target, attachment
  and call footprint; correlation v1 retains old attachment/protocol. Neither
  snapshots selected DiskMetadata or its exact bus/tag association.
- SwapCall.switch_guest constructs actual before config/live, validates the
  original selected source/target through ordinary_swap_xml.Proof and saves
  proof.serial. Output v3 records current BDM/attachment/target and original
  nullable Guest serial, plus NFS output. It has no metadata lineage field.
- DB _transition locks current Instance, journal and BDM, validates the exact
  original binding and atomically saves changed BDM plus confirmed receipt.
  It does not lock/read/merge InstanceExtra.device_metadata for this operation.
- current_frontend_reference scans retained journal history, requires confirmed
  same host/cell/project and current BDM/attachment/target relation, then returns
  the current frontend reference. check_frontend_reference revalidates that
  exact saved record/grant. Neither proves an old metadata UUID belongs to it.
- Existing detach obtains current metadata, captures selector against fresh
  config/live and seals fixed intent with frontend history revalidation. Current
  UUID selectorv2/v3 correctly rejects historical UUIDs without a producer proof.

Any supported forward lineage needs a concrete producer under the existing
owner, an immutable exact original metadata/binding association before relevant
effects, and atomic current selected-entry validation when BDM/receipt commit.
Later consumers must validate retained proof against the actual current binding
and their whole selected metadata entry. Tag/old UUID/Guest serial alone are not
an authority. Preserve unrelated NIC/peer changes and old record readability;
do not promote old output v1-v3 into a newly invented proof. Same-cell migration,
attachment replacement, offload and restore need their own actual producer
integration in5e3/5f/5g. These dependencies are not closed by selector support.

Design comparison requested from sole author before choosing implementation:
an immutable original metadata association versus a selected-entry serial
refresh in the same guarded BDM/receipt commit. The latter may keep later
consumers on current selectors and avoid a new lineage chain. Source anchor:
_build_disk_metadata explicitly documents serial as the BDM.volume_id used for
detach cleanup, independently from Guest serial. Either approach must bind a
real current original entry, preserve bus/tag/all unrelated metadata and reject
unproven historical rows. This comparison does not authorize both mechanisms
or a change to Guest XML/serial. Existing write_volume_detach_state supplies a
selected-entry merge example; the new producer still needs its own exact
transaction order and sealed inputs, not arbitrary reuse of an effect grant.
