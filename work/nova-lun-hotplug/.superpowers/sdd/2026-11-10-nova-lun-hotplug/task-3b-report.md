# Task 3b implementation report

Status: DONE; independent parent review pending. Commit: `3eda2a7` — Add strict native LUN adapter and read-only block identity checks.

## Scope and execution contract

Implemented the internal native adapter in `nova/virt/libvirt/lun_hotplug.py`, read-only whole-LUN validator in `nova/privsep/lun_hotplug.py`, their two focused test modules, and extracted the existing canonical-machine metadata copy into `lun_topology.pin_image_meta` for reuse by the existing driver and new adapter. No endpoint, feature flag, RPC or coordinator is exposed. Existing unmanaged disk paths are unchanged.

The adapter does **not** confer dispatch authority. Task 3c must derive arguments while a phase is NOT_SENT, persist any referenced protected BDM state, seal the safe intent with Task 3a, commit the journal DISPATCHED transition, and invoke exactly once using that persisted payload. After DISPATCHED/UNKNOWN, only observe/reconcile; do not reconstruct arguments and replay. A native method returning is not evidence of native presence/absence. Disconnect remains exclusively the coordinator's decision after proved live **and** inactive XML absence and its attachment/ownership rules. No exception handler disconnects storage; no shutdown/reboot/reset/pause, legacy `attach_volume`, retrying detach or controller unplug is called.

### Exact API

Construct `NativeAdapter(driver, instance)` using the existing LibvirtDriver and instance.

- `preflight(topology, volume_id, bdm_uuid) -> (planned_topology, allocation, pinned_image_meta)`: read-only. Gets the real Guest/domain UUID, requires persistent RUNNING (PAUSED fails), strictly reads live and inactive XML once each, calls Task 2 `plan`, pins a copy of image metadata using the shared helper, and validates the canonical machine against host capabilities. KVM/x86_64/canonical machine and known topology are enforced by Task 2. No guest rebuild or console/resource allocation occurs. Read failures propagate, never become absence. Root confirmed that the Task 2 single-build/deferred-connect invariant applies to guest regeneration; runtime hotplug checks the existing guest XML instead.
- `controller_config(controller) -> LibvirtConfigGuestController`: reconstructs the saved virtio-scsi controller/index/alias/full PCI address through Task 2 `apply_config`; rejects unsupported shapes.
- `disk_config(connection_info, allocation, target_dev, image_meta, saved_wwid=None) -> (LibvirtConfigGuestDisk, safe_identity)`: read-only after connection. Use the preflight's pinned image metadata and a coordinator-allocated `sd...` frontend target. It validates actual block identity, derives the first WWID if absent, rejects conflicts among explicit `saved_wwid`, allocation `wwid`, and os-brick's `data.multipath_id`, calls `_get_volume_config(..., image_meta=image_meta)` once, and checks alias plus exact saved SCSI tuple. Backend cache/IO policy survives; XML must be raw block SCSI `device=lun`, without serial, blockio, encryption, shareable or source extensions. Persist the returned `wwid` in allocation metadata before use/reconnect.
- `device_intent(action, scope, config, verified_identity=None) -> dict`: safe JSON payload shown below; `action` attach/detach, `scope` live/config. Controllers permit attach only. Disk identity is required. Raw XML and local source paths are hashed, not embedded. Payload survives JSON serialization unchanged.
- `execute_device(intent, config) -> None`: snapshot XML once, verify that exact snapshot and safe descriptor against the persisted payload, recheck actual domain UUID/state/persistence and disk physical identity, then issue one `attachDeviceFlags` or `detachDeviceFlags` call with exactly LIVE **or** CONFIG. No combined flags. Uses narrow `Guest._domain` access because Guest's attach/detach wrappers log XML; the snapshot verified by the hash is the exact string sent to libvirt. Native exceptions propagate without retry/cleanup. The coordinator must have won dispatch immediately before invocation.
- `observe_device(intent) -> {'state': 'ABSENT' | 'MATCH' | 'MISMATCH' | 'UNKNOWN'}`: strict XML reads in the intent's scope; detects same alias, address or disk-target collisions. Verifies device kind, durable alias, numeric semantic address, controller model/index, raw block LUN shape and actual source WWID/target/LUN. Source identity conflict is MISMATCH; source unreadability/unsupported metadata, malformed XML and native errors are UNKNOWN. No exception text, paths or XML escape in the result. A missing domain is UNKNOWN, never ABSENT.
- `wait_live_absent(intent, timeout=30, interval=0.1) -> observation`: disk/live only, timeout 0..300 seconds, interval >0..5 seconds. Polls read-only XML until absent, mismatch, unknown or deadline. Deadline with a still-matching disk returns MATCH, not success. Never resends detach and does not require an event. Deadline bounds polling; underlying synchronous libvirt/sysfs calls still depend on their own native I/O behavior.
- `connection_intent(action, bdm_uuid, attachment_id, connection_info, *, encrypted, multiattach) -> dict`: connect/disconnect only. Requires strict admission booleans `False`, supported FC/iSCSI protocol, no encryption/multiattach/PR indicators, nonempty identities; extracts target/LUN allowlist and hashes the **entire** protected connection_info including credentials without retaining those credentials in the payload.
- `execute_connection(intent, connection_info, *, bdm_uuid, attachment_id) -> None`: verify independent freshly loaded BDM/attachment references and exact connection_info hash; invoke existing Nova volume-driver `connect_volume(ci, instance)` or `disconnect_volume(ci, instance, force=False)` once. Connect mutates the caller's protected connection_info with os-brick's device path, as existing drivers do. Save it in the BDM, then validate via disk_config; identity failure is not permission to disconnect. Existing downstream os-brick/volume-driver behavior remains, including iSCSI's named VolumeDeviceNotFound handling; method return is not asserted as proof of effect.
- `connection_identity(connection_info) -> {protocol, paths}`: supports FC target_wwn (string/list) or preferred target_wwns and parallel target_luns; one FC target_luns entry broadcasts as in os-brick. iSCSI target_iqn/target_iqns plus parallel target_luns are paired, not cross-multiplied. Numeric LUN uses the installed `LinuxSCSI.lun_for_addressing` for SAM/SAM2/SAM3-flat/transparent behavior. Unknown addressing modes fail unsupported.
- Shared `lun_topology.pin_image_meta(image_meta, topology) -> copied ImageMeta` contains the previously reviewed driver pinning behavior without semantic changes. Existing driver's full guest capability validation remains before connect, and its backend receives the same copied/pinned metadata.

