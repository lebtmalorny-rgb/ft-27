# Task 3c1 review — d983931..fd78ed1

## Spec compliance

**Verdict: Issues found.** Two Important gaps remain: managed inactive disk descriptors are not checked by readiness, and inventory can perform unbounded directory reads through reused helpers. Otherwise the diff implements the requested read-only observation/configuration/RPC unit without introducing an execute placeholder or tenant endpoint.

**Code-quality verdict: Needs fixes.** No Critical issue found in this scoped diff. The additional focused readiness reproducer confirms an actual false-ready result; the bounding gap follows directly from the helper call chain.

## Strengths

- `nova/privsep/lun_hotplug.py:240–385`: inventory does not rely on the saved `/dev` name, checks supported transport identity against the original allowlist and saved WWID, includes empty matching multipath maps, compares two snapshots, and returns only a fixed state. Read failures are not converted into absence.
- `nova/virt/libvirt/lun_hotplug.py:310–352`: connected observation additionally uses the existing whole-device inspector, rejects broadened connection authorization, and keeps observed paths separate from `authorized_paths` and the protected connection hash.
- `nova/virt/libvirt/lun_hotplug.py:258–291`: detach preflight verifies the source in each XML scope against whole-device identity and captures exact XML hashes without issuing a detach.
- `nova/compute/manager.py:7314–7340`, `nova/compute/rpcapi.py:820–832`: preflight reloads the actual instance, rejects host/project/state disagreement, only treats named topology-not-found as unmanaged, and uses RPC 6.6 without fallback. The contract version rejects booleans and floats.
- `nova/conf/compute.py:750–768`, `nova/virt/libvirt/driver.py:445`, `nova/objects/service.py:34`: disabled-by-default admission, empty UUID allowlist, independently available driver capability, and service version 70 are present.
- `nova/tests/unit/volume/test_cinder.py:1389–1415`: the HTTP401 test uses a refresh-capable auth plugin and includes a legacy retry/token-refresh control, so the once-only behavior is not established with an inert authentication mock.

## Issues

### Critical

None identified in the scoped change.

### Important

1. **Readiness accepts incompatible inactive managed disk descriptors.** `nova/virt/libvirt/lun_hotplug.py:208–244` compares live/inactive data using the topology-oriented `_same_devices`, then constructs `nodes` only from live XML at line 226 and runs `_descriptor` only on those nodes. The reused `nova/virt/libvirt/lun_topology.py:63–84` `_shape` deliberately removes a disk's backend `type` and does not include its `source` or `driver`; `_same_device` at lines 241–247 consequently cannot establish the requested strict disk-descriptor agreement. A live managed block LUN and an inactive managed disk changed to `type="file"` with a file source pass readiness. This makes the advertised read-only readiness contract weaker than the task requires and allows future consumers to treat an incompatible persistent frontend as ready. Validate managed disk/controller descriptors in both scopes and compare their safe semantic descriptors; source paths can differ only where the required protected whole-device identity proof permits it. Add an explicit inactive block/file and raw/non-raw descriptor regression. The stronger checks already in `detach_preflight` do not fix consumers of `readiness` itself.

   **Evidence:** one focused test built from `NativeAdapterTest.installed_disk`, changed only the managed inactive disk to `type="file"`/`source file=...`, and expected `LunHotplugConflict`. Exit 1, one failure: `NativeAdapter.readiness` returned `{'version': 1, 'machine': ...}`. No native effect was issued.

2. **The inventory limit is bypassed in the helper call chain.** New `nova/privsep/lun_hotplug.py:315` invokes `_scsi` before the later bounded per-block enumeration; `_scsi` at lines 93–96 invokes `_whole` and materializes `list((node / 'slaves').iterdir())`. `_whole` at lines 82–84 materializes every directory entry in a set. New line 346 also calls `_whole` after a bounded scan, allowing a changed directory to be consumed unboundedly on the next read. Thus `_INVENTORY_LIMIT` does not bound all inventory directory reads, contrary to the brief and the report's “every enumerated directory” claim. A relevant block node with more than the limit is fully consumed before UNKNOWN, and a large slave iterator is fully consumed even though one slave already proves this is not a supported direct path. Route these helper reads through the bounded iterator or provide explicitly bounded observation variants; stop the direct-path slave check after the first entry. Add a regression exercising the complete `_connection_snapshot`/helper chain, rather than only `_inventory_names`.

   **Evidence:** the new test at `nova/tests/unit/privsep/test_lun_hotplug.py:191–205` checks the bounded helper in isolation and does not exercise either bypass. Static call-chain evidence is sufficient; no broad suite rerun was made for this finding.

### Minor

- **Validation output is not pristine.** `task-3c1-report.md`, “TDD and validation”, explicitly retains harness notices and pbr/distutils/oslo_concurrency deprecation warnings. The focused reviewer test also emitted existing policy deprecation/default-rule warnings. These do not establish a new production defect, but should be tracked as baseline validation noise and not presented as warning-free evidence. The report already discloses this limitation accurately.

## Unresolved cross-task dependencies

