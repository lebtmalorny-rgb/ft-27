# Task5a2s — storage wiring preparation

PREPARATION ONLY, 2026-11-12; accepted HEAD `7a221ea899e2dd735d7b1734e198238c8319ece9`. Initial common inspection was
provisional; common5a2i `d84cb72` now remains in combined review fix. Follow the brief’s controller decisions and final
reviewed common report; reviewed common plus separate instruction gates source release. Initial preparation wrote this file
and task-5a2s-brief.md; this follow-up changes ONLY this file. No source/test edits, suites, dependency changes, children,
commits or native/remote actions. Source symbols below are local evidence, not runtime proof. Dependency findings reuse [the
existing audit](task-5a2-adapter-audit.md); follow-up checked only selector/ signature declarations and package metadata, not
library behavior or tests.

## 1. Reuse and gaps at the common boundary

| Current provisional interface | Storage consequence |
| --- | --- |
| `compute/device_mutation.reserve`, manager `_prepare_volume_bdm` | Actual naming/default helper, atomic reservation and API handoff; reuse, do not duplicate default selection. |
| repository `require_v2`, OVO `InstanceDeviceMutation`1.1 | Checks attach2 contract only. New storage methods/kinds need explicit conductor support before effect; document version/fingerprint changes. |
| `dispatch_attach` → `_AttachInvocation.run_helper/bind_device/save/worker/confirm` | Scope exists only after a returned dispatch; attach-specific, not a generic resume engine. Extend named consumers, never instantiate from DISPATCHED/UNKNOWN rows. |
| `write_volume_attach_state`, `bdm_connected` | One exact CI/size checkpoint, immutable dispatch grant and validated local R→R+1 chain. Other real writes need named receipts, not arbitrary dictionaries. |
| libvirt `device_mutation.capture/disk_attach` and DB finish | Pure capture/addition and transactional finish; no actual capture/seal/UUID-lock/native orchestration is wired by common. |
| contract FLOWS / DB begin | Only volume_attach/lifecycle_stop; hosted active/stopped; nonempty admitted_host; attach UUID attachment_id. Detach/swap/snapshot, legacy null attachment and offloaded null host/name are absent. |

Freeze reviewed common first. Retain attach2 semantics and flow1 receipts. Define new kinds/versioned branches explicitly; do
not add optional defaults to old records. Admission must preserve all legitimate ordinary API states with fresh
host/task/state predicates (paused/resized/soft_deleted/shelved included where currently allowed), and retain actual snapshot
rules rather than forcing every route into active/stopped. Offloaded ownership is API-local with explicit null compute host;
this needs real DB admission/authority tests, not a fake host.

## 2. Safe internal integration until final RPC closure

Factor real storage producer/receiver bodies into internal token-aware wrappers; route only through a trusted internal
selection point with production selection closed until full5a2. Tests select it explicitly and use a fixed transport peer
carrying instance UUID/token/handoff_generation/step, never executable callbacks or client-supplied owner IDs. Reuse actual
controller validations/response shaping. A deterministic transport peer delays/drops call/cast replies and invokes the actual
receiver; label this an integration peer, not a completed RPC protocol.

Do not append optional token arguments to existing RPC, advertise71/6.7, or make old6.6 silently execute legacy work. Retain
reserve call; attach/detach/swap and snapshot casts. Later closure owns real `execute_device_mutation` transport, version
rejection, every producer/receiver bypass and rollout drain. Add storage entrypoint guards now for managed/activated guests,
including direct manager calls; lifecycle-owned `remove_volume_connection` callers cannot mint an ordinary token. Full
lifecycle bodies stay5b/5f/5g. New-LUN feature-off does not disable protection for a managed guest. Unactivated unmanaged
calls keep old behavior.

## 3. Runtime orchestration and result boundary