### Safe intent shapes

All dictionaries contain only JSON scalars/lists/dicts; `device.address` is a dictionary of normalized string values, including `type` and PCI `multifunction=off` default where relevant.

```python
# Disk device effect; controller omits identity and uses model/index instead
# of disk target/bus/type/device/format fields.
{
  'version': 1, 'instance_uuid': '<uuid>', 'action': 'attach', 'scope': 'live',
  'device': {
    'kind': 'disk', 'alias': 'ua-<volume uuid>',
    'address': {'type': 'drive', 'controller': '1', 'bus': '0',
                'target': '0', 'unit': '0'},
    'target': 'sdb', 'bus': 'scsi', 'type': 'block',
    'device': 'lun', 'format': 'raw',
  },
  'xml_sha256': '<digest of the exact protected XML string>',
  'identity': {
    'protocol': 'fibre_channel', 'wwid': '3<normalized NAA>',
    'paths': [{'target': '<observed normalized WWPN A>', 'lun': 7}],
    'authorized_paths': [
      {'target': '<authorized WWPN A>', 'lun': 7},
      {'target': '<authorized WWPN B>', 'lun': 7},
    ],
    'multipath': True,
    'connection_ref': {
      'bdm_uuid': '<uuid>', 'volume_id': '<uuid>',
      'connection_sha256': '<exact protected connection_info digest>',
    },
  },
}
{
  'version': 1, 'instance_uuid': '<uuid>', 'action': 'connect',
  'bdm_uuid': '<uuid>', 'attachment_id': '<attachment>', 'volume_id': '<uuid>',
  'connection_sha256': '<digest>',
  'connection_identity': {
    'protocol': 'iscsi', 'paths': [{'target': '<IQN>', 'lun': 7}],
  },
}
```

Both hashes use SHA256 of UTF-8 canonical JSON `jsonutils.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False, default=None)`. For XML the hashed value is a JSON string (not unquoted XML bytes); for connection_info it is a JSON dictionary. Task 3a additionally hashes the complete sealed payload with the same canonical convention. No hash implies encryption or authority.

