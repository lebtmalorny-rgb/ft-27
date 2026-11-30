# Spec Compliance

**❌ Needs fixes.** The original I1 OS boot-state omission is corrected, including descriptor persistence and concrete restore/builder checks. Two new Important consumer/representation defects prevent acceptance of the correction: boot-ordered non-root LUN detach cannot complete its existing DB release transition (I2), and a boot disk backed by a non-volume BDM produces an association rejected by publication (I3).

**Quality verdict: Needs fixes.** No Critical finding. I2 is confirmed by the sole focused reviewer probe; I3 follows directly from the new capture/validation contract. No whole-task/whole-branch acceptance is asserted.

## Scope and complete coverage

Correction BASE `1c3cd50a62e62c05a92882af29dd296cd96c4b48` -> HEAD `4a84762d9a5df8c4991f04786edd46fe9ae3e779`, the exact supplied package boundary. Read the I1 review brief, actual `task-5d-fix-brief.md`, and the complete correction appendix of `task-5d-report.md` (385–end). Original binding global constraints and reviewer rubric remain applicable.

Read `.superpowers/sdd/review-1c3cd50..4a84762.diff` once to EOF: consecutive chunks1–380,381–760,761–1140,1141–1439, all15paths/732insertions/6deletions. Saved an IN PROGRESS coverage checkpoint before the focused probe. No diff regeneration, git commands, source/index/HEAD/branch writes, child agents, dependency changes or supplied-suite/style reruns. Only this ignored report was written. Root supplied exact HEAD/parent/clean verification.

## I1 closure and strengths

- **Original I1 mechanism closed in source:** `nova/virt/libvirt/lun_boot.py:41`, `:145`, `:174`, `:222` capture actual OS/per-device boot and supported loader/file-NVRAM configuration, compare scopes, and distinguish captured current state from future policy. `nova/virt/libvirt/lun_topology.py:307`, `:518`, `:610` now capture/check/rebuild it in adoption, restore and actual ManagedGuest serialization. The original live-hd/config-network discrepancy refuses, OS boot changes affect native evidence (`nova/virt/libvirt/lun_hotplug.py:257`), and missing schema2 boot is no longer an implicit BIOS observation.
- `nova/virt/libvirt/lun_boot.py:41`, `:304`: explicit versioned grammar refuses unsupported OS/root bootloader forms and ambiguous orders; schema1 is not reinterpreted as freshly observed boot state. No file IO or NVRAM content digest is introduced. Actual boot order is deliberately not equated to BDM.boot_index.
- `nova/db/main/lun_adoption.py:123`, `nova/db/main/lun_hotplug.py:190`: publication checks the saved descriptor against protected source bindings/origin and validates the nested representation before the atomic topology/receipt commit. Existing nested JSON OVO versions carry it without a needless new top-level object field; the existing service74/RPC6.10/mutation1.11/topology1.1 floor remains.
- `nova/virt/libvirt/driver.py:8148`, `nova/virt/libvirt/lun_boot.py:264`: actual generated configuration receives the boot preparation/check before deferred volume connections. The changed tests include same-host BIOS and UEFI preservation, changed-loader refusal, flagoff restore and explicit future-policy conflict rather than only synthetic helper assertions (`nova/tests/unit/virt/libvirt/test_driver.py:2901`).
- `nova/virt/libvirt/lun_boot.py:289`, `nova/virt/libvirt/lun_hotplug.py:752`: read-only target compatibility is separate from resource preparation. Existing actual use seams in `nova/compute/lun_startup.py:397`, `nova/compute/lun_target.py:254`, `nova/virt/libvirt/driver.py:12135` gate resource-bearing foreign-origin configurations before volume connection/use. This is an interim hold with a concrete later receipt handoff, not completed cross-host firmware support.
- `nova/tests/unit/compute/test_lun_adoption.py:428`, `:462`: publication/OVO/conductor and safe public projection tests retain internal NVRAM paths while excluding them from preview/status; actual per-device order changes affect digest, including the positive decimal02/2 control.

## Findings

### Critical

None identified in this correction scope.

### Important

**I2 — boot-ordered non-root LUN detach changes `machine.boot`, but the existing atomic allocation-release writer still forbids/persists no machine change.**

Changed references: `nova/virt/libvirt/lun_topology.py:688` and `nova/virt/libvirt/lun_boot.py:240`. Concrete consuming writer: `nova/db/main/lun_hotplug.py:871` (bounded outside-diff inspection); caller: `nova/compute/lun_hotplug.py:943`, `:1015`.

