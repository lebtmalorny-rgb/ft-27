# Task 5a2s independent full-package review

## Spec compliance

**❌ Needs fixes.** The ordinary-storage package substantially implements the approved internal producer/receiver, receipt, native-adapter and verification design, but S1 violates the required encryption identity-drift refusal and S2 loses the existing attachment PUT error mapping. These findings apply to the selected internal path; its production selector remains closed.

**Review scope:** base `e813a9406078c574e9f0d0a1eaf65cbfc1a06ea6` → head `2c18fc299d28bce86c626461162bb5ea2a707307`, all three commits in `.superpowers/sdd/review-e813a94..2c18fc2.diff`. The complete supplied diff was read sequentially, including tests and chronological report; bounded recovery reads filled truncated output. The brief and companion storage preparation supplied the controlling snapshot and cryptsetup rulings. This is not whole-branch or activation acceptance.

**⚠️ Explicitly unverified/deferred:** real advertised compute RPC serialization/service-version fencing, final routing/activation, the LUN connector consumer, real NIC producer/typed writer interleaving, and lifecycle packages 5b–h. These are acknowledged downstream dependencies, not additional failures assigned to this package (`nova/compute/storage_mutation.py:32–36`; implementation report `task-5a2s-report.md:87–112`). Local peers do not establish Linux/SAN/QEMU/guest behavior, actual libvirt event delivery, deployed Cinder completion policy, host fencing, or HA acceptance. The supplied source-backed snapshot and crypto decisions were used as requirements, not represented as new live verification.

**⚠️ Additional acceptance evidence not established by this diff alone:** a caller timing out while the already-claimed native computation subsequently completes once. The new reserve-loss test loses the reply after the reserve receiver returns, while the delayed attach test subsequently invokes the queued receiver synchronously (`nova/tests/unit/compute/test_device_mutation_v2.py:451–498,1841–1964`). Existing common tests may cover part of that invariant; I did not broaden the review or rerun them. Root should retain that integration obligation through final closure. Real NIC concurrency is similarly not claimed from the deliberately independent XML/metadata peer.

## Strengths

- The normal attach path begins before BDM/Cinder effects, retains reserve-call/final-cast ordering, and has no legacy timeout destruction in the selected branch. Compute receivers claim once, acquire the shared external `nova-` UUID lock, reload state and capture/seal before dispatch (`nova/compute/storage_mutation.py:207–284,381–493,574–656`). The reserve-loss test checks both retained BDM and actual first-LUN admission exclusion (`nova/tests/unit/compute/test_device_mutation_v2.py:451–498`).
- Concrete writers bind exact BDM/attachment and metadata preimages to the retained grant; they are not generic ORM update dictionaries. The added local receipt sequence preserves the original grant while validating every revision (`nova/compute/device_mutation_contract.py:369–438`; `nova/db/main/device_mutation.py:765–997,1262–1328`). Detach and snapshot tests inject transactional failure and verify rollback of the associated local state/receipt (`nova/tests/unit/compute/test_device_mutation_v2.py:1356–1407`; `nova/tests/unit/compute/test_storage_snapshot.py:582–626`).
- Offloaded execution uses explicit no-domain results and final atomic BDM/metadata/topology handling; independent tagged offloaded detaches merge only their selected metadata entries (`nova/compute/storage_mutation.py:106–204`; `nova/db/main/device_mutation.py:1119–1158`; `nova/tests/unit/compute/test_device_mutation_v2.py:728–777`). Historical whole-metadata proofs are kept distinct from the new `disk_target_v1` meaning (`nova/compute/device_mutation_contract.py:475–506`).
- The important ambiguous-result branches suppress compensation: native detach loss does not disconnect a possibly used disk; swap pivot/redefine loss prevents old disconnect and Cinder continuation; snapshot callback loss prevents terminal polling and refresh (`nova/tests/unit/compute/test_device_mutation_v2.py:1550–1562`; `nova/tests/unit/compute/test_storage_swap.py:607–652`; `nova/tests/unit/compute/test_storage_snapshot.py:272–289`). The native adapters are invocation-owned rather than shared-driver mutations (`nova/virt/libvirt/storage_adapters.py:308–369,615–662`).
- Snapshot sequencing sends the known native completion callback before waiting for the exact Cinder terminal state; create requires available/100%, and delete absence is accepted only after this invocation's known callback (`nova/compute/storage_snapshot.py:120–177`; `nova/virt/libvirt/driver.py:3989–4011,4302–4309`). Native block jobs require their event plus settled job absence (`nova/virt/libvirt/storage_snapshot.py:218–323`).
- OVO 1.4/MIN1.4 and explicit storage support levels prevent old receivers/conductors from silently interpreting the new contracts. Tests exercise real object indirection and old-conductor refusal (`nova/objects/device_mutation.py:17–58`; `nova/tests/unit/compute/test_storage_snapshot.py:628–652`). The author's reported 207-test result is retained as author evidence, not independently rerun or upgraded to runtime acceptance.

