# Spec Compliance

**❌ Issues found — I1: incomplete boot-state adoption contract.** Task5d's explicit complete boot inventory, unchanged digest and accepted-topology restoration requirements are not met for OS-level boot/firmware configuration. No unrequested feature or separate adoption detach engine was found. The remaining reviewed task-scoped contracts are implemented as described below; this is not whole-branch acceptance.

**Quality verdict: Needs fixes.** The boot-state omission is a concrete semantic gap, confirmed by one focused probe. No Critical finding was identified.

**Scope:** BASE `686b8a4281557f9bbc688ac6223a2b4dcfa9f232`, HEAD `1c3cd50a62e62c05a92882af29dd296cd96c4b48`, supplied `.superpowers/sdd/review-686b8a4..1c3cd50.diff` (36 paths, 4253 lines). Read the binding review brief, released task brief, complete author report and task-reviewer prompt. Read the entire diff exactly once in consecutive bounded chunks: 1–500, 501–1000, 1001–1500, 1501–2000, 2001–2500, 2501–3000, 3001–3500, 3501–4000, 4001–4253. Saved intermediate IN PROGRESS coverage checkpoints in this file. No regenerated diff or source/index/HEAD/branch mutation; only this ignored report was written. Root supplied exact-head/parent/clean verification; I did not repeat git commands.

## Strengths

- `nova/api/openstack/compute/lun_adoption.py:40`, `:72`, `:129` and `nova/policies/volume_hotplug.py:15`: policy and exact instance/project resolution precede inventory and replay. Exact action-key replay reads the durable receipt before readiness or redispatch; different request/kind conflicts. Wrong-kind status maps to 404 and operational errors have fixed safe public messages.
- `nova/compute/lun_adoption_contract.py:35`, `:63` and `tools/lun-hotplug-client/nova_lun_hotplug/client.py:343`, `:369`: scalar status and nested preview whitelists do not return protected receipts, CI, connector fields, paths, WWIDs or XML. The final nonempty nested HTTP sentinel control in `nova/tests/unit/api/openstack/compute/test_lun_adoption.py:61` exercises this boundary rather than merely empty arrays.
- `nova/db/main/device_mutation.py:433`, `nova/db/main/lun_adoption.py:52`, `:62`, `:109`, `:162`: adoption is exclusive before topology creation, includes WAITING records, retains the exact pre-admission generation and checks current owner/revision/snapshot at publication. Topology and terminal receipt share one transaction. Disposal uses the real instance/current-owner barrier and revokes only phase-free read-only adoption; late publication cannot settle or overwrite it.
- `nova/compute/lun_adoption.py:49`, `:168` and `nova/virt/libvirt/lun_hotplug.py:489`: fresh protected BDM/current Cinder attachment, authorized connector and whole-device observations precede publication, with DB snapshots rechecked after external reads. Collector has no connection, rescan, repair, domain-write or power path, and calls the selected readonly connector boundary. The current-Cinder multipath WWID correction is present as well as the protected-BDM WWID check.
- `nova/virt/libvirt/lun_topology.py:305`, `:605`, `:676`, `:691` and `nova/virt/libvirt/lun_hotplug.py:311`, `:350`, `:538`: adoption records occupied tuples/controllers without calling allocation `plan`; schema2 stable target/tuple/controller/PCI selectors are explicit, while schema1 managed native selectors retain strict UUID aliases. Generated aliases remain invocation data. Restore/config/planner/saved-frontend and release consumers are updated together. Existing managed allocations are protected from replacement at commit (`nova/db/main/lun_adoption.py:137`).
- `nova/db/main/lun_hotplug.py:423`, `nova/compute/lun_hotplug.py:418`: root detach is rejected at journal admission and fresh executor BDM validation in addition to the preexisting HTTP boundary. Accepted non-root detach continues through the normal durable LUN engine, and the integration test changes the volume-type allowlist after adoption before successful detach (`nova/tests/unit/compute/test_lun_adoption.py:106`).
- `nova/tests/unit/compute/test_lun_adoption.py:106`, `:436`, `nova/tests/unit/db/main/test_device_mutation_concurrency.py:242`: useful evidence includes the HTTP/collector/receipt/normal-detach chain, SQL-disabled compute with actual conductor object transport, real separate SQLite WAL sessions, both admission orders, concurrent publication and disposal/publication races. These are stronger than mocked eligible-candidate-only assertions, while still not native/SAN/backend acceptance.

## Issues

### Critical

None identified in this task-scoped review.

### Important

**I1 — OS boot/firmware state is omitted from the new adoption inventory and durable restore contract.**

References: `nova/virt/libvirt/lun_hotplug.py:489` (new adoption collector), `nova/virt/libvirt/lun_topology.py:305` (new adoption representation), `nova/virt/libvirt/lun_hotplug.py:251` (native digest), `nova/virt/libvirt/lun_topology.py:190` (shared snapshot), `nova/virt/libvirt/lun_topology.py:503` (restore), `nova/compute/lun_adoption_contract.py:12` (publicly committed inventory digest).