For hosted native work: validate dependency support before effect; claim exact handoff with trusted compute identity; take
`lockutils.lock(instance.uuid, lock_file_prefix='nova-', external=True)` used by `lun_hotplug.Executor.execute`. Under it
reload authority/BDM/topology, strict-capture baseline, seal exact intent, dispatch→scope, run helper once, wait workers,
verify all required observations, confirm and atomic finish. Keep lock across capture→seal→native→verify/finish; never hold DB
transaction over I/O. A previously captured baseline must be revalidated after acquiring the shared lock. Reservation's
in-process naming lock alone does not serialize with native LUN execution. Keep lock ordering consistent; avoid recursive
acquisition in nested helpers. Offloaded has no native UUID-lock requirement; the same database admission barrier still
applies.

Scope retains authority even while caller times out; neither API timeout nor worker timeout authorizes owner transfer or
cleanup. A definitive rejected attempt may follow its fixed policy; an ambiguous/partial attempt latches uncertainty and stops
later mutations. Read polling is allowed but cannot clear that latch. No CONFIRMED receipt until every worker/subcall and
strict outcome settles; protected result output is not a resumable prefix of a failed helper. Conductor/RPCful scope methods
run only in the creator native thread, as the reviewed common interface enforces before effects. Workers get the same explicit
scope only for immutable snapshots, sticky uncertainty and worker accounting; marshal checkpoints/authority/confirmation to
the owner context. Never hold a native mutex across conductor RPC: only short non-yielding state updates may use it. Test a
real native worker reporting failure while owner RPC is pending.

All results carry exact operation/binding and evidence hashes, not raw CI/XML. Named proposed contracts below are deliverable
schemas, not claims of existing code. Freeze exact field allowlists before implementation and preserve public return shapes
separately; no generic `verified=True`/JSON patch input.

| Named result | Required protected fields / consumer |
| --- | --- |
| `StorageDispatchResult` | token, handoff generation, step, saved status/result; busy or saved receipt never carries reconstructed scope. |
| `VolumeReservationResult` | Existing reserve_bdm output (BDM UUID/name/defaults); hosted API returns device_name; offloaded explicitly returns None. |
| `AttachmentReservationResult` | volume_id/bdm_uuid/attachment_id for modern; legacy reservation explicitly tagged, nullable ID never interpreted as modern. |
| `VolumeAttachResult` | Common attach2 identities, attached, verification; bind local CI hash, target/bus/type/source and readonly. Legacy/offloaded need their own fixed verifier/result, not a forged disk_attach result. |
| `VolumeDetachResult` | exact removed BDM/old binding, Cinder branch/outcome, transport/encryptor settlement, domain absence proof or explicit no-domain branch, metadata/removal receipt hashes. |
| `VolumeSwapResult` | old/new IDs and attachments, Cinder migration flag/save_volume_id, final CI hash/size, old-release outcomes, exact BDM rebind receipt and target/source replacement verification. |
| `VolumeAttributesResult` | BDM UUID + exact old binding/preimage, requested delete_on_termination, local receipt; pure no-op can observe without BDM save. |
| `VolumeSnapshotResult` | create/delete, snapshot/volume/BDM/attachment, sealed backing-operation hash, job completion, exact Cinder status result, refreshed CI receipt, unchanged frontend + verified backing/source outcome. |

## 4. Attach/detach and offloaded seams

`compute/api.py:_create_volume_bdm` currently saves delete_on_termination after reserve RPC; put it in exact reservation
semantics. `_attach_volume` destroys BDM on reserve timeout and on later exception; token wrapper must bypass those catches.
`_check_attach_and_reserve_volume` currently attachment_create→BDM save; use create_once dispatch/confirm then atomic bind
before compute handoff. Preserve AZ/microversion/multiattach validation, tag rules and original HTTP device result.

