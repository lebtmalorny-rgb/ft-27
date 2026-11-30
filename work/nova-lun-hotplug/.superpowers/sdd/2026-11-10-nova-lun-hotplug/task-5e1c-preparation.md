# Task5e1c preparation — effects-free configuration and local firmware

PREPARATION ONLY. No source release or test claims.5e1a remains sole source owner.
This supplements original5e1 requirements and5d final handoff for the later
bounded preparation/readiness/boot-overlay unit; final BASE/interfaces at release.

Root checked actual builder call chain: _get_guest_config creates full guest,
includes _conf_non_lxc and _create_serial_consoles; the latter calls
serial_console.acquire_port before final managed full-layout compatibility. The
builder also sets instance.vcpu_model in memory. _get_guest_xml sanitizes debug
message then calls this builder and serializes it. Existing deferred volumes
avoid early connect, but do not make the full builder effects-free.

Existing lun_boot.require_local_resources currently checks saved boot origin
against instance/host/node, not loader/NVRAM readiness or ownership. prepare_guest
can reuse saved NVRAM path for matching template. That source binding is useful
configuration evidence, not a claim that files exist/access/ownership are safe.

Later unit must use a concrete prepare/finalize seam for this actual builder:
assemble once, preserve full device addresses with effect-free placeholders or
protected existing resources, validate the full frontend before allocation or
storage work, then materialize the confirmed resources in the same prepared
object. No double whole-guest build or escaped placeholders. Preserve current
startup/target/ordinary crypto consumers using accepted5e1a accessors. Choose the
minimum actual code extension; no generic resource/workflow engine.

Qualified same-host firmware readiness must bind saved current boot descriptor,
source instance/host/node and actual immutable loader/config identity, existing
mutable NVRAM path/format/template/access/ownership to the current winning
operation. Never hash mutable NVRAM contents as immutable identity or overwrite
it in read-only preflight. BIOS and same-host UEFI positives required. Cross-host
relocation/resources belong5e3/f/g/h; exact fields cannot be substituted by a
caller boolean or matching origin/path. Read existing5d final handoff.

Finite desired boot overlay consumes authoritative captured PVS policy receipt
and complete device/BDM identities, distinguishes no pending policy from explicit
clear, and keeps current accepted XML separate from future policy. This unit may
prepare/validate typed overlay, while actual lifecycle finish publication belongs
the effectful start/reboot continuation. No public power success from a prepared
config. Main5e1b-e requirements remain; these are concrete known seams, not a
new additional design or authorization question.

New concrete handoff from5e1b: lazy InstanceNUMATopology.obj_from_db_obj can persist legacy migrations during a read. Stop adds a fixed raw-input receipt/pure current-schema reconstruction; later effects-free builder must consume final accepted equivalent before touching instance.numa_topology, not trigger the ordinary lazy writer from a private clone. Check other actually reached lazy properties for this same named first-effect risk, without broad unrelated migration work.
