# Task5c I1/I2 independent re-review

## Spec Compliance

**Issues found.** I1's unchecked frontend and I2's missing connector/provenance comparison are corrected. The new connector observation introduces **I3**, an Important violation of the required no-effect preflight/predispatch boundary: the actual generic os-brick getter can create NVMe identity files before a durable native grant.

Exact correction base: `7e50fc431e7a2bcd872ba82bbce7d0bcd3ea95a9`; reviewed HEAD: `25c30c067d357f47ed960b403d3efc7199de81d8`. Full Task5c base remains `db5289075e6009fe8449e74a6999f0adadfc8c1e`. This is the bounded full-fix re-review, not whole-branch or runtime acceptance.

**Cannot verify from this diff:** real attachment creation/transfer and full lifecycle/cold/live/HA producers remain 5e/f/g/h. Their absence is correctly disclosed and is not I3's cause. Shared preparation must be safe before those producers use it. Backend/native qualification limits remain unchanged.

## Closure and strengths

- **I1 closed:** `nova/virt/libvirt/driver.py:12130` validates each supplied mount/device name, type, bus, boot index and guest format against the protected binding, after exact complete-set checks and before any connection. `:12142` constructs every frontend with actual `blockinfo.get_info_from_bdm` using the protected binding; `:12253` consumes that saved frontend instead of caller values. Thus later supplied frontend drift cannot poison the partial stage or be discovered only after an earlier connection. The four negative controls at `nova/tests/unit/compute/test_lun_target.py:365`–`:377`, later-invalid-second-volume case at `:390`, and real-blockinfo ordinary boot CD-ROM positive at `:394` directly exercise the correction. Typed incomplete PreparedVolumes and source-BDM preservation remain intact.
- **I2 connector/provenance contract corrected:** `nova/compute/lun_startup.py:324` now obtains current local connector identity and checks every present fresh Cinder connector copy, including conflicting duplicate copies. It records the actual resolved attachment UUID while retaining the original binding attachment_id, including None for the separately qualified legacy ordinary case. `nova/compute/storage_contract.py:490` projects canonical host/IP/iSCSI/FC identity without copying arbitrary fields or credentials; `:555` binds the exact full BDM digest, instance, volume, both attachment identities and owner/generation. The later current-local check at `nova/compute/lun_startup.py:454` catches drift before dispatch. I3 below concerns how those local observations execute, not the correctness of the new comparison.
- **Immutable source/target receipt enforcement:** `nova/db/main/startup.py:257` and `nova/db/main/lun_target.py:97` admit fixed per-BDM provenance only for the owning current binding, refuse reset after a connect phase exists, and allow only identical repetition. Both dispatchers require exact matching saved provenance (`nova/db/main/startup.py:279`, `nova/db/main/lun_target.py:120`). Target delegation/claim bind canonical receiving evidence and target connection receipts additionally match the delegated connector. The actual receiver reobserves the connector at claim and dispatch (`nova/compute/lun_target.py:241`, `:275`); caller-provided connector data alone is insufficient. Target CI confirmation still does not rewrite the original source BDM.
- **Negative and restoration coverage is meaningful:** source wrong host, FC initiator, missing connector, normalized FC order, wrong iSCSI initiator, conflicting Cinder copies and late local drift are checked with zero connect phases at `nova/tests/unit/compute/test_lun_startup.py:834`–`:852`. Target wrong host/FC/missing/local drift controls use a distinct actual fixture destination identity (`nova/tests/unit/compute/test_lun_target.py:381`–`:397`). Existing ordinary crypto/CD-ROM/legacy and hostless offloaded source cases are retained, rather than waived to avoid provenance integration.
- **Named version2/native-version1 integration risk resolved:** `nova/compute/lun_startup.py:425` preserves the adapter-produced native v1 intent, then creates a separate v2 lifecycle envelope with provenance. Both DB dispatchers validate exact v2 keys and saved receipt before a grant exists. `Session._native` (`nova/compute/lun_startup.py:107`) constructs Invocation only after winning dispatch. The unchanged `NativeAdapter.execute_connection` (`nova/virt/libvirt/lun_hotplug.py:856`) reconstructs and compares the full v1 candidate against the unchanged native intent, then requires a live scope. `NativeControl.check_native` (`nova/compute/mutation_native.py:34`) validates live worker state, not a contradictory intent version; the selected volume-driver factory (`nova/virt/libvirt/storage_adapters.py:660`) consumes that same scope. There is no version2 dictionary passed into the v1 equality check and no reconstructed replay authority. This is confirmed from the actual code, not accepted from report rationale alone.
- **Old-peer rejection remains explicit:** `nova/compute/lun_target.py:19` requires RPC6.9/Service73; the actual client at `nova/compute/rpcapi.py:585` checks that version before prepare/send. The receiving target identity check uses the updated Service constant. OVO VERSION/MIN_VERSION1.10 at `nova/objects/device_mutation.py:26` accompanies the changed delegation/claim signatures and new fixed receipt methods; the pinned fingerprint and downgrade test now cover1.10→1.9 refusal. Scheduler4.6 is unchanged, and keeping the trait name does not bypass service/RPC checks.

## Issues

### Critical

None found in this bounded correction review.

### Important

