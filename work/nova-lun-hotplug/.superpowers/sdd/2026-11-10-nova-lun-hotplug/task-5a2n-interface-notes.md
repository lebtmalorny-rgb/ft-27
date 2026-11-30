# Task5a2n — checkpoint2 interface adaptation and first RED slice

Preparation only, 2026-11-12. No source release. Read-only inspection anchored
to storage commits `7ab8ab0` and `5e7a182`, after accepted common correction
`e813a94`. Storage snapshot checkpoint3 and full independent storage review
are pending; its author remains sole source/test writer. This ignored note is
the only write. No tests, imports of Nova/dependencies, native/cloud calls,
dependency changes, index or HEAD changes were performed.

Read the NIC brief and preparation, common report and targeted re-review,
umbrella brief/grouping, existing adapter audit and latest checkpoint1/2
storage report sections. Historical report/preparation statements do not
override checkpoint source. This note updates interfaces only; the existing
NIC effect/escape inventory and acceptance matrix remain authoritative.

## Concrete adaptation to current contracts

| Current checkpoint2 interface | NIC/IP adaptation after source release |
| --- | --- |
| `device_mutation_contract.FLOWS`, `request`, `validate_intent`, `validate_result`, `handoff` dispatch to storage-specific contracts. `flow_version` is copied from each request's `version`, not a global latest version. | Add four fixed network kinds and compute phases from the brief with their own initial request version1. Route exact network schemas through a small network contract module. Preserve volume_attach v1/v2 and storage kind/version semantics. API→compute handoff requires the fixed next step and no prior helper phase. |
| `InstanceDeviceMutation.VERSION=MIN_VERSION='1.3'`; `require_contract(2)` is common flow2 support, `require_storage_contract(1 or 2)` is explicitly storage support. | Add explicit network support negotiation through OVO/repository and the private transport peer. An old conductor/receiver must fail before admission/effects; storage support does not imply network support. Allocate the actual OVO version only after checkpoint3/review; do not reserve 1.4 now. Keep production selector/service71/RPC6.7 changes in final5a2z. |
| `storage_mutation.selected_transport` reads a private attribute which normal API construction never sets. Its receiver checks saved identity/generation, claims once, reloads Instance, seals, dispatches and constructs scope only from the winning dispatch. | Follow that authority sequence with a network-specific private selector/receiver. Preserve actual attach `call` and VIF return, detach/IP `cast` and HTTP202. Duplicate/busy delivery cannot return a fabricated successful VIF or reconstruct scope. Saved completed attach output must retain the bounded VIF needed by the ordinary API response. |
| `_AttachInvocation` now provides `native_call`, `check_native`, worker registration, sticky poison and owner-native-thread RPC serialization. `save`, `bind_device` and `save_device_metadata` remain BDM-specific. | Reuse its worker/control implementation, with only a narrow common extraction if needed, and purpose-specific network checkpoint methods. Do not bind a fake BDM or inherit volume metadata authorization. Worker registration must precede launch; `native_call` alone does not account for an IDL transaction which stays queued after its caller returns. All repository/checkpoint/confirm work returns to the creator native thread. |
| `local_chain` accepts ordered `device_metadata_updated` then `bdm_connected` for attach, and delegates separate detach/swap chains. Empty chains still require the immutable dispatch revision; confirmed chains account for the confirm CAS. | Delegate a finite network receipt chain. Keep checkpoint/token/phase/seal/grant/owner and exact contiguous before/committed revisions, payload hashes, output identities and actual stored output validation. Add typed conductor/OVO/repository/DB writers beside their consumers; never relax `_grant`, use generic ORM values, or use `apply_local` during the dispatched helper. |
| DB `finish` has explicit storage branches followed by lifecycle `power_off`. | Add explicit network completion branches before that fallback. Revalidate the exact network/local receipt state, native result and expected topology revision in the same transaction as descriptor update and terminal close. Managed NIC adds/removes change revision once; managed fixed-IP no-change verification does not increment it. Unmanaged completion creates no topology. |
| Storage receiver currently takes the external UUID lock for its whole helper. `capture_unmanaged` and `_ordinary_addition` still store/check whole-domain hashes and disk targets. | Do not copy those constraints onto independent unmanaged NIC operations. Keep the external UUID lock for managed descriptor work, existing per-port/cache/RT synchronization for unmanaged requests, and target-specific NIC verification which permits another admitted distinct-port addition. Preserve target identity/backend/source and address collision checks. Two stale whole-Instance/cache saves must not lose either operation. |
| `interface_attach(baseline, observations, binding)` accepts exact `{port_id, mac}`, delegates strict managed `_addition`, and returns descriptor delta/scopes/hashes. There is no NIC detach or no-change result. | Reuse managed snapshot/address/delta helpers, add strict selected native backend/source binding separately, exact interface removal and no-change verification. Use a NIC-specific unmanaged target proof. Existing storage `capture_disk_detach`, `check_detach_configuration`, `disk_detach` are disk-specific and cannot be relabeled. Qualify actual PCI-backed config shape; standalone hostdev support must be a bounded identity extension or concrete managed preflight refusal, never an unmanaged PCI ban. |
| Storage owned driver/host wrappers qualify storage versions and manufacture storage-specific connector/volume state. | Reuse the explicit-scope/control pattern and safe common host boundary only where applicable; do not require os-brick/Cinder qualification for a NIC. Owned Neutron tenant/admin, Placement and os-vif/backend adapters need their own exact selected dependency version/signature checks. No cached plugin/session mutation or installed dependency edits. |