The new `release_allocation` removes the departing disk's boot entry and BDM association from `machine.boot`. Normal detach seals that full result as `released_topology`. However, `write_detach`'s `allocation_release` branch still accepts only `dict(before, allocations=remaining, preserved_devices=preserved)` and `_cas` persists only allocations/preserved_devices. Any non-root LUN with a saved native boot order therefore has a different machine descriptor in `after` and is rejected. This branch runs after the normal native detach, disconnect, attachment deletion and confirmed BDM destruction. It leaves the durable operation in reconciliation with the unreleased topology; weakening validation alone would also be wrong because the boot update must actually persist atomically.

The sole focused probe below adds native `<boot order="2">` to the existing integration fixture's non-root LUN and runs its normal HTTP-adopt/receipt/detach chain. Adoption succeeds, but its final expected succeeded assertion reports `needs_reconciliation`. Source tracing identifies the incompatible release transition above; the probe did not log every phase independently, so the ordering statement comes from the actual executor/writer code, not an invented runtime trace.

**Correction:** make the existing DB release contract validate the exact bounded expected release, including removal of only this disk's boot entry/association, and persist that permitted machine update in the same transaction/receipt. Preserve every other boot entry, firmware field, controller/address and association, plus CAS/owner/rollback guarantees. Add a real normal-detach positive for boot-ordered non-root LUNs (including remaining ordered devices), and a negative sealed unrelated-boot edit. Do not introduce a second detach engine or replay completed physical effects.

**I3 — matching non-volume BDMs are captured with `volume_id=None`, then rejected as invalid UUID associations.**

References: `nova/virt/libvirt/lun_boot.py:145` (`capture`), `:341` (`validate`), `nova/compute/lun_adoption.py:132` (all snapshot BDMs supplied), `nova/db/main/lun_adoption.py:123` and `nova/db/main/lun_hotplug.py:190` (publication validation).

`capture` associates every matching boot disk BDM by device_name and unconditionally copies `{uuid, volume_id}`. A protected image/local-root BDM can have `volume_id=None`. The new validator requires UUID values for both fields. Thus a guest with an ordinary local/image-backed root using per-device boot order can be previewed with a descriptor that cannot pass publication, even though its legacy LUN evidence is otherwise eligible. This contradicts the correction report's assertion that non-volume devices retain frontend identity and the requirement to preserve ordinary/root occupants. `check_bindings` does not cure this: None can match the protected BDM there, followed by the stricter validator's refusal.

**Correction:** define and implement one coherent association representation for non-volume boot BDMs (for example protected BDM UUID plus explicitly nullable volume_id with source/destination semantics validated), or deliberately retain only qualified stable frontend identity for that category while preserving the specified protection. Keep volume-backed associations strict. Ensure capture, DB validation, check_bindings, synthetic frontend and actual regeneration agree; add a local/image-root per-device boot positive through preview/publication/OVO/restore and negatives for ambiguous/rebound device association. This finding is static; no second probe was run.

### Minor

**M2 — canonical descriptor normalization is not consistently reflected in native inventory hashing.** `nova/virt/libvirt/lun_boot.py:95` normalizes explicit file-NVRAM `type=file` to the ordinary text-file form and normalizes timeout spellings, but `nova/virt/libvirt/lun_hotplug.py:257` hashes raw OS child attributes through `_normalized_device`, which only normalizes boot order (plus preexisting address/controller cases). Consequently semantically equal accepted forms can retain different inventory digests. This is conservative stale-preview rejection rather than unsafe publication. Align the documented semantic normalization and native digest for the supported adopted forms, or explicitly narrow the advertised digest normalization; preserve schema1/unsupported-form behavior. The existing02/2 test only covers per-device boot order, not these OS forms. Source inspection only, no extra probe.

**M1 retained — non-pristine/environment-limited test output.** The correction report records dependency/policy warnings and capability/vendor/tpool shim banners. The reviewer probe also emits those banners and existing policy warnings. Retain the classifications; do not suppress them or treat fake-libvirt results as firmware/SAN/backend/native qualification. This is not an additional blocking finding.

## Named bounded outside-diff checks

1. **Release helper now changes shared machine state:** inspected `nova/db/main/lun_hotplug.py:845–900`, the existing `write_detach` transition cut off from the correction diff. It proves the unchanged-machine equality and missing machine persistence in I2.
2. **Actual release dispatch/verification consumers:** bounded `nova/compute/lun_hotplug.py:304–349`, `:770–806`, `:873–900`, `:927–953`, `:1003–1022`. They establish the sealed released_topology, allowed reconciliation layouts, normal detach ordering and allocation release dispatch. No alternate lifecycle/storage crawl was done.
3. The existing validation runner/import shim was already read during the original review; the probe reused that known harness with unittest.main disabled during import. No new runner/dependency investigation or broad suite run.

## Sole focused probe and exact outcome

Specific unanswered doubt: can the real normal detach consumer complete after the new boot release helper changes machine.boot? This is a new changed-fixture scenario, not a rerun of the supplied suite or repeated race loop. Existing fake-libvirt/real unit DB fixture only; no Linux sysfs, cloud, SAN, native domain or power operations. Command from the reviewed worktree:

