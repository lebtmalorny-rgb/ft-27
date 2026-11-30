# Task 3b — strict native adapter and whole-LUN identity

This second sequential unit of Task 3 provides the libvirt/storage primitives
for the coordinator. It must not expose an unjournaled public hotplug workflow.
Use the reviewed Task2 topology API and Task3a effect-intent contract.

## Native adapter

- Add `nova/virt/libvirt/lun_hotplug.py` with a small adapter using the existing
  LibvirtDriver and Guest. Expose read-only preflight/observation separately
  from native mutation methods. Document precise signatures for the coordinator.
- Preflight requires the real domain UUID, KVM x86_64, RUNNING (not PAUSED),
  persistent domain and known supported machine/topology. Read live and inactive
  XML strictly. Do not use helpers that swallow XML errors as absence.
- Plan controller/disk config with durable aliases and exact saved addresses.
  Issue live and config changes as separate single native calls, with exactly
  one VIR_DOMAIN_AFFECT flag. Never use legacy attach_volume, _detach_with_retry,
  blanket persistent+live mutation, VM power calls or controller hot-unplug.
- Observations verify the intended device kind, alias, controller model,
  address, and disk source identity in the requested XML. Distinguish absence,
  matching presence, mismatch and inability to read. No generic exception may
  become absent/success. A read-only wait for actual live disk absence may poll
  XML with a bounded deadline; it may never repeat the detach effect. A lost
  libvirt event alone is not failure if strict XML proves absence.
- Expose connect/disconnect primitives via existing Nova/os-brick volume driver
  calls. Reject unsupported protocol/encryption before connect. Do not add an
  exception cleanup path. The coordinator alone decides when disconnect is
  allowed after proved live AND persistent absence. Disk config must be a raw
  block SCSI LUN with the standard volume alias, no serial/blockio, exact saved
  SCSI tuple and backend cache policy.
- Give the coordinator enough read-only information to seal each effect before
  invocation and verify its immutable references/hashes before execution.
  Connection-info credentials remain in the existing protected BDM contract;
  topology and safe observation payloads must contain neither credentials nor
  arbitrary host paths. Do not log sensitive XML or connection dictionaries.

## Read-only device identity

- Add `nova/privsep/lun_hotplug.py` if needed. The privileged entry point only
  reads filesystem/sysfs metadata and, for device-mapper nodes, uses a narrowly
  scoped read-only DM_TABLE_STATUS ioctl to verify the actual target type. It
  must not request table/key data, log raw buffers or issue mutating ioctls. It
  accepts an internally derived connected
  device path and expected FC/iSCSI connection identity, not a tenant host path.
  Reject non-block files, loop, partitions, LVM, dm-crypt, unknown stacked
  devices, non-SCSI and unrelated transports. Never write to the device/sysfs.
- Verify block major/minor via stat and sysfs, whole-device status, SCSI device
  type, target identity and LUN. FC WWPN+LUN and iSCSI IQN+LUN must match Cinder's
  actual connection data (including parallel target lists). A plausible sdX
  name or volume UUID is not proof of identity.
- Multipath is allowed only for a genuine dm-multipath node whose slaves all
  identify the same whole supported LUN/WWID and each corresponds to an allowed
  target path. Reject a mixed/ambiguous slave set. Normalize sysfs vs udev WWID
  representations, rather than comparing `naa.X` to `mpath-3X` literally.
  An mpath UUID prefix alone is insufficient target-type evidence; validate the
  actual kernel device-mapper target using the read-only status query above.
- A predeclared WWID is not always in connection_info. Derive it from verified
  actual SCSI identity on first connection and return it as durable allocation
  metadata; compare the saved WWID on subsequent connects. Do not invent WWID
  from volume UUID or accept any arbitrary path merely because os-brick returned
  it. Read/identity uncertainty is an explicit unsupported/unknown result.
- Test with realistic temporary sysfs trees and block-stat doubles: valid FC,
  iSCSI and multipath; wrong target/LUN/WWID; partitions and other device-mapper
  targets; mixed slaves; disappearing/unreadable metadata. No root device I/O.

## Source and integration notes

- `Guest.get_disk()` catches XML exceptions as None; `get_all_devices()` also
  suppresses read failures; `get_device_by_alias()` ignores its persistent flag.
  Use strict `get_xml_desc(dump_inactive=...)` and explicit parsing instead.
- `Guest.attach_device`/`detach_device` already expose separate flags. The
  legacy LibvirtDriver attach exception path disconnects; never call it here.
- Task2: `plan`, `apply_config`, `restore_xml`, `release_allocation`, ManagedGuest
  and DeferredVolume; see task-2-report.md for exact contracts. Runtime adapter
  must retain the single-build pre-connect topology validation invariant.
- Machine follow-up pins saved canonical type when metadata has compatible
  pc/q35 alias or no explicit type; it rejects explicit version/family drift and
  validates target support. `_get_volume_config(..., image_meta=None)` now has
  an optional metadata override so managed callers use the same copied/pinned
  metadata for backend SEV validation as for full guest construction. Use the
  same canonical metadata contract in the new runtime adapter.
- Local os-brick LinuxSCSI.get_sysfs_wwid documents sysfs prefix normalization.
  Primary references checked during preparation:
  https://github.com/openstack/os-brick/blob/master/os_brick/initiator/linuxscsi.py
  https://www.kernel.org/doc/html/latest/scsi/scsi_fc_transport.html
  https://www.ibm.com/docs/en/linux-on-systems?topic=devices-mapping-sysfs-representations
  https://github.com/open-iscsi/open-iscsi/blob/master/usr/iscsi_sysfs.c
  Validate exact installed/baseline behavior; these links are not runtime proof.
- Local tests use validation/run-unit.py. For fake libvirt only, explicit
  NOVA_UNIT_SYNC_TPOOL=1 bypasses prohibited localhost bind. Linux/real sysfs,
  QEMU/SAN/asynchronous behavior remain unverified.

## Delivery

TDD: meaningful failing tests before each behavior; green tests plus directly
affected regression selections once. Commit scoped files. Report exact adapter
interfaces, red/green commands/output, self-review and qualification limits in
task-3b-report.md beside this brief. Return status/commits/tests/concerns only.
No child agents. No feature flag/RPC/coordinator here; these are Task 3c.
