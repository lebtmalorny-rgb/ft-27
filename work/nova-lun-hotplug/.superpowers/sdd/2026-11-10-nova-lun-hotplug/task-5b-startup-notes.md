# Task5b targeted startup notes — preparation only

Read-only source audit against8a95a09 while5a1 owns source. No startup code
or tests changed. These notes supplement task-5-preparation.md, not a new
scope or acceptance shortcut. Actual implementation waits for reviewed5a2.

- ComputeManager.init_host (manager.py1602-1700) calls driver.init_host first,
  then obtains instances, registers events, runs _destroy_evacuated_instances,
  then _init_instance. Guarding only _init_instance misses earlier paths.
- LibvirtDriver.init_host (driver.py789-925) ultimately calls
  _register_all_undefined_instance_details (980-997). That method queries local
  instances and invokes _register_undefined_instance_details (999-1049), which
  fills missing image hardware system_metadata from defaults/current native
  config and calls instance.save.5a1 author was informed to include hardware-
  bearing system_metadata in its DB backstop;5b still must handle managed
  startup intentionally before this metadata writer. Do not broaden this into
  host CPU/mdev-policy changes unrelated to protected VM ownership.
- _init_instance (manager.py1064-1324) checks only its supplied instance.host
  at entry. It may complete deletion, clear build/rebuild/snapshot/resize task
  state, retry reboot/unpause/stop/start, plug VIFs, revert a crashed resize,
  reset live migration or resume guests. Managed/uncertain guard plus fresh
  ownership must precede each eligible effect under shared UUID exclusion;
  a stale supplied Instance is not authority. Ordinary unrelated startup
  behavior stays intact. Receipt recovery owns incomplete managed work.
- _resume_guests_state (1326-1346) gets current BDI, mounts shares and invokes
  driver.resume_state_on_host_boot; topology/identity validation and ownership
  must precede mounts/domain starts, not only the final driver call.
- _destroy_evacuated_instances (774-889) loads evacuation migrations in
  accepted/pre-migrating/done, then current network info and CURRENT instance
  BDI before driver.destroy. It separately removes source provider allocations
  and marks migration completed. Managed cleanup cannot pass destination BDI
  to source destroy. It needs protected source-specific references saved before
  handoff, actual source identity/generation and accounted cleanup; failures
  must not be converted into completed migration or release uncertainty.
  Existing automatic operational cleanup policy is not a fresh permission for
  hotplug recovery to power off a VM. Source boot fencing/ownership and pending
  remote storage settlement remain distinct proofs.

Existing libvirt host initialization itself does not prove daemon-external
libvirt autostart is disabled or old host I/O excluded. Native qualification
and Task6 host-epoch evidence must check those separately; do not claim a
Python startup guard prevents already-running external domains. No remote
inspection/power/service changes were made.
