### Spec Compliance

- ❌ Issues found: the planner accepts an existing allocation whose disk has changed from `lun` to ordinary `disk`, and ignores differences in PCI `multifunction` between live and persistent XML. Both violate the requested strict identity/topology agreement before mutation (`nova/virt/libvirt/lun_topology.py:278-287`, `:210-217`, `:223-233`).
- ⚠️ Cannot verify from this task diff: coordinator intent/dispatch/fencing, atomic admission and lifecycle ownership, safe detach/recovery, migration qualification, cross-cell rejection, and end-to-end disabled-by-default admission. These remain subsequent-task gates. The guest lookup deliberately restores existing topology independently of the admission flag (`nova/virt/libvirt/driver.py:7632-7643`).
- ⚠️ Reported local tests cannot establish SAN, QEMU, guest or HA acceptance; the two socket-bound serial-console cases and full project checks remain unverified as disclosed in `task-2-report.md`, Verification and Limits sections.

### Strengths

- The managed guest is built once, its complete frontend is serialized before connecting volumes, placeholders are replaced, and final serialization validates the completed guest (`nova/virt/libvirt/driver.py:7801-7818`). Boot order and IOMMU are explicitly transferred; `_get_volume_config` already applies the real backend cache policy (`driver.py:2208-2216`, `:7807-7809`).
- Planning copies its input; release preserves controllers and removes only the confirmed allocation descriptor (`nova/virt/libvirt/lun_topology.py:266-272`, `:484-498`).
- LUN blockio suppression is scoped to `source_device == 'lun'`, preserving ordinary disk behavior (`nova/virt/libvirt/config.py:1372-1380`). Explicit SCSI tuples preserve legacy behavior when absent (`nova/virt/libvirt/volume/volume.py:108-128`).
- Stored JSON fields match the consumer object/DB contract; no additional top-level persistence field is required (`nova/objects/lun_hotplug.py:66-83`, `nova/db/main/lun_hotplug.py:179-270`).

### Issues

#### Critical (Must Fix)

- None found in this task scope.

#### Important (Should Fix)

1. **Validate the existing allocation's device kind and bus before accepting it.** `nova/virt/libvirt/lun_topology.py:278-287` checks only disk identity prefix, alias and the numeric drive address. Immediately after the first attach, `preserved_devices` contains the pre-attach snapshot (`:272`), so the newly allocated LUN has no preserved shape against which to compare. Replacing its live/persistent frontend with `device="disk"` at the same alias and tuple is therefore accepted on the next plan. This contradicts `apply_config`, which requires `source_device == 'lun'` and `target_bus == 'scsi'` (`:460-462`), and lets a new operation proceed despite managed-device drift. Require the matched snapshot's shape to identify a SCSI LUN (and reject incompatible allocation/controller relationships) before returning a new plan. Add a regression using the topology returned by the first plan, without artificially pre-populating its new disk descriptor.
2. **Compare meaningful PCI address attributes, not only BDF.** `nova/virt/libvirt/lun_topology.py:210-217` uses `_address` (`:81-108`) for equality, which drops `multifunction`. `_port_signature` also replaces the entire address attribute dictionary with its normalized BDF (`:223-233`). Thus identical BDFs with `multifunction="on"` live and `multifunction="off"` persistent pass strict agreement. This attribute controls PCI function topology and is explicitly retained in saved XML, so silently discarding it during comparison is inconsistent with conservative topology validation. Compare a normalized full address descriptor, separating numeric address occupancy from topology equality; preserve and compare supported nonnumeric attributes or reject unknown ones. Cover both ordinary PCI devices and controller descriptors.

#### Minor (Nice to Have)

- The focused probe emits the runner's macOS/VSBD notices, and optional tpool mode intentionally emits another notice (`validation/run-unit.py:63-64`). These are disclosed environmental qualification limits rather than clean native Linux test output; retain that distinction in completion claims.

### Checks performed

- Read the packaged diff; its initial tool output was truncated, so the omitted test/driver/planner portions were read from the same diff package. No changed source file was reread for general review and no Git commands or passed suites were rerun.
- Named risk: deferred replacement might lose configured cache policy. Checked `_get_volume_config` and `_set_cache_mode` (`driver.py:709-740`, `:2208-2216`); the real backend policy is applied, so no finding.
- Named risk: planner JSON shape might not match durable consumer schema. Checked `InstanceLunTopology` and DB topology validation (`nova/objects/lun_hotplug.py:25-83`, `nova/db/main/lun_hotplug.py:179-270`); the shape matches.
- Ran only two new, focused probes in `/tmp/task2_review_probe.py`, using `PYTHONPATH=/tmp PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py task2_review_probe`. Exit 1: both expected `LunHotplugConflict` assertions failed because planning accepted the incompatible input. No native I/O, production changes, existing-suite reruns or source modifications were performed.

### Assessment

**Task quality:** Needs fixes.

**Reasoning:** The one-build restoration approach and conservative occupancy handling are well structured, but two reproduced validation gaps allow incompatible topology through the planner. Fix those gaps and add focused regressions before approving Task 2; later coordinator/lifecycle acceptance remains separate.