- **Task 3c2/3c3:** admission, one durable active operation, atomic ownership/revision updates, host-shared executor exclusion, intent persistence before effects, and non-replay of DISPATCHED/UNKNOWN effects are not implemented by this read-only unit. Check these in the actual executors; `nova/compute/manager.py:7314` deliberately does not claim or dispatch work.
- **Task 3c2/3c3:** actual BDM/Cinder attachment ownership and the original sealed connection authorization must be reloaded and checked by the coordinator. `nova/virt/libvirt/lun_hotplug.py:258–291` accepts protected internal references and checks only that an attachment ID is present; it does not independently authenticate that attachment. `observe_connected` returns a hash/identity, but the caller must durably persist derived CI/WWID before QEMU use.
- **Task 3c3/Task 6:** retained transport/BDM/attachment while QEMU may use the disk, interrupted live/config detach handling, safe restoration when admission is disabled, and settlement of unresolved earlier effects cannot be verified from this diff. `nova/privsep/lun_hotplug.py:377–385` explicitly makes ABSENT a point-in-time observation, not fencing or settlement.
- **Task 4:** tenant authorization, project/volume/attachment/type/encryption/multiattach admission checks and public old disk/cdrom behavior remain outside this internal preflight unit. The default config and capability separation are verified here; full old API compatibility is not established by this task-scoped review.
- **Native qualification:** Linux sysfs/DM ABI behavior, SAN lifecycle, QEMU/libvirt/guest behavior and HA are not proven by these temporary-layout/native-double tests. The conservative unsupported-SCSI classification remains a qualification limit, not an inferred absence.

## Review checks and evidence scope

- Read the task brief, implementation report, and complete supplied two-commit diff once. Did not run git commands, deploy, or change implementation/tests.
- Focused outside-diff check for **unsafe absence/bounds**: inspected existing `_read`, `_whole`, `_scsi`, `_inspect` and normalization/DM helpers to assess the new inventory's reuse. This exposed Important issue 2.
- Focused outside-diff check for **live/inactive descriptor agreement**: inspected `lun_topology._shape/_snapshot/_same_device/_same_devices/_same_ports` and the existing `_descriptor/disk_config` contracts. This exposed Important issue 1. Existing fixture setup and `validation/run-unit.py` were read only to construct its focused reproducer.
- Existing reported 910-test regression and later 9-test strict-version evidence were not rerun. One additional readiness case used the existing local bootstrap, `NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -`, and the original test fixture. The first invocation had a reviewer test API error (`assertRaises` used as a context manager); after correcting only that invocation, the single case failed because readiness returned success. Neither run is a native acceptance test.
- Only this requested review document was written. No child agents were used.

## Assessment

**Spec compliance: Needs fixes. Code quality: Needs fixes.** Correct the two Important gaps and add focused regressions before accepting Task 3c1. The read-only separation, authorization-versus-observation distinction, strict RPC gate and HTTP401 control are otherwise well aligned with the brief; remaining executor/recovery obligations are explicitly cross-task work.

## Exact focused reproducer

Executed from `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`; no test file was added:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python - <<'PY'
from pathlib import Path
import sys
harness = Path('validation/run-unit.py').resolve()
bootstrap = harness.read_text().rsplit('unittest.main(module=None, verbosity=2)', 1)[0]
exec(compile(bootstrap, str(harness), 'exec'), {'__file__': str(harness)})
import unittest
from lxml import etree
from nova import exception
from nova.tests.unit.virt.libvirt.test_lun_hotplug import NativeAdapterTest
class ReadinessReview(NativeAdapterTest):
    def test_inactive_managed_disk_type_must_match(self):
        topology, allocation, config = self.installed_disk()
        live = self.domain.XMLDesc.return_value
        root = etree.fromstring(live.encode())
        disk = next(n for n in root.find('devices') if n.find('alias') is not None and n.find('alias').get('name') == allocation['alias'])
        disk.set('type', 'file')
        source = disk.find('source')
        source.attrib.clear()
        source.set('file', '/var/lib/nova/instances/other.img')
        inactive = etree.tostring(root, encoding='unicode')
        self.domain.XMLDesc.side_effect = lambda flags=0: live if flags == 0 else inactive
        self.assertRaises(exception.LunHotplugConflict, self.adapter.readiness, topology)
suite = unittest.TestSuite([ReadinessReview('test_inactive_managed_disk_type_must_match')])
result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(not result.wasSuccessful())
PY
```

Exit status: **1**. Relevant exact failure output (baseline policy logs omitted):

```text
testtools.matchers._impl.MismatchError: <bound method NativeAdapter.readiness of <nova.virt.libvirt.lun_hotplug.NativeAdapter object at 0x10f405810>> returned {'version': 1, 'machine': {'uuid': 'e43a1eaf-9dba-4e44-90c4-b98aff321cf0', 'domain_type': 'kvm', 'arch': 'x86_64', 'type': 'pc-i440fx-8.2', 'pci_controllers': ['<controller type="pci" index="0" model="pci-root"/>'], 'usb_controllers': []}}

----------------------------------------------------------------------
Ran 1 test in 0.348s

FAILED (failures=1)
```