Actual manager attach→`DriverVolumeBlockDevice._volume_attach`/legacy→driver must receive owned Cinder, connector/encryptor
and save scope. Retain successful payloads/order. Scope covers explicit save and update_db finally; add a bounded
`device_metadata_updated` writer for the demonstrated libvirt attach save, with exact before/after device metadata and no
unrelated Instance fields. Manager, block-device and driver failure detach/delete/unreserve/disconnect must not run after
partial/unknown work. Common's CI/size writer cannot silently cover this. Readonly is trusted effective config: CD-ROM always
true; ordinary disk follows `connection_info.data.access_mode` ro/rw (absent means existing default), as
`LibvirtBaseVolumeDriver.get_config` does. Seal resolved mode, compare native config, and extend attach verification;
`readonly == is_cdrom` is insufficient. No caller-provided readonly waiver.

Detach begins before `begin_detaching`; bind exact BDM UUID and attachment identity instead of trusting current Cinder list
alone. Native adapter sends one exact remove per required live/config scope, then strict absence proof before host
disconnect/encryption close. Legacy `attachment_id=None` uses scoped terminate_connection/detach; modern uses exact
attachment_delete. Guard actual BDM destroy, device_metadata save and any cache change with purpose-specific receipts; finish
removal only after those outcomes. Domain missing/error and `_get_guest_disk_device` fallback are not proof of successful
detach.

Offloaded attach uses local reservation with device_name=None, modern attachment complete without connector or explicit legacy
attach; preserve no tag/multiattach. Detach's `_local_cleanup_bdm_volumes` is a lifecycle bulk/best-effort helper: extract
only its exact successful storage calls, including delete-on-termination volume delete, with scoped requests/results and
guarded BDM removal. No domain proof, fake compute handoff or unconditional destruction after Cinder error.

## 5. Swap + attribute PUT and snapshot

Controller `volumes.update`>=2.85 applies attributes FIRST, then swap. One token must begin before `_update_volume_regular`
save and span optional swap; preserve that order and existing old/new-volume error mapping. Standalone attribute PUT uses
atomic exact BDM/preimage CAS+receipt; reject true delete_on_termination for LUN as today. No late unguarded save or second
independent token during swap.

`api.swap_volume` begins detaching then reserves/creates new attachment; its error rollback is effectful. Give these fixed
grants/receipts before compute. Manager `_swap_volume` has termination/delete and migration_completion in finally; move token
success into explicit sequencing, block unknown failure cleanup. Keep returned `(comp_ret, new_cinfo)` semantics: migration
may return OLD UUID as save_volume_id; simple swap returns NEW. Seal migration branch, validate allowed returned ID, normalize
serial/volume_id/nested data.volume_id exactly as today, and use named `bdm_swapped` writer for fixed
CI/attachment/volume/size/source/ destination/snapshot/no_device fields, not common's attach-only CI checkpoint.

Libvirt `_swap_volume` blindly aborts a job, undefines persistent config, copies, waits, pivots/resizes then writes config in
finally. Token path preflights job ownership/state; never blindly abort unrelated/pending work. Preserve successful
copy/pivot/config restoration with scoped single attempts and full completion verification; suppress finally redefinition
after unknown. Driver disconnects old transport only after exact native switch proven; failure must not disconnect new
transport. Preserve existing native-LUKS swap rejection before effects. A source-only swap may have ZERO frontend descriptor
change: verify exact source change and unchanged address/alias/device set, not an invented remove/add delta.

Snapshot API's offline intermediate-merge rejection remains. InstanceNotRunning and swallowed status errors cannot become
success. Use strict scoped `update_snapshot_status_once`: creating/deleting + progress90% is Nova’s completion callback, not
Cinder completion. Send it BEFORE waiting for Cinder. For the supplied PVS remotefs contract, complete create requires exact
snapshot available/100%; complete delete requires exact absence after the known successful callback/native-job chain.
SnapshotIsBusy→available is failed/busy deletion. Sources: cinder-pvs.zip remotefs.py1776-1793,1898-1914; manager.py1340-1346,
1379-1390,1426 (controller brief). Status/404 cannot settle an UNKNOWN callback. Preserve rebase/commit waits and supported
stopped qemu-img work. In `nova/virt/libvirt/driver.py:_volume_snapshot_create`, libvirtError after a quiesced snapshot
currently triggers an unquiesced send. Definite pre-effect unsupported/quiesce rejection may select the existing fallback; an
ambiguous libvirt send must never issue it. `_volume_refresh_connection_info`→`refresh_connection_info` may initialize a
legacy connection and finally save CI: scope both, with `snapshot_connection_refreshed` receipt preserving
multipath/multiattach. Verify backing/job/source/binding and unchanged frontend. Unknown forbids even status/error callback
mutations.