## Issues

### Critical

None assigned.

### Important — must fix before accepting this task

**S1 — Encryption formatting is not bound to the already observed selected-device identity.**

Evidence: `nova/virt/libvirt/storage_adapters.py:137–157,215–223,240–253`.

`_is_crypt_device_available()` obtains a privileged `device_id` for the selected symlink/block device, but retains the observation only for `kind == 'crypt'`. The absent/multipath branches discard that identity. `_probe()` then accepts its first zero-header device identity as a new baseline; it compares only later zero-header reads against that newly chosen identity. Therefore a different block device appearing at the selected path between mapping inspection and the first header read can pass every subsequent check and reach `luksFormat`. Complete reads of the replacement device's zero header regions do not establish that it is the device previously selected, and do not establish that the rest of it is empty.

A bounded fake-I/O reproduction reused the actual native-LUKS helper fixture (`nova/tests/unit/compute/test_device_mutation_v2.py:2053–2095`): mapping observation `rdev=3`, then both header observations `rdev=4`. The result was **one `luksFormat` send followed by secret creation**, without an identity conflict. The existing drift test only changes identity between the two header reads (`:2098–2104`), so it misses this earlier drift.

Fix: retain the selected raw-device identity across mapping/header qualification and compare the first and subsequent header observations to it before open/format. Bind it explicitly to the invocation's connector-selected input, including the multipath and custom-link branches; do not let the first header read silently replace that identity. Add both native-LUKS and external-LUKS negative cases for mapping/selected-device → first-header drift, asserting zero format and no later native action. This is a safety blocker even though the production selector remains closed.

**S2 — Combined PUT bypasses the existing old/new-volume HTTP error translation.**

Evidence: `nova/compute/storage_update.py:71–98,122–128`; `nova/api/openstack/compute/volumes.py:54–60,591–630,728–729`; `nova/volume/cinder.py:883–885`.

The combined >=2.85 path fetches both encryption metadata records before calling `_update_volume_swap()`. The latter deliberately maps a missing old URI volume to 404 and a missing new body volume to 400. `get_volume_encryption_metadata()` uses `translate_cinder_exception`, which does not translate Cinder `NotFound` (`nova/volume/cinder.py:418–437`). `_storage_call()` catches only the new mutation exceptions. A missing candidate can therefore escape as raw `cinderclient.exceptions.NotFound` before the established controller translation runs. It also prevents the existing attributes-first path from reaching its normal validation/error handling for this request.

The bounded reproduction used the real `storage_update.combined` through `_storage_call`, with metadata GET for the candidate returning Cinder 404. It observed the raw Cinder exception, rather than the required HTTP400 translation; no token had been admitted. The missing-old case has the same structural bypass.

Fix: preserve the explicit URI-vs-body error mapping around the prerequisite metadata lookups, while retaining the approved pre-effect native-LUKS rejection and one-token/attributes-first contract. Exercise the actual combined controller path for missing old and new volumes, and verify the existing validation/policy ordering and BDM behavior rather than only happy-path encryption lookup.

### Minor