`identity.paths` records only paths actually verified at initial validation. `identity.authorized_paths` separately preserves the complete normalized Cinder target/LUN allowlist from the original protected connection_info. Every observed path must be in that allowlist. `identity.connection_ref` anchors this authorization to the allocation's BDM UUID, volume UUID and hash of the exact protected connection_info used by disk_config (including its internally derived device path). Save that connection_info in the protected BDM before sealing the device intent. Execution and observation validate every current slave against the sealed **authorized_paths** and saved WWID; they never use the initial observed subset as authorization and never broaden the sealed set from new connection data. An initially unavailable authorized path may appear/recover without a new intent or retry; an actual authorization change still requires a new authorized operation. References/digests are origin evidence; fresh durable BDM selection and journal immutability remain coordinator responsibilities.

## Privileged identity

`nova.privsep.lun_hotplug.inspect_device(device_path, expected, saved_wwid=None) -> safe_identity` accepts only the internal os-brick/BDM path and normalized `{protocol, paths:[{target,lun}]}` from the trusted adapter. It is not a tenant path API. Block stat major/minor must agree with `/sys/dev/block`, whole-device metadata, SCSI subsystem/type 0 and target/LUN (FC `fc_transport/targetH:C:T/port_name`; iSCSI ancestor session and `iscsi_session/sessionN/targetname`). It rejects regular files, partitions, loop, non-SCSI, unrelated transports, stacked/nonmultipath devices, LVM, crypt, mixed/empty multipath slaves, wrong target/LUN and WWID. Every slave must independently identify the same allowed whole LUN/WWID. Device number, slave set and identities are reread to reject disappearance/change during inspection.

Supported WWID forms are sysfs `naa.`/`eui.` and corresponding udev `3...`/`2...`, optionally `mpath-` for DM identifiers, using os-brick's documented prefix mapping. Unknown/T10 representations are conservatively unsupported. Saved WWID and target/LUN mismatch raise fixed `LunHotplugConflict`; unavailable/ambiguous/unsupported metadata raises fixed `LunHotplugUnsupported`. Nothing returns a partial success or paths/credentials.

Per parent's explicit read-only authorization, DM validation includes one narrow **DM_TABLE_STATUS** ioctl on `/dev/mapper/control` opened `O_RDONLY|O_CLOEXEC`. Linux UAPI command `0xc138fd0c`, dm_ioctl size 312, target_spec size 40, ABI major 4. Only NOFLUSH is sent; no STATUS_TABLE, QUERY_INACTIVE_TABLE, IMA or mutating command. The response must identify the same dev number and UUID, active table, exactly one whole-device multipath target, no truncation, valid lengths/alignment/type. No raw buffers are logged/returned. The parser accounts for kernel `data_size` excluding final alignment padding while `target_spec.next` includes it. No block data is opened/read/written and no sysfs write or command is issued.

Primary ABI/transport source checks (not hardware proof):

