# Task5c I3 independent re-review

## Spec Compliance

**Spec compliant for this bounded correction. I3 closed.** All three new observation sites now use the explicitly selected read-only collector. The actual installed getter/constructor chain was inspected and does not reach generic discovery, NVMe identity setup, rescan/login/repair or fabricated native authority. No new material finding was identified.

Exact correction base: `25c30c067d357f47ed960b403d3efc7199de81d8`; reviewed HEAD: `686b8a4281557f9bbc688ac6223a2b4dcfa9f232`. Full Task5c base remains `db5289075e6009fe8449e74a6999f0adadfc8c1e`. This is I3's bounded independent closure; root controls full Task5c acceptance and subsequent source release.

**Cannot verify from this correction:** full lifecycle/cold/live/HA attachment producers, allocation/source transfer ordering, native/backend qualification and deployment readiness. Those remain explicit downstream requirements, not implied passes.

## Closure and strengths

- **Every affected caller is corrected:** `nova/compute/lun_startup.py:364` and `:455`, and `nova/compute/lun_target.py:218`, call `get_lun_connector`. `nova/virt/libvirt/driver.py:2020` routes it directly to the read-only collector without a scope or NativeControl. The existing general get_volume_connector and scoped connector routes remain unchanged for their separate callers. The replaced call sites preserve current owner/host checks, fresh Cinder comparison, immutable provenance and late local drift checks.
- **Bounded production collector:** `nova/virt/libvirt/storage_adapters.py:622` qualifies the selected installed dependencies, obtains host/IP from the configured local compute identity and calls only ISCSIConnector and FibreChannelConnector property getters. It does not enumerate os-brick's all-protocol registry, call BaseLinuxConnector's general property collector or manufacture a native grant. Existing canonical evidence validation still rejects absent/invalid required identity rather than provisioning it.
- **Strict read executor:** `nova/virt/libvirt/storage_adapters.py:612` permits exactly `('cat', '/etc/iscsi/initiatorname.iscsi')`, exactly the run_as_root/root_helper keyword set, boolean True and the current root helper. Every other command/path/option refuses before rootwrap execution. There is no process_input, setup/retry command or fallback mutation. The test at `nova/tests/unit/virt/libvirt/test_lun_connector.py:101` checks disallowed command, NVMe path, process_input, nonboolean flag and wrong root helper with zero execution.
- **Actual installed iSCSI chain is read-only:** `.venv/lib/python3.11/site-packages/os_brick/initiator/connectors/iscsi.py:73` constructs a default-transport connector with the supplied restricted executor. Its constructor at `:58` reaches BaseLinuxConnector (`connectors/base.py:101`), InitiatorConnector (`initiator_connector.py:31`) and Executor (`executor.py:34`), which initialize helper/driver/state only. Default `_validate_iface_transport` (`connectors/iscsi.py:308`) returns before iscsiadm. `get_initiator` (`:1055`) issues only the exact file read accepted by the new executor and returns None for missing/unreadable identity. It does not ensure/create the initiator file.
- **Actual installed FC chain is read-only:** `os_brick/initiator/connectors/fibre_channel.py:62` constructs LinuxFibreChannel, which inherits the state-only LinuxSCSI/Executor constructor. Its WWPN/WWNN methods (`os_brick/initiator/linuxfc.py:273`, `:285`) call `get_fc_hbas` (`:241`): glob `/sys/class/fc_host/*`, resolve paths and open port_name/node_name/port_state using `rt`. Only Online identity entries are selected. No FC executor command, rescan or repair is called on this path. Qualification functions in `nova/virt/libvirt/storage_adapters.py:40`, `:88`, `:584` and `nova/compute/storage_mutation.py:56` inspect dependency versions/mappings/signatures; they do not invoke the qualified mutation methods.
- **Tests exercise the new real path:** `nova/tests/unit/compute/test_lun_startup.py:878` and `nova/tests/unit/compute/test_lun_target.py:400` remove fixture getter overrides and run actual LibvirtDriver/collector/installed selected getters through real Session/TargetSession receipt consumers. The helper at `nova/tests/unit/virt/libvirt/test_lun_connector.py:23` replaces only low-level read peers, asserts exact read commands/mode/paths and separately spies generic/NVMe getters as unused. Source/target identity remains distinct. The collector positive at `:74` checks raw/canonical identity and exact read counts; missing/invalid identity controls at `:85` and `:92` refuse without setup. This directly addresses the earlier mock-only gap.
- **I1/I2 closure is preserved:** this correction does not change the complete upfront frontend validation, protected blockinfo inputs, immutable per-BDM provenance slots, dispatch equality, source/target CI separation or lifecycle-v2/native-v1 contract. Their previous independent closure remains applicable. Existing drift controls are redirected to the new getter and remain in the supplied affected run.
- **No unnecessary wire change:** the added driver method/collector is internal. Service73, compute RPC6.9, scheduler4.6, InstanceDeviceMutation VERSION/MIN_VERSION1.10 and its fingerprint remain unchanged, along with mandatory old-peer rejection and the existing target evidence/delegate/claim shapes.