**S3 — The final report overstates encrypted-swap test evidence.** `task-5a2s-report.md:29` says the qualified external-LUKS2 swap branch has a success test. The submitted swap tests contain native-LUKS rejection (`nova/tests/unit/compute/test_storage_swap.py:134–168`), but the actual libvirt swap peer explicitly replaces encryption with `{}` and replaces connection setup (`:916–922`). The LUKS2 installed-body positives elsewhere cover encryption attach/detach, not their integration with swap. No external-LUKS2 swap success selector is identifiable in the supplied chronological evidence. Add the claimed narrow positive test or correct the claim and retain the qualification gap; standalone encryptor and unencrypted swap tests are useful but do not demonstrate this composition.

**S4 — Verification output is not pristine.** The implementation report explicitly retains macOS/import-only shim messages and distutils/SQLAlchemy/oslo-concurrency deprecation warnings (`task-5a2s-report.md:189–192`). These are disclosed baseline/local-runner limitations, not evidence of a new storage failure, but remain test-output noise under the review rubric. Classify/filter known environmental messages separately from unexpected warnings and retain a clear final warning inventory. The focused reviewer repro emitted the two known platform/import shim notices, with no additional warning in the captured output.

## Focused checks and review boundary

No author suite, package suite, real native/cloud/storage/power call, dependency installation, git mutation, source/test edit, or child agent was used.

Outside-diff inspection was limited to these named risks:

1. **Composite host helper retries/cleanup underneath the new owned-host wrapper:** inspected `nova/virt/libvirt/host.py:create_secret`, `delete_secret`, `write_instance_config` (`:1090–1138,1226–1234`). The selected bodies have no hidden compensating send after a raised native error. No additional issue found.
2. **Error mapping bypass introduced by early encryption preflight:** inspected the unchanged `translate_cinder_exception` body in `nova/volume/cinder.py:418–437`; this established S2.
3. **Bypassing volume-driver constructors could change FC/iSCSI semantics:** checked only the corresponding constructors/config/connect/disconnect bodies in `nova/virt/libvirt/volume/fibrechannel.py:26–78` and `volume/iscsi.py:28–83`. Their base `is_block_dev` values match the new factory. No constructor mismatch found.
4. **Snapshot helper could retry below the wrapped guest method:** inspected `nova/virt/libvirt/guest.py:548–568`; it sends exactly one `snapshotCreateXML`. No hidden fallback found.
5. **Snapshot delete baseline semantics versus unchanged native rebase inputs:** the diff cut `_volume_snapshot_delete` between its changed entry and native-call hunks. Read the necessary missing function segment `nova/virt/libvirt/driver.py:4089–4215` to verify `file_to_merge` becomes the rebase base. No expected-chain mismatch found.
6. **Changed-call contracts:** one focused call-site search for `_volume_snapshot_update_status(` and `_init_volume_connection(` across Python sources/tests. Production callers shown in `nova/virt/libvirt/driver.py:3985,3991,4298,4304` and `nova/compute/manager.py:8426` supply the new instance identity; no omitted production caller found.
7. **Bounded repro harness safety:** inspected `validation/run-unit.py:1–62` to use its existing macOS/import-only setup and avoid native calls. It is a local validation aid, not deployment evidence.

Reviewer repro artifact: `/private/tmp/task5a2s-review-repro.py`; captured output: `/private/tmp/task5a2s-review-repro.log`. The script constructs exactly two narrow unittest cases using existing setup/native peers, asserts the observed defects, and performs no real I/O effects. Captured run: **2 tests / 0.316 s / OK, exit 0** (OK means the two defect reproductions matched their asserted outcomes). The subprocess had a 30-second bound. An initial invocation's asynchronous completion output was not retained; after confirming that process had exited, the same two-case repro was repeated once with log capture. Neither invocation was an author-suite rerun.

Exact captured observations:

```text
REPRO identity drift: mapping rdev=3 -> header rdev=4; luksFormat sent once
REPRO combined PUT: missing candidate metadata leaks raw cinderclient.NotFound before controller HTTP400 translation
```

## Assessment

**Spec compliance: Needs fixes (S1, S2).**

**Task quality: Needs fixes.** The receipt boundaries, exact native verification and focused actual-helper integration tests are strong, but accepting a new device identity immediately before a destructive format undermines the required safety contract. Correct that gap and the combined-PUT compatibility regression, then re-review the targeted corrections; keep the explicit final integration and runtime gates closed.