- [Linux DM UAPI v6.8](https://raw.githubusercontent.com/torvalds/linux/v6.8/include/uapi/linux/dm-ioctl.h)
- [Kernel DM retrieve_status/table_status](https://raw.githubusercontent.com/torvalds/linux/master/drivers/md/dm-ioctl.c)
- [Kernel FC transport](https://www.kernel.org/doc/html/latest/scsi/scsi_fc_transport.html)
- [open-iscsi sysfs implementation](https://raw.githubusercontent.com/open-iscsi/open-iscsi/master/usr/iscsi_sysfs.c)
- Installed `.venv/.../os_brick/initiator/linuxscsi.py` (WWID normalization and LUN addressing), FC `_add_targets_to_connection_properties`, iSCSI `_get_all_targets` were inspected against their actual local implementation.

## TDD and verification

All commands executed in `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`. Every validation invocation captured its own exit code (`rc=$?; ...; exit $rc` or direct tool exit), with no succeeding command masking it. Logs are copied to `task-3b-validation/` next to this report; originals `/tmp/lun-task3b-*.log`.

Common command prefix:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py
```

Identity-only commands omitted NOVA_UNIT_SYNC_TPOOL. Red evidence:

| Log | Test selection after prefix | Exit/result |
| --- | --- | --- |
| identity-red | nova.tests.unit.privsep.test_lun_hotplug | 1; missing production module (new API import error) |
| dm-red | nova.tests.unit.privsep.test_lun_hotplug.DmStatusTest | 1; two missing ioctl/parser API errors |
| native-red | nova.tests.unit.virt.libvirt.test_lun_hotplug | 1; missing native adapter module |
| strict-red | nova.tests.unit.virt.libvirt.test_lun_hotplug | 1; 16 tests, two meaningful failures: wrong-source conflict became UNKNOWN, backend tuple drift accepted |
| mismatch-red | nova.tests.unit.privsep.test_lun_hotplug.IdentityTest.test_wrong_target_lun_and_saved_wwid_fail_closed | 1; wrong exception type for verified mismatch |
| dm-alignment-red | nova.tests.unit.privsep.test_lun_hotplug.DmStatusTest | 1; valid unaligned used-size kernel response rejected |
| refs-red | three newly added tests: IdentityTest.test_identity_disappearing_during_validation_is_unknown; NativeAdapterTest.test_connection_execution_verifies_actual_bdm_references; NativeAdapterTest.test_declared_connection_wwid_cannot_disagree_with_saved_wwid | 1; two failures + missing execution-reference keyword API |
| addressing-red | NativeAdapterTest.test_connection_lun_uses_same_addressing_as_os_brick | 1; expected 16640, got 256 |
| fc-plural-red | NativeAdapterTest.test_fc_plural_wwns_follow_os_brick_target_lun_pairing | 1; valid plural FC data rejected |
| snapshot-red | NativeAdapterTest.test_execute_uses_single_immutable_xml_snapshot | 1; second mutable serialization was used instead of hash-verified XML |
| json-red | NativeAdapterTest.test_device_intent_survives_durable_json_roundtrip | 1; tuple-valued addresses did not equal their durable JSON roundtrip |

All NativeAdapterTest names above have full prefix `nova.tests.unit.virt.libvirt.test_lun_hotplug.`; IdentityTest has `nova.tests.unit.privsep.test_lun_hotplug.`. Green logs corresponding to each stage are retained. Initial identity green attempts exposed test-fixture issues (Nova TestCase.patch signature, macOS temporary path canonicalization, signed macOS makedev for major 253); fixed test doubles only. No harness/dependency/production host adaptations were made. Absent-module RED errors show missing public/internal contracts, not a claim later assertions ran before the module existed.

Final focused GREEN (`json-green.log`): **34 tests, exit 0**. Entire native adapter and privileged identity modules.

Final affected regression command:

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py $(cat .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-2-machine-driver-selection.txt) nova.tests.unit.virt.libvirt.test_lun_topology nova.tests.unit.virt.libvirt.test_config nova.tests.unit.virt.libvirt.volume.test_volume nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.privsep.test_lun_hotplug
```

`regression-final.log`: **472/472 tests passed, exit 0** (141 selected driver + 46 topology + 234 config + 17 volume + 34 new unit tests). Existing pbr/distutils deprecation warning and explicit macOS import/synchronous fake-I/O harness notices remain; output is not warning-free. This is a scoped affected regression selection, not full tox/project suite or asynchronous/runtime acceptance.

`git diff --check`: exit 0. Final cached E/F/W style check, exit 0, `style-green.log` empty:

```sh
PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages .venv/bin/python -m flake8 --isolated --select E,F,W --ignore E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731 nova/privsep/lun_hotplug.py nova/virt/libvirt/lun_hotplug.py nova/virt/libvirt/lun_topology.py nova/tests/unit/privsep/test_lun_hotplug.py nova/tests/unit/virt/libvirt/test_lun_hotplug.py
```

The full existing driver file is not included in that style claim; its only change replaces the previously tested pinning block by the shared helper call. Prior known baseline E501 remains outside this change. Earlier style findings in new files were line wrapping only and were corrected.

## Self-review and limits

Self-review found and fixed before delivery: exact saved backend tuple validation, physical identity mismatch versus unavailable reads, immutable BDM execution references, predeclared/saved WWID conflicts, metadata disappearance reread, Linux target_status alignment semantics, FC plural data and LUN addressing, hash-verified XML single snapshot, and durable JSON address representation. All have failing-before-fix evidence above. Input configs are not logged by this adapter; observations expose state only. No automatic transport cleanup, power action, controller detach, or unjournaled workflow was added.

Existing downstream connector logging was deliberately **not** globally changed, per parent direction. Installed os-brick `utils.trace` masks stringified argument dictionaries with `strutils.mask_password` and dictionary/string results with the matching masking helpers; exception repr is logged as-is. FC `_add_targets_to_connection_properties` logs raw connection_properties at DEBUG; iSCSI `_get_connection_devices` also has a raw dictionary DEBUG log. Thus this task claims no **new adapter** XML/connection-data logging, not complete downstream log suppression/redaction. No shared logger state or dependency code was modified; later coordinator errors/public responses must remain sanitized.

Read-only inspection is tested through realistic temporary sysfs layouts, synthetic block stat values and mocked DM ioctl buffers. Linux privsep invocation, actual DM ABI/control-device access, real sysfs hardware layouts, QEMU/libvirt hotplug semantics, event loss/races, guest behavior, FC/iSCSI SAN, HA, live Cinder and fencing remain unverified. `NOVA_UNIT_SYNC_TPOOL=1` is for fake libvirt only. Metadata rereads reduce obvious races but do not make kernel/device changes atomic; runtime qualification is required. Conservative unsupported layouts/WWID representations remain closed, not silently accepted.

Report/evidence live under ignored `.superpowers`; production/test changes are the six scoped files listed above. No archive, neighboring repository, installed dependency, real host or SAN was modified.


## Review fix: retain complete original authorized path set

Review: `task-3b-review.md`, Important finding. Fix commit: `d983931` — Retain sealed Cinder path authorization across multipath recovery. Only `nova/virt/libvirt/lun_hotplug.py` and its two existing scoped test modules changed; privileged implementation and DM target inspection are unchanged.

The defect was reproduced: Cinder allowed A/LUN7 and B/LUN7, but initial physical validation saw only A. The old device intent kept A as the whole allowlist, so later arrival of B raised Conflict before the native call and returned MISMATCH after attachment. A new operation was not a valid remedy for normal convergence of an already-authorized path under the no-replay contract.

`disk_config` now returns the safe identity shape above: existing protocol/WWID/observed `paths`/multipath evidence plus **authorized_paths** and **connection_ref** (BDM UUID, volume UUID, canonical hash of protected connection_info). It copies both the evidence and original allowlist, validates the schema and observed-subset relationship, and checks evidence protocol consistency. The immutable device intent retains these fields through JSON serialization. Public method signatures are unchanged. `execute_device` and `observe_device` use the sealed full authorized set with saved WWID, independently of which subset was visible at initial validation; neither recomputes or mutates that authorization. No replay or effect retry was introduced.

Focused native tests model changing physical observations at the privsep boundary: B arrival before execution permits exactly one attach; B recovery after attach remains MATCH and does not invoke attach again; mutation of the caller's connection data cannot broaden the sealed copy; unknown target, wrong LUN and changed WWID still reject execution and report MISMATCH without an effect. A separate realistic temporary-sysfs test exercises the actual privileged validator: A-only initial observation, later A+B with the original full allowlist and saved WWID, and rejection after changing B to an unauthorized target. Together these test the adapter's retained authorization and actual slave validation; the adapter test itself is not claimed as native privsep integration.

TDD commands and actual exit codes (full output under `task-3b-validation/`, originals `/tmp/lun-task3b-paths-*.log`):

```sh
NOVA_UNIT_SYNC_TPOOL=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.virt.libvirt.test_lun_hotplug nova.tests.unit.privsep.test_lun_hotplug
```

- `paths-red.log`: **exit 1**, 39 tests, one failure and two errors. Missing behavior was reproduced by post-attach MATCH versus MISMATCH, pre-execution Conflict for already-authorized B, and missing retained authorization/reference fields. Negative target/LUN/WWID and the actual full-allowlist sysfs validation were already passing.
- `paths-green.log`: **exit 0**, **39/39 passed** after implementation. Subsequent final edits only wrap long lines and shorten two new test names; no behavior change.

Final affected regression used exactly the full command recorded earlier (141 driver selections, topology, config, volume, and both new modules). `paths-regression.log`: **exit 0, 477/477 passed**. This supersedes the original 472 count for the current branch. No additional library, harness or broad unrelated suite changes.

Final cached E/F/W check on the three changed files: **exit 0**, `paths-style-green.log` empty; preceding `paths-style.log` retained four long-line findings that were fixed. `git diff --check`: separate command, **exit 0**. Each test/style command captured its own exit status. Existing pbr warning and macOS/fake synchronous-I/O notices remain, and all original Linux/libvirt/SAN/HA and logging qualification limits still apply. The reviewer's original probe demonstrates why the old observed subset is insufficient; the new production intent no longer passes that subset as the privileged allowlist.

Self-review checked immutable deep copies, original protected connection hash, observed-subset validation, full authorization use in both pre-execution and post-effect observation, no mutation/replay, and retained negative target/LUN/WWID behavior. Ready for parent re-review.
