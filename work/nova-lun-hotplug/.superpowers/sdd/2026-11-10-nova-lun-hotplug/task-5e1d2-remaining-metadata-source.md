# Read-only remaining tagged-disk metadata inventory

Root read 2026-11-19 while the sole author implements the released mapped-cell
delete refusal. This note is not a release or a new priority; it preserves a
bounded lookup for the existing after1458 metadata compatibility row.

Current ordinary_frontend_metadata selectorv1 is PCI address/tag; selectorv2
is current-volume UUID/tag with exact SCSIDeviceBus and empty bus data. The
existing actual receiving controls1459-1465 cover current-produced SCSI metadata,
including old/nullable Guest serial; they explicitly reject historical UUID
metadata. No historical, IDE/USB, offloaded or migration-lineage closure follows.

Current Nova producer sources:

- LibvirtDriver._build_disk_metadata13703 looks up the tagged BDM by target_dev,
  sets DiskMetadata.serial to that BDM's current volume_id and tags to its tag,
  then uses _prepare_device_bus. Guest serial is not the metadata identifier.
- _prepare_device_bus13654 selects PCI first when the parsed address is PCI;
  otherwise target_bus scsi/ide/usb selects SCSIDeviceBus/IDEDeviceBus/USBDeviceBus.
  Address is populated only when device_addr.format_address returns a value.
- config.LibvirtConfigGuestDeviceAddress.parse_dom1832 only constructs PCI or
  drive objects; other address types return None. Drive.format_address1885
  returns None. Consequently the actual current IDE drive producer yields empty
  IDE bus data; current USB parsing likewise has no device_addr and yields empty
  USB bus data. Do not fabricate a persisted drive/USB address for the metadata.
- These bus classes and DiskMetadata are version1.0 in
  objects/virt_device_metadata.py. USB/IDE address fields exist in their schemas,
  which does not prove the current libvirt producer actually populated them.
- lun_topology._address107 and _semantic_address138 preserve full XML address
  identity separately. ordinary_xml.disk_alias184 has explicit drive-bus rules
  for ide/sata/scsi/fdc and a virtio rule; it supplies no USB disk rule here.
  Supporting a metadata selector alone therefore cannot prove full USB native
  detach/descriptor compatibility. Reuse actual producer/receiver proofs.

The alias limitation above is contextual: ordinary_xml._runtime_aliases only
uses device_alias to remove a newly observed generated alias when requested XML
had none. Absence of a USB rule is not a universal rejection of an existing
explicit USB alias already retained in both observations/baseline. Check the
actual receiving path. An already-stopped IDE positive also does not establish
running IDE hot-unplug support; it must not add an automatic power transition.

Historical addressless metadata is a distinct lineage problem. A prior volume
UUID or tag alone cannot safely identify the current disk after attachment
replacement/reuse; no heuristic fallback or retrospective receipt upgrade is
released. Current producer compatibility, historical lineage and offloaded
metadata must remain distinct required rows in the final matrix.