The collector relies on `_snapshot` plus `_devices_digest`. `_snapshot` records only UUID/domain type/architecture/`os/type` machine information; `_devices_digest` hashes that machine subset and `<devices>`. Neither includes `<os><boot>`. The new `adopt` therefore accepts different live/persistent OS boot configuration, produces the same candidate topology, and supplies identical native evidence for a boot-order change. The candidate digest cannot detect that change. `restore_xml` checks the same machine subset and leaves the changed boot configuration in place.

One focused actual-code probe below confirmed all three effects: live `boot dev="hd"` / persistent `boot dev="network"` is accepted; the native digest is unchanged; restoration with the accepted hd baseline retains network boot. This is a task requirement omission, not a claim that preview itself writes domain XML. It permits acceptance of an incomplete/drifting boot inventory and does not preserve the accepted boot state during later regeneration.

`<loader>` and `<nvram>` are also outside both representations by the same code path (structurally verified, not separately runtime tested). Boot coverage should explicitly address OS boot order, firmware/loader attributes and NVRAM identity/configuration, plus the per-device boot-order relationship to protected BDM state. `_shape` at `nova/virt/libvirt/lun_topology.py:69` also does not preserve a device's `<boot>` child, although the native per-device hash does include it. Do not treat a BDM `boot_index` snapshot alone as validation of the existing native boot configuration.

**Required correction:** extend the shared adopted inventory/digest/restore representation with an explicit canonical protected boot/firmware descriptor, or explicitly refuse unsupported forms before eligibility. Compare live/config with deliberately qualified runtime differences, bind the accepted descriptor in the digest and saved topology, and preserve or reject drift in concrete regeneration/restore consumers. Keep sensitive firmware/NVRAM paths internal and preserve old schema semantics. This requires a representation/consumer correction rather than only adding another preview comparison or another mocked test. Add focused positive and negative tests for OS boot order and supported loader/NVRAM forms, and regeneration preservation; cover per-device boot order as applicable. Later producer tasks do not remove Task5d's obligation to save the accepted state now.

### Minor

**M1 — validation output is not pristine and remains environment-limited.** `task-5d-report.md`, section “Final results, self-review, manifest and commit”, records deprecation/policy warnings and capability/vendor-shim banners. The sole reviewer probe also emits the two explicit import-shim banners shown below. Preserve this warning classification and resolve applicable project-owned warnings as practical; these are not native behavior proof or extra successful backend cases. This does not independently block this task. The historical 525 selection had one fixture error; the report correctly does not claim 525/525 success, and the later complete covering compute35/API39 selections address the stated late corrections.

## Named checks and bounded outside-diff inspections

- **Generation accounting and disposal/publication race:** read only `device_mutation.instance_barrier` (54–89), `_state`/`_locked`/`_cas` (188–260). The actual begin barrier increments once, so `admitted` subtracting that one increment recovers the exact snapshot. Claim/publication check their own current increment against `admission_generation`; CAS conflict rolls back the transaction. Disposal skips stale inventory/state checks deliberately but still uses the instance barrier, exact record revision and current owner, and refuses other kinds/phases. No transaction spans peer inventory reads.
- **Existing receiving routes and old peers:** bounded `lun_target.target_identity`/`qualify_target`/`receive_preflight` (151–222) and `rpcapi.check_lun_target` (586–598) show that existing target receiving routes consume the raised service74/RPC6.10 constants. New adoption RPC methods have a 6.10 floor. Read `_JournalObject.obj_make_compatible` (48–58) to verify the raised MIN_VERSIONs refuse downconversion instead of dropping schema2. This is source verification, not a mixed-cluster execution result.
- **Cut-off restore/native consumer semantics:** bounded `lun_topology.restore_xml` (503–576), the tail of `saved_frontend` (730–754), and `NativeAdapter.observe_device` (861–913). Adopted saved frontend builds a selector-compatible config; ordinary preserved occupants remain represented. Observer's outer conflict handler maps an adopted alias mismatch to MISMATCH rather than leaking it. Boot omission is I1.
- **Complete boot inventory and native admission:** bounded `_snapshot`, `_shape`, `_identity`, address/equality helpers; `_normalized_device`/`_validate_detach_layout` (106–185); `_guest`/start of `_ready_snapshots` (411–442). Running/persistent/UUID/frontend gates exist. Disk backend fingerprints agree across scopes; generated aliases normalize. These checks exposed I1 rather than assuming “machine” implied complete boot state.
- **Protected binding/connector authority:** bounded `storage_contract.bdm_binding`/`validate_binding` (23–46) and `connector_identity` (545–552) establish the imported helper semantics used by the new collector. No generic all-protocol connector collector or fabricated native authority was introduced.
- **Strict CLI Location:** bounded `client._url` (58–70), together with the supplied `_accepted` diff, confirms same origin and exact expected resource path, no userinfo/query/fragment, UUID header/key validation, and a distinct adoption resource. The packaged CLI sends the supplied digest/revision and prints the stable action key before authentication; it does not automatically refresh the preview.
- **Probe harness only:** read `validation/run-unit.py` (1–70) to load the existing macOS import shim without invoking unittest discovery. No dependency installation or alteration.