Coverage map for escapes above (all need token-path effect-count tests):

| Actual boundary | Escape to close |
| --- | --- |
| API `_create_volume_bdm/_attach_volume/_check_attach_and_reserve_volume` | post-reserve save, timeout/finally destroy, Cinder create then unguarded bind |
| manager `attach_volume/_attach_volume/_detach_volume`; block-device `_volume_attach/_legacy_volume_attach/_do_detach/update_db` | error delete/unreserve/detach, finally save, BDM removal |
| libvirt `attach_volume/detach_volume/_detach_with_retry` | metadata save, error disconnect, resend, absence catch then disconnect |
| API offloaded routes→`_local_cleanup_bdm_volumes` | best-effort Cinder cleanup/delete and local destroy |
| controller `update/_update_volume_regular`; API/manager swap helpers | attributes-first save, rollback, finally terminate/delete/migration callback, BDM rebind |
| libvirt `swap_volume/_swap_volume` | swallowed abort, undefine/copy/pivot/resize, finally config write, failure/new and success/old disconnect |
| manager snapshot receivers; libvirt snapshot/status/refresh helpers | swallowed disappearance/status error, quiesce resend, job settlement, legacy initialize, finally CI save |

## 6. Minimum dependency/selector contract for this implementation

Choose an EXACT initial source-test tuple, not a >= production claim or an asserted target installed set: os-brick6.11.1,
keystoneauth1 5.10.0, oslo.concurrency7.1.0 (audit), plus installed python-cinderclient9.7.0 (METADATA checked). Before effect
validate versions, selected qualified classes and callable signatures; mismatch fails closed with safe reason. Do not
pin/reinstall dependencies in this task. os-vif4.1.0, neutronclient11.4.1 and openstacksdk4.4.1 belong to NIC, not storage
qualification.

| Selection | Initial supported source-test contract |
| --- | --- |
| CI `driver_volume_type='iscsi'` | Nova `LibvirtISCSIVolumeDriver`→factory protocol `ISCSI`→Linux generic `os_brick.initiator.connectors.iscsi.ISCSIConnector`; `iscsi_iface` unset/default TCP; single and multipath with existing enforce/scan settings. |
| CI `driver_volume_type='fibre_channel'` | Nova `LibvirtFibreChannelVolumeDriver`→`FIBRE_CHANNEL`→generic `os_brick.initiator.connectors.fibre_channel.FibreChannelConnector`; single/multipath. No S390X/PPC64/Windows specialized connector. |
| Encryption absent; native provider `luks` | Preserve unencrypted path; native LUKSv1 uses strict probe/owned format executor and normal existing/new libvirt secret selection. Accept only explicit aliases mapped to `luks` by installed LEGACY_PROVIDER_CLASS_TO_FORMAT_MAP. |
| External provider `luks2`, control_location `front-end` | Owned `os_brick.encryptors.luks.Luks2Encryptor`, inherited LuksEncryptor attach/detach with injected executor; preserve LUKS2 formatting. Native-LUKSv1 swap remains rejected. No automatic switch of encryption backend. |
| Snapshot on existing PVS remotefs attachment | `type='qcow2'`, already attached file-backed disk, exact BDM/serial/source/backing identity; native snapshot/rebase/commit and Cinder callback only. This per-operation selector is independent of the connect allowlist: no new NFS connector/mount qualification; legacy CI refresh separately invokes initialize_once. |