```sh
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python - <<'PYPROBE'
import runpy
import unittest
from unittest import mock
with mock.patch('unittest.main'):
    runpy.run_path('validation/run-unit.py', run_name='__main__')
from nova.tests.unit.compute.test_lun_adoption import LunAdoptionIntegrationTest
class BootedDetachProbe(LunAdoptionIntegrationTest):
    def test_booted_nonroot_detach(self):
        for scope in (0, 2):
            self.domain.xml[scope] = self.domain.xml[scope].replace(
                '<target dev="sdb"', '<boot order="2"/><target dev="sdb"')
        self.test_http_adopt_receipt_and_first_normal_detach()
suite = unittest.TestSuite([BootedDetachProbe('test_booted_nonroot_detach')])
result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(not result.wasSuccessful())
PYPROBE
```

Exit1. Exact assertion/result output:

```text
UNIT ONLY: macOS capabilities shim; native syscalls fail closed.
UNIT ONLY: storage_client unavailable; VSBD calls cannot run.
UNIT ONLY: tpool executes synchronously; no scheduling proof.
test_booted_nonroot_detach (__main__.BootedDetachProbe.test_booted_nonroot_detach)
__main__.BootedDetachProbe.test_booted_nonroot_detach ... FAIL

Traceback (most recent call last):
  File "<stdin>", line 12, in test_booted_nonroot_detach
  File "/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/nova/tests/unit/compute/test_lun_adoption.py", line 132, in test_http_adopt_receipt_and_first_normal_detach
    self.assertEqual('succeeded', result.status)
  File "/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/.venv/lib/python3.11/site-packages/testtools/testcase.py", line 419, in assertEqual
    self.assertThat(observed, matcher, message)
  File "/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/.venv/lib/python3.11/site-packages/testtools/testcase.py", line 509, in assertThat
    raise mismatch_error
testtools.matchers._impl.MismatchError: 'succeeded' != 'needs_reconciliation'

Ran 1 test in 0.912s

FAILED (failures=1)
```

The full tool output also contains fixture migration start/complete INFO, negative-interval periodic-task INFO, VIF plugin INFO, two existing JSON-policy deprecation warnings and one redundant-policy warning. These are not additional test failures or hidden skipped tests. Output above preserves the exact diagnostic/assertion text; informational/warning blocks are classified here rather than represented as clean output.

## Supplied evidence, coverage gaps and remaining handoffs

- Root verified supplied146pass, fake276=275pass+1malformed-XML error, then159pass for the exact late plan/XML-mode production corrections,14-file compile/style and fix/full diff checks. This review did not rerun those selections or claim original276 wholly passed. The tests cover separate per-device boot capture/digest and normal detach fixtures; they do not compose a boot-ordered LUN with normal detach (I2), nor a boot-ordered local/image-root BDM with publication (I3). Passing counts do not close either gap.
- Original I1's actual OS drift, loader/NVRAM path/config drift, supported same-host UEFI, source OVO persistence and safe projection paths are implemented/tested in the supplied correction. New fields remain private; no HTTP/CLI schema extension is required.
- ⚠️ Future PVS policy is intentionally held if it differs from accepted actual current boot. Task5e must implement the reported typed transition bound to current topology/descriptor, policy revision and exact device/BDM associations, then atomically publish the resulting accepted descriptor under lifecycle authority. Current refusal is not final future-policy support, but the required handoff is concrete and does not misuse local policy receipts.
- ⚠️ Destination firmware resources have no protected receipt input yet. The report names the held stages and required descriptor hash/revision, source/destination instance-host-node, immutable loader identity/configuration, NVRAM source/destination path-format-template, ownership/access/preparation evidence, and winning owner/generation/revision/phase. Target compatibility runs before preparation and does not require an impossible prior preparation receipt. Same-origin equality is an interim source-use boundary, not destination ownership/readability proof.5e/f/g/h must integrate qualified file readiness/relocation and the actual consuming receipt before those producer paths are accepted.
- ⚠️ No native firmware contents, actual file ownership, Linux/QEMU/SAN/guest behavior or HA qualification follows from the supplied mocked firmware builder/capability cases. Existing four backend isolation cases, nested installed-FC callback liveness, PVS access-principal/NFS/shared-CephX and managed-LUN extension holds, and mandatory5e–h/6/7 remain unchanged.

## Assessment

**I1 closure status:** original omission corrected; correction gate remains open for I2/I3. **Spec verdict:** Needs fixes. **Quality verdict:** Needs fixes. Batch the concrete shared-release and non-volume association corrections before acceptance; M2 is nonblocking normalization consistency. Root retains Task5d acceptance/source-release authority.