## Sole focused reviewer probe

Unanswered code doubt: whether an OS boot change is rejected, changes inventory evidence, or is restored by the actual shared functions. No supplied suites/style checks were rerun. No DB, cloud, native/sysfs/storage, domain-write or power operation occurred. Command ran from the reviewed worktree, exit 0:

```sh
.venv/bin/python - <<'PYPROBE'
import runpy
from unittest import mock
with mock.patch('unittest.main'):
    runpy.run_path('validation/run-unit.py', run_name='__main__')
from nova.tests.unit.virt.libvirt import test_lun_topology as fixture
from nova.virt.libvirt import lun_topology
from nova.virt.libvirt import lun_hotplug as native
live, inactive, bindings = fixture.LunAdoptionTopologyTest('test_adopt_complete_existing_controller_without_allocating').fixture()
live_hd = live.replace('</os>', '<boot dev="hd"/></os>')
inactive_hd = inactive.replace('</os>', '<boot dev="hd"/></os>')
inactive_net = inactive.replace('</os>', '<boot dev="network"/></os>')
base = lun_topology.adopt(live_hd, inactive_hd, fixture.empty(), bindings)
drifted = lun_topology.adopt(live_hd, inactive_net, fixture.empty(), bindings)
print('LIVE_CONFIG_BOOT_DRIFT_ACCEPTED:', drifted == base)
print('BOOT_DRIFT_NATIVE_DIGEST_UNCHANGED:', native._devices_digest(inactive_hd) == native._devices_digest(inactive_net))
restored = lun_topology.restore_xml(inactive_net, base)
print('RESTORE_RETAINS_CHANGED_NETWORK_BOOT:', '<boot dev="network"' in restored)
PYPROBE
```

Exact output:

```text
UNIT ONLY: macOS capabilities shim; native syscalls fail closed.
UNIT ONLY: storage_client unavailable; VSBD calls cannot run.
LIVE_CONFIG_BOOT_DRIFT_ACCEPTED: True
BOOT_DRIFT_NATIVE_DIGEST_UNCHANGED: True
RESTORE_RETAINS_CHANGED_NETWORK_BOOT: True
```

## Evidence interpretation and cross-task uncertainties

- Author evidence accepted as a supplied ledger, not independently rerun: affected438 pass; client37 pass; fake-libvirt525 = 524 pass + one router fixture error; final complete compute35 and HTTP39 cover the two late production corrections, conductor/alternate-path controls and real nonempty nested projection. The earlier empty-array nested-projection claim was explicitly retracted. Compilation/E-F-W/diff checks are reported for33 Python files. Historical reconstructed replay selectors are not captured original argv. No additional reviewer pass count is claimed.
- Pure planner/real-DB multi-LUN fixtures and the single-LUN HTTP/conductor chain establish different layers. They do not establish a fully simultaneous external Cinder/libvirt authority, actual SAN device behavior, native cancellation or operational HA. The sole probe establishes a pure-code failure, not runtime firmware behavior.
- ⚠️ The actual5e–h lifecycle/migration/HA producers, Task6 public authorized disposal/recovery surface and Task7 combined/native qualification remain mandatory. Existing target/source receiver helpers and the internal read-only disposal boundary are present; fixture calls and planned consumers are not completed producers.
- ⚠️ Four named source-publication backend cases remain unqualified: prior read view vs LUN/ordinary, and snapshot publication vs LUN/ordinary admission. Disposable MySQL/MariaDB REPEATABLE READ and PostgreSQL READ COMMITTED evidence remains required; SQLite WAL races do not replace it. The installed nested-FC custom-BaseException callback liveness uncertainty remains open.
- ⚠️ Accepted PVS exclusive-host NFS/access-principal restrictions, held shared-CephX last-deny and managed-LUN capacity extension restrictions remain. Nothing in this diff qualifies those or authorizes deployment/default activation.
- ⚠️ Readiness/root HTTP behavior in unchanged broader callers and all cross-cell/lifecycle producer combinations are not re-reviewed wholesale here. The changed root DB/executor boundaries and affected current receiver/helper seams were reviewed. No broad predecessor acceptance is inferred or reopened.

## Assessment

**Spec:** needs correction for I1. **Task quality:** Needs fixes. The new read-only admission/publication, owner disposal, protected identity and API/CLI separation are coherent, but publication currently binds an incomplete native boot inventory. Root retains acceptance and source-release authority after a scoped correction/review.