Other selectors (`iser`, RBD/vendor/local connect, netfs snapshot source, custom iSCSI iface, plain/custom encryptor, special
architectures) are outside this minimum. Reject before the relevant mutation; preserve old unactivated ordinary behavior. If
discovered only after Cinder reserve/update, retain BDM/ attachment and token; never unsafe fallback or automatic cleanup.
Validate the configured permitted set before admission, and selected CI/provider again before connect/format/native effect.
Broader qualification remains explicit before activation; this minimum is not closure of all existing ordinary functionality.

Private-interface contract tests MUST execute the installed implementations via owned adapters and native peers, not stub away
the following unsafe seams. These are required tests, NOT tests run or passed by this preparation:

| Installed interface (os-brick6.11.1; `self` omitted) | Signature / required evidence |
| --- | --- |
| ISCSIConnector | `connect_volume(connection_properties)`, `_connect_single_volume(connection_properties)`, `_connect_multipath_volume(connection_properties)`, `_connect_vol(rescans,props,data)`, `_connect_to_iscsi_portal_unsafe(connection_properties)`; preserve synchronized portal wrapper and discovery, stop retry after unknown, join/register all workers. |
| iSCSI cleanup/disconnect | `_cleanup_connection(connection_properties,ips_iqns_luns=None,force=False,ignore_errors=False,device_info=None,is_disconnect_call=False)`, `disconnect_volume(connection_properties,device_info,force=False,ignore_errors=False)`; no forced cleanup after uncertain connect. |
| FibreChannelConnector | `connect_volume(connection_properties)`, `disconnect_volume(connection_properties,device_info,force=False,ignore_errors=False)`, `_remove_devices(connection_properties,devices,device_info,force,exc)`; strict complete disconnect and preserved shared-target policy. |
| Executor/symlink | Executor constructor `(root_helper,execute=None,*args,**kwargs)`; `utils.connect_volume_prepare_result(func)`, direct `privileged.rootwrap.link_root(target,link_name,force=True)`; injected executor alone misses symlink+error disconnect. |
| Encryptor | base constructor `(root_helper,connection_info,keymgr,execute=None,*args,**kwargs)`, `luks.is_luks(root_helper,device,execute=None)`, LuksEncryptor `attach_volume(context,**kwargs)`, `detach_volume(**kwargs)`, `_format_volume(passphrase,**kwargs)` and Luks2 override→`_format_luks_volume(passphrase,version,**kwargs)`; one mutating attempt, strict probe/no-format-on-error. |

Scoped Cinder methods: reviewed attachment_*_once with payload equivalence; add begin/roll_detaching, reserve/unreserve,
initialize/terminate, attach/detach, migrate_volume_completion, volume delete and snapshot status as reached. Legacy
initialize cleans up on error; detach/terminate retry500. Request scope disables connect/status retries, reauth and redirects;
never modify shared session policy. Keep synchronization/discovery and definite-rejection semantics, no copied
libraries/decorator unwrapping/global patches. Late selection failure retains already acquired resources. No
hardware/daemon/libvirt production proof claimed.

## 7. Focused acceptance and precise release risks

* Actual API/controller→begin DB→delayed reserve receiver→Cinder→delayed final
  receiver→real helper with native peers. Pause each gap; first-LUN and ordinary
  both admission orders in independent committed sessions, zero losing effects.
* Hosted active/stopped, managed/unmanaged, CD-ROM and ordinary disk ro/rw;
  modern and legacy iSCSI/FC attach/detach, single/multipath, native LUKSv1 and
  external LUKSv2, existing/new secrets, offloaded successes; independent unmanaged tokens complete;
  valid scopes/source binding and unchanged unrelated addresses/controllers.