Current DB `begin` checks overlap using volume IDs only. Network work must bind
an exact target port once known and protect same-port effects without excluding
distinct unmanaged ports. New-port attach cannot invent that ID before Neutron
create returns. Fixed-IP candidate selection remains inside the retained grant:
freeze each copied candidate payload before its update, move to another only
after definite no-effect rejection, and preserve first-match removal. The
network-specific target binding/local receipt checks must account for concurrent
same-port activity; no new durable per-candidate workflow is needed.

The preparation's proposed checkpoint roles still fit: optional exact PCI claim,
bound VIF/cache/request state needed by metadata construction, final native/
metadata/PCI allocation state, verified detach local release, and fixed-IP cache
delta. Their final typed parameter lists and ordering must follow the actual
writers, especially RT saves and refresh-cache decorators. A target PCI receipt
cannot flush unrelated dirty devices; cache/request/metadata writers must merge
and revalidate current state under existing locks. Retain exact resource/provider
generations and provenance for release rather than re-deriving from later cache.

The only decisions to freeze at release are the post-review network support/OVO
version and any shared scope/descriptor extraction changed by checkpoint3.
The brief already resolves transport timing, fixed-IP no-op native semantics,
unmanaged concurrency, owned dependencies and uncertainty; no new product
decision or broad audit is required before beginning the scoped RED slice.

## Minimal first RED slice after explicit release

1. **Producer and admission contract:** a focused network consumer module using
   the existing real conductor/committed-DB fixture pattern. Parameterize the
   four actual API producers with a delayed private transport. Assert one token
   with exact client intent before any Placement/PCI/Neutron/cache/native effect;
   attach waits for and returns a VIF, the other routes cast. Exercise both
   first-LUN admission orders with independent sessions and explicit events;
   losing route has zero effect counters. Add old-network-contract refusal and
   late duplicate receiver assertions. Initial RED should identify absent
   network route/contracts rather than a fixture/import failure.
2. **First actual success and local seam:** new-port and preexisting-port
   no-resource attach through real manager/network orchestration with narrow
   transport/native peers; select running and stopped cases. Assert real VIF/
   cache writes precede metadata reads, exact protected result retains port/MAC/
   provenance/VIF, managed delta closes atomically, and no fabricated BDM exists.
   First receipt tests cover rollback together with the row write, exact lost
   reply replay without another write, and wrong port/owner/revision rejection.
   Extend this same slice for PCI/Placement only after the basic seam is real.
3. **Uncertainty at those seams:** lost Neutron create response sends once,
   records UNKNOWN even without created ID, and sends no delete/unbind/PCI or
   Placement compensation. A detach native timeout/read failure performs no
   finally-unplug or network release. Keep grant/first-LUN exclusion after caller
   timeout and a late worker result. These must exercise actual legacy cleanup
   locations, not only a scope stub.
4. **Small IP/descriptor discriminator:** actual add-IP helper tries a second
   candidate after definite no-effect rejection but not timeout; actual remove
   helper exposes failed update. Successful cache checkpoint retains libvirt
   injection invocation as no-op and managed finish leaves topology revision
   unchanged. A paired distinct-port unmanaged attach test requires both tokens
   to finish without stale cache overwrite or whole-domain-preimage refusal.

Subsequent focused acceptance remains the brief's full matrix: real owned
Neutron/Placement request options, definite generation retry, PCI-backed success,
both OVS backends and queued/TRY_AGAIN uncertainty, LinuxBridge/selected fallback,
native-thread owner marshaling, all typed writer replay/rollback and selected
existing API/RPC/manager/network/libvirt/cache/PCI regressions. This first RED
slice is not a substitute for those checks or grounds for early completion.

Use `validation/run-unit.py` with `PYTHONDONTWRITEBYTECODE=1` and the established
bounded subprocess supervisor, recording exact selector lists and exit/count
evidence. Native-thread/queued-worker tests must not enable a synchronous tpool
shim. No suite was run during this preparation, and no existing GREEN evidence
is promoted to NIC readiness or deployed plugin qualification.

Release condition: storage checkpoint3 complete, independent storage review
accepted, then explicit controller source ownership handoff. Until then, wait.
Events/Manila/PVS boot order remain5a2p; public selector, wire/service closure and
the actual LUN retained connector-scope consumer remain final5a2z. First-LUN
activation remains closed.