## Issues

### Critical

None found.

### Important

None found. I3's mutation-capable all-protocol getter has been removed from every implicated source/target observation path.

### Minor / retained limits

No new code finding. The known dependency warnings and native/backend limitations remain explicit and are not converted into runtime evidence by this closure.

## Review execution and evidence

- Read complete task-5c-i3-brief.md, the complete final I3 report appendix and the full supplied `.superpowers/sdd/review-25c30c0..686b8a4.diff` once, in consecutive chunks1–400 and401–550/EOF. All8 paths were covered. Applied the same original review brief/template and read-only method.
- Named bounded outside-diff check: the actual selected getter/constructor/qualification call graph could still hide setup effects. Inspected only the involved installed iSCSI/FC getters, default transport branch, initiator/sysfs readers, constructor chain, executor forwarding and existing version/signature qualification. That check resolved the doubt without invoking any collector, command, native helper or test.
- Root separately verified raw final results:92/92 affected tests and31/31 selected fake-libvirt tests; no Traceback and no skips in those selections. Warning counts remain1pbr/2Inspector/87Eventlet and1/2/4. All8 changed/new Python files compiled; current/base E/F/W0; correction/full-task whitespace0; exact HEAD/parent/clean tree confirmed. This reviewer did not rerun suites/style/probes or regenerate the diff.
- The earlier two behavioral RED failures remain correctly classified as safely observed generic-getter invocation, not observed NVMe/native mutation. The original I3 finding and this closure are source-backed; the low-level readers in the author tests are simulated peers.
- No source/test/index/HEAD/branch changes, dependency changes, children, native/cloud/power/deployment work. Only this ignored review report was authored.

## Cross-task limits and handoff

-5e/f/g/h still must create/update actual destination attachments under their genuine protected producer and delegate the exact resulting bindings plus receiver6.9 identity evidence. Canonical evidence is an identity projection, not itself an unrestricted raw Cinder connector payload or authority to create an attachment. Source and receiving host identities must remain separate.
- Actual task-state transitions/offloaded unshelve continuation, candidate/direct/alternate qualification before source effects, Placement transfer/claim ordering, complete continuation beyond PreparedVolumes, immutable source capture in Service→instance→journal order, and generation-bound same-cell HA/exclusion remain mandatory later work. This correction implements none of those producers and does not claim them from fixtures.
- Four earlier independent backend writer tests remain unexecuted/skipped qualification gates; their absence from this selection is not a pass. Nested FC custom-BaseException callback liveness remains inconclusive. No Linux/QEMU/os-brick/SAN/guest/hardware/HA acceptance follows from unit checks. PVS exclusive-host NFS qualification and held managed-LUN extension limits are unchanged.

## Assessment

**Task quality: Approved for the bounded I3 correction.** The exact mutation-capable discovery path is replaced by a small explicit selected read boundary, and the actual collector path now has source/target consumer coverage. I1/I2 remain closed, I3 is closed, and no further fix-scope issue blocks root's Task5c acceptance decision.