* Caller timeout after claim: original receiver completes once, late reply is
  observed, BDM remains; duplicate delivery cannot send. Pause pre/post dispatch
  vs revoke, stale owner/host/BDM and lost local/finish replies; exact receipt replay.
* Lost500/504, libvirt remove/pivot timeout, symlink/worker/probe/status/refresh
  failure: one send, no automatic cleanup/second attempt; grant blocks LUN even
  when XML matches or a later subcall succeeds. Assert mutation counts directly.
* Swap migration vs replacement ID, combined PUT ordering, source-only delta,
  snapshot completed jobs/status and offline rejection; local writer rollback,
  immutable-grant chain and atomic topology/receipt/closure. Real conductor with
  compute SQL disabled; public/safe outputs exclude CI/XML/credentials.

Release blockers: reviewed common owner-thread interface/fix and explicit source release; implement and pass the named
adapter/local-receipt tests above. Snapshot terminal rules and initial dependency tuple are decided, not open questions. Do
not widen selectors without bounded evidence; other deployed dependencies and native versions remain qualification work before
activation. Final closure must test the actual advertised RPC/service contract. Remaining risks: absent real RPC/service
advertisement and global writer closure; no remote evidence provider to settle lost Cinder requests; pre-upgrade work must be
drained. Selected regressions and peer tests prove source behavior only.

## Controller follow-up: cryptsetup negative probe is not exit-code-only

Pinned official cryptsetup v2.7.5 source was inspected2026-11-12:
[action_isLuks](https://gitlab.com/cryptsetup/cryptsetup/-/blob/v2.7.5/src/cryptsetup.c#L2415-2432)
passes through initialization/load failures;
[translate_errno](https://gitlab.com/cryptsetup/cryptsetup/-/blob/v2.7.5/src/utils_tools.c#L204-220)
maps EINVAL, ENOENT, ENOSYS and unlisted errors, including EIO, to exit1.
Consequently exit1 alone, even with quiet/empty stderr, cannot prove non-LUKS.
This is source evidence for that pinned upstream version, not the deployed tool.
The scoped probe must distinguish trustworthy negative identification from
read/device/unsupported failures before allowing formatting. Preserve supported
new encrypted-volume success using a concrete qualified probe contract; test
same-exit-code I/O/unsupported failure with zero format. Report a necessary
bounded privilege/helper seam rather than treating a generic error as false or
claiming encrypted support without a positive path. No native probe was run.

For the same pinned version,
[LUKS1](https://gitlab.com/cryptsetup/cryptsetup/-/blob/v2.7.5/lib/luks1/luks.h#L37-58)
starts with LUKS magic at zero;
[LUKS2](https://gitlab.com/cryptsetup/cryptsetup/-/blob/v2.7.5/lib/luks2/luks2.h#L125-143)
uses a4096-byte binary header and secondary candidates16,32,64,128,256,512KiB,
1,2,4MiB when the primary is unusable. Its secondary magic is SKUL followed by
the same two suffix bytes. A conservative signature refusal needs no new JSON
or checksum parser; limited zero-header reads do not prove an entirely blank
device. Bind every read to the connector-selected device and reject short/I/O
failure, drift and unsupported metadata rather than formatting on ambiguity.

Default `isLuks` is also not guaranteed read-only:
[crypt_load](https://gitlab.com/cryptsetup/cryptsetup/-/blob/v2.7.5/lib/setup.c#L1114-1139)
can reach [LUKS2 auto-recovery](https://gitlab.com/cryptsetup/cryptsetup/-/blob/v2.7.5/lib/luks2/luks2_json_metadata.c#L1091-1124),
which may [rewrite a damaged header copy](https://gitlab.com/cryptsetup/cryptsetup/-/blob/v2.7.5/lib/luks2/luks2_disk_metadata.c#L642-680).
Keep any such tool execution inside the retained grant; prefer strictly read-only
probe operations for identification. Do not add repair or disable ordinary
cryptsetup-open locking. Existing supported open/format behavior remains scoped.