**I3 — The purported read-only local connector observation invokes mutation-capable getters for unrelated protocols before any grant.** New calls at `nova/compute/lun_target.py:218` and `nova/compute/lun_startup.py:364`/`:455` invoke the ordinary unscoped `driver.get_volume_connector(instance)`. The concrete LibvirtDriver implementation at `nova/virt/libvirt/driver.py:2020` takes its unscoped branch and calls `os_brick.initiator.connector.get_connector_properties`, not the existing bounded selected-adapter collector.

In the installed dependency used by this checkout, `.venv/lib/python3.11/site-packages/os_brick/initiator/connector.py:63` includes NVMeOFConnector in the Unix getter list, and `:230` iterates all matching connector classes. `os_brick/initiator/connectors/nvmeof.py:791` calls `utils.get_host_nqn` and `utils.get_nvme_host_id` when nvme is present. `os_brick/utils.py:225` and `:245` explicitly create missing `/etc/nvme/hostnqn` and `/etc/nvme/hostid` through privileged helpers; `os_brick/privileged/nvmeof.py:82` and `:120` contain the writes.

Therefore read-only target qualification can mutate the destination before any target claim/dispatch or connection receipt. Source regeneration's new predispatch observations can do the same. This occurs even though the requested device is FC/iSCSI: projecting away NVMe fields after the generic getter returns does not undo its effects. It violates the source brief's no-effect reads, selected-protocol boundary and persist-intent-before-effects requirements. The current positive tests replace get_volume_connector with Mock, so their zero-event assertions cannot establish that the actual getter is read-only.

**Fix:** use a bounded explicitly read-only current connector observation for the selected FC/iSCSI contract at all three sites. Reuse qualified selected getters/identity primitives where appropriate, but do not invoke the all-protocol discovery entrypoint, create a fake NativeControl scope, or move these incidental mutations into an unjournalled preparation step. Keep the current immutable evidence comparison/receipt structure. Add an actual collector-path test that proves unrelated NVMe/all-protocol getters are not called and that the protocol-specific local evidence still reaches both source and target consumers. No native/hardware execution is necessary to verify this boundary.

This finding is established by bounded inspection of the concrete installed code, not by invoking any connector or privileged helper. No test or probe was run during this re-review.

### Minor / retained limitations

Known installed-environment warnings and skips remain classified as limits, not new implementation failures: Darwin capability shim, absent vendor storage_client, pbr/distutils, Inspector and Eventlet deprecations. No warning-free/native result is claimed. No additional minor code finding is required for this batch.

## Review execution and supplied evidence

- Read the complete correction brief and appended I1/I2 report. Applied the original binding review brief and requested reviewer template already read in this same review session.
- Read the entire supplied fix package once in consecutive chunks 1–520, 521–1040 and1041–1501/EOF, covering all14 paths. Saved an IN PROGRESS checkpoint before completing coverage.
- Bounded outside-diff checks: (1) actual v1 NativeAdapter, Session Invocation/dispatch and NativeControl/selected-volume-factory contract for the named v2 compatibility risk; (2) existing compute RPC send guard for the6.9 old-peer boundary; (3) actual LibvirtDriver and installed os-brick getter implementations for current-observation usability/no-effect behavior. The latter check verified optional FC/iSCSI getters omit absent protocol identity, then exposed and followed the concrete NVMe file-creation chain. No broad repository crawl or whole changed-file reread.
- Root independently verified raw final runs:229 tests =225 passes +4 known backend skips; selected fake-libvirt31/31; no Traceback. Known warning counts were1pbr/2Inspector/217Eventlet and1/2/4 respectively. Static results supplied and verified by root: all14 compile, current/base E/F/W0, fix/full whitespace0, exact HEAD/parent and clean tree. This reviewer did not rerun those suites/style checks or the previous inline probe.
- The author's earlier failures remain failures in its ledger. The original I1 probe remains defect evidence with a string-versus-integer assertion mismatch, not a passing test.
- No source/test/index/HEAD/branch changes, dependency installs, children, native/cloud/power/deployment actions. Only this ignored re-review report was written.

## Cross-task handoff and acceptance boundary

-5e/f/g/h must obtain the receiver's6.9 connector evidence and perform genuine protected target attachment creation/update using the actual receiver connector, then delegate exact resulting bindings/evidence. This diff supplies comparison/receipt slots; fixtures are not those producers. I3's corrected read-only observation is required before this handoff is usable.
- Actual source task-state transitions, offloaded unshelve admission, allocation transfer/claim and alternate qualification ordering, full PreparedVolumes continuation, source capture in Service→instance→journal order, and same-cell generation-bound HA/exclusion remain mandatory downstream work. The fix does not relax them.
- Four independent backend writer tests remain skipped; nested FC custom-BaseException callback liveness remains inconclusive. No native/Linux/QEMU/os-brick/SAN/guest/hardware/HA qualification follows from unit evidence. PVS exclusive-host NFS and held managed-LUN capacity extension limits remain unchanged.

## Assessment

**Task quality: Needs fixes.** I1 is closed and I2's connector matching/immutable provenance gap is corrected; the native v2/v1 boundary is internally compatible. I3 must be fixed before accepting Task5c because the new actual observation path can perform unowned host mutations during advertised read-only qualification. Root controls acceptance and downstream release.
