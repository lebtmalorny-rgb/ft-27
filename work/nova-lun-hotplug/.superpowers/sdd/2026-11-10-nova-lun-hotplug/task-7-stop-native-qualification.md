# Task7 gate — local stop native provider and writer exclusion

Source preparation only, not a tested deployment. Read task-5e1b-boundary-preparation.md and task-5e1b-decisions.md for exact source links and resolved
semantics. The bounded implementation must later be tested with real providers.

- Source-profile evidence is libvirt10.0.0/QEMU8.2.0 KVM/x86. Record actual installed
  distro/vendor builds and verify relevant paths or qualification before claiming
  compatibility; a newer version number alone is not the same proof.
- Record normalized actual domain lifecycle/autostart/lockfailure/watchdog policies.
  Default on_reboot=restart is allowed only under qualified same-QEMU reset behavior;
  any possible respawn/other writer during precheck→send→completion invalidates the
  original I/O-lifetime proof. Never rewrite guest policy to make a test pass.
- Existing UUID lock/journal coordinates participating Nova paths. Qualification
  must exclude other privileged libvirt clients, HA/automation, autostart/restart,
  older executors and delayed queued lifecycle requests across the operation.
  Upgrade all writers and drain/account old queues. This is not an etcd-lease
  fencing proof or a tenant/admin assertion that an unknown effect did not occur.
- A retained virDomainPtr resolves UUID; Guest.id may be cached. Verify fresh
  server/live identity and connection continuity. Real raw SHUTOFF plus inactive
  is required; Nova SHUTDOWN collapses 'shutting down' and 'shut off'.
- Test actual clean request success, delayed/unobserved request, exact explicit
  destroy, acknowledged response loss/worker delay, replacement QEMU, connection
  loss, qualified no-send already-off/configuredtimeout0/no-method. Count sends.
  Current state after UNKNOWN never authorizes replay or late success.
- Exercise serial release after confirmed stop; CPU disabled/known best-effort/
  uncertain privsep outcomes; NFS/Ceph supported shared/last reference unmount and
  restart reconstruction. No serial/CPU/share uncertainty may silently finish.
- Process lifetime termination is not SCSI/HBA/SAN cache durability or guest data
  consistency proof. Keep real storage/guest tests and repeated HA/migration
  qualification separate from the unit fake-peer/SQLite evidence.

All above remain unexecuted here. No Linux/libvirt/QEMU/sysfs/power/fencing/cloud
commands were run by this preparation. Feature flags remain defaultfalse. These
are release/qualification gates, not excuses to omit required positive code.

Omitted on_lockfailure is provider DEFAULT. Implementation may normalize to fixed stock_default_no_respawn under source-qualified stocklibvirt10 nop/lockd/sanlock; this neither identifies the active manager nor proves a poweroff outcome. Verify actual installed/vendor driver and external hooks; explicit restart stays unsupported by that profile, raw nonoff/paused outcome is not terminal proof.
