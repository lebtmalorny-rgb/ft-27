# Task5a2i — common receiver, retained-grant local write and descriptor finish

PREPARATION ONLY, 2026-11-12. Read final5a1 report first; inspected named
interfaces at `cff3db63025e95038c4ac1e1b4323099effa7d95`. Independent5a1 review
is pending; its shadow_instances admission-counter migration fix is pending.
Rebase this proposal on the final reviewed interface before source release.
No source/test edits, suites, dependencies, children, commits or native/remote
actions were performed. This brief and updated5a2 preparation are the only writes.

This is the first internal5a2 package, not standalone ordinary admission or
feature completion. No public API routing, service71/RPC6.7 advertisement,
new feature activation or broad lifecycle implementation belongs here.
The complete5a2 coverage map and5b-h remain mandatory. Storage/NIC packages
must actually use these primitives before the whole5a2 contract can pass.

## Observed foundation and concrete extension

* `device_mutation_repository` returns detached snapshots via ID-only OVO
  actions; OVO method is `handoff_owner`, facade/DB method is `handoff`.
* Flow1 currently implements reserve_bdm, attachment_create, bind_attachment,
  compute_volume_attach; attach request has disk/CD-ROM/device/tag/deletion
  semantics, but not all real reservation inputs or ordinary instance states.
* `db.device_mutation.apply_local` uses `_sealed` → `_phase_authority` →
  `_no_inflight`, so cannot write while any helper is DISPATCHED.
* `_grant` requires record.revision == immutable dispatch grant.revision;
  even a legitimate guarded local CAS would prevent later confirm/unknown.
* `finish` rejects volume_attach with managed topology. Its current final
  receipt `{volume_id,bdm_uuid,attachment_id,attached}` cannot prove a descriptor
  delta. Extend that concrete flow/result, not a generic invariant=True flag.
* `manager.reserve_block_device_name` computes through actual
  `_get_device_name_for_instance` then new_bdm.create. DB apply_local already
  performs exact duplicate volume/name/UUID checks but does not share all real
  BDM defaults/semantics. Preserve helper behavior when extracting preparation.
* `DriverVolumeBlockDevice._volume_attach` saves CI before attachment_complete;
  `attach` also has `@update_db`, whose finally unconditionally calls save.
  A callback only at the explicit save misses the failure/final-return path.

Controller accepts a purpose-specific in-grant writer plus immutable grant and
exact bounded local receipt revision chain. Preserve existing5a1 no-inflight /
normal phase authority; no generic ORM dictionary, callable or bypass argument.

## Consumer-driven files and boundaries

Extend existing contract/repository/OVO/DB modules and their focused tests;
add a small compute coordinator/scope module and pure ordinary descriptor
validator beside existing libvirt topology helpers. Limit manager changes to
shared reservation preparation and an internal reserve consumer. Add scoped
block-device save handling needed by the real upcoming volume-attach consumer.
Do not touch API controllers, RPC version catalog, installed dependencies or
unrelated native backends here. Audit final object method/version changes and
fingerprint; incompatible conductor object support fails before local effects.

### Actual reserve path and receiver handoff

1. Internal receiver takes exact instance/token/handoff_generation/step, derives
   trusted local compute identity and fresh per-invocation receiver UUID, loads
   repository record, verifies instance/project/host/fixed step then claims CAS.
   Do not take a client-supplied receiver identity or executable method name.
   Only a returned winning claim proceeds. Lost claim reply/duplicate delivery
   observes saved status/result or busy, never reconstructs live execution.
2. Implement only real `reserve_bdm` dispatch here. Factor capability/tag/
   multiattach validation and candidate construction from existing manager
   reservation; run real `_get_device_name_for_instance`, including driver /
   existing fallback selection, under current instance naming lock. Existing
   legacy reserve entrypoint uses the same preparation and its normal create.
3. Token consumer passes fixed complete reservation semantics, seals chosen
   BDM UUID/name, applies existing atomic reserve_bdm writer, obtains exact
   committed BDM result then hands off to API `reserve_attachment`. No native
   send grant is needed for this wholly local reservation. Competing stale
   candidate loses DB name/volume uniqueness validation without changing name
   or replaying the operation automatically.
4. Return protected record/reservation/handoff identity; response loss never
   destroys BDM. Handoff response loss is read from saved handoff/receipt; it
   does not release the claimed original receiver or mint a new token.
5. Keep dispatcher internal, invoked by targeted tests/consumer code only.
   Public compute RPC wrapper and API producer wire-up arrive with storage;
   no partially functional manager RPC endpoint advertised under old6.6.

Before implementation, reconcile disk_bus, device_type default normalization,
multiattach capability input, boot_index and nullable defaults with the actual
ordinary helper. Seal these facts, do not read mutable caller objects later.
Use exact request/flow compatibility: existing protected records cannot be
silently rewritten/defaulted into a new contract. Choose a versioned branch
or explicitly reject missing required inputs before effect; retain old receipts.

### Purpose-specific local receipt within compute_volume_attach

Proposed facade/OVO/DB method (name may change after5a1 review):

```text
write_volume_attach_state(context, token_id, *, expected_revision, owner,
                         grant, bdm_uuid, volume_id, attachment_id,
                         connection_info, volume_size) -> record
```

This is only new flow2's supported compute_volume_attach branch and fixed local
checkpoint `bdm_connected`, not a general save operation. Bind resource IDs to
the immutable helper intent and bind device_name/bus/type/deletion/tag to its
reservation/request; they cannot be modified via this writer. Persist only
protected CI and size required by the actual helper save. Storage adds any
demonstrated additional save field/branch with its consumer and tests.

Transaction contract:

1. Same instance barrier → topology → mutation row order; require current
   status/host/state/owner/revision, exact stored DISPATCHED parent grant and
   sealed resource identities/topology revision. UNKNOWN/ABA invalidation or
   authority loss rejects. Require exact live BDM UUID/volume/attachment binding.
2. Validate fixed CI/size types, canonical input hash and expected previous BDM
   state; no source/client credentials enter logs/public output. Parent seal
   identifies this allowed checkpoint, not its later discovered CI value.
3. Atomically update BDM and append one immutable protected local receipt in
   `phases[compute_volume_attach].local_receipts.bdm_connected`: checkpoint,
   token/parent phase/seal/grant/owner generation, input/output hashes,
   before_revision and committed_revision, exact resource/output identities.
   The parent stays DISPATCHED; do not write a CONFIRMED parent phase result.
4. Immutable grant.revision remains dispatch revision R. For this explicitly
   allowed helper only, validate a contiguous complete receipt chain from R
   to current revision; each link is a permitted same-grant local write. Here
   the bound is one checkpoint: zero receipts→R, one→R+1. Other phases retain
   existing exact revision rule. Do not replace equality with <= or infer
   validity merely from the number of receipts. Check actual links/hashes.
5. Confirm/mark_unknown use current expected_revision plus original grant,
   this narrow chain validator and normal current authority. Parent result
   records original dispatch_revision and exact local-receipt hash. Unrelated
   CAS, owner change or ABA cannot be explained by that chain.
6. Lost local reply: read exact receipt or accept exact original request replay
   only after scope/current authority checks; no second BDM write, receipt or
   revision advance. Changed payload/grant conflicts. A read of saved receipt
   never revives an interrupted helper or authorizes a native send.

Use an explicit invocation-owned scope at the real DriverVolumeBlockDevice
save seam, including update_db finally; no global monkeypatch of save/OVO.
Normal explicit save creates bdm_connected; normal final duplicate save uses
the same exact receipt. Error/uncertainty must stop finally mutation, retaining
any already committed receipt and the unresolved parent. Do not save partial
CI from a failed helper or allow cleanup through this writer. Legacy saves
remain unchanged. Consumer tests drive actual helper/save dispatch with native
peers stubbed; full nested retry/cleanup qualification remains storage package.

### Invocation scope (not another durable workflow)

Own exact token/owner/grant and current detached snapshot; serialize local
receipt operations so parallel workers cannot invent divergent revision chains.
Pass the same thread-safe scope explicitly to spawned helper workers. Sticky
uncertainty/incomplete status blocks subsequent mutations and confirmation;
read polling and proven rejected-attempt retries stay distinguishable.
Only the invocation that received dispatch may begin its retained helper once.
No owner transfer/revoke while it runs, even before its first physical send.
Scope is not serialized into RPC, inferred from ContextVars or reconstructed
from a row. Scope final success requires every worker/subcall settled and the
exact strict native verification result; tests cannot substitute a busy helper's
local save for complete native success. An earlier unknown is never cleared.

Review-fix clarification: state snapshots, sticky uncertainty and explicit
worker registration/settlement must support both greenlets and original native
threads under Nova monkey patching. RPCful operations may require the creator's
native thread, provided cross-thread calls reject before any effect and storage
adapters explicitly marshal them to that context. Serialize those operations
cooperatively across owner-thread greenlets. Native mutex critical sections must
be short and non-yielding, without RPC, callbacks or lazy OVO access; replacing
the patched lock with an OS lock held over conductor calls is not sufficient.
Regression evidence must include real native-thread contention and a yielding
conductor boundary, not only a GreenPool. This is the bounded common interface,
not a new worker queue or general concurrency framework.

### Atomic descriptor completion

Reuse ordinary descriptors from `lun_topology._snapshot/_same_device`:
identity/address/model/alias/shape. `NativeAdapter._descriptor` is LUN-specific
and must not be reused as if it supported ordinary disks/CD-ROM/NICs. Preserve
machine, PCI/USB controllers, managed controllers/allocations and every unrelated
descriptor; canonical address comparison handles equivalent numeric spelling.

Pure primitive accepts exact captured before/after snapshots, immutable resource
binding and fixed operation delta. Initially implement disk attach plus the
interface identity/validation primitive needed by NIC; don't add a generic
JSON patch engine or unused PCI/share DB writers. Storage/NIC add their fixed
remove/replace consumers with relevant saved identities, never current cache
guesswork. NIC pure fixtures do not claim a wired NIC flow in this unit.

Before native helper: under applicable UUID lock, verify stored topology and
capture canonical baseline; bind baseline hash, expected topology revision,
exact resource/name or port/MAC and required domain scopes in helper seal.
After complete helper: verify required live/config observations, exact target
delta, no unexpected additions/deletions/address changes, and preserved managed
LUN identities. Running guest requires live+config; stopped uses valid persistent
scope without fabricated running observation. Offloaded later uses its separate
no-domain contract. XML/observation cannot settle an unknown native attempt.
Frontend descriptors omit backend paths and some disk properties: separately
validate target-to-BDM/volume/attachment binding, source/transport outcome and
CD-ROM readonly semantics; NIC identity binds exact saved port/MAC. A matching
target name alone is not proof the correct volume was attached.

Confirm persists the computed bounded delta/baseline/result hashes, exact
resource binding and verification scopes in protected helper result alongside
the local receipt hash; raw XML and CI are never public. DB validates structure
and linkage; native truth is established by trusted coordinator, not a tenant
proof or arbitrary `verified=True`. Existing helper partial-return flags are
insufficient for this new completion contract.

Extend concrete volume_attach finish, not a standalone topology overwrite:
under barrier/locks, require no unresolved grant, all named results and matching
BDM/local receipt, topology revision/baseline and exact stored descriptor
preimage. Apply only validated target addition; leave unrelated descriptors,
machine/controllers/allocations/active LUN pointer untouched. Increment topology
revision once and commit topology delta + named terminal receipt + token closure
in the SAME transaction. Clear only task state actually owned by this token.
Failure rolls back all; terminal exact replay returns receipt without second
increment. Unmanaged finish must not create a topology. NIC later calls the
same pure validation/atomic-update primitive through its own fixed finish kind.

## Focused acceptance after explicit source release

* Actual manager name selection → real repository/conductor reserve → API
  handoff, two unmanaged candidates and managed/first-LUN exclusion; requested
  device and disk/CD-ROM defaults match legacy behavior. No mocked conflict.
* Actual block-device explicit/finally save dispatch: successful CI write,
  exact duplicate, unknown before save, error after committed save; zero hidden
  fallback OVO writes or cleanup. Concurrent unscoped helper remains unchanged.
* R→R+1 local receipt→parent confirm with immutable grant; rollback injected
  between BDM and receipt; lost reply exact replay, wrong BDM/attachment/output,
  broken/extra link, stale owner, unrelated revision and ABA reject. Parent
  DISPATCHED/UNKNOWN still blocks handoff/revoke/finish/first-LUN admission.
* Real conductor serialization with compute SQL disabled, detached scope data,
  native callbacks outside transactions, lost claim/dispatch producing zero
  sends, delayed winning receiver after caller timeout, worker uncertainty latch.
* Pure disk/CD-ROM and NIC descriptor fixtures; unrelated disk/NIC/USB/PCI
  drift, alias/address collisions, wrong machine/resource/scope reject. Running
  and stopped positives; no unknown-outcome release based on matching XML.
* Real DB managed volume_attach completion: exact delta, unchanged unrelated
  fields, topology/receipt/closure rollback together, stale topology/BDM/partial
  helper reject, lost finish reply closes once; unmanaged creates no topology.
* Existing reservation/volume and DB/OVO/conductor/LUN regressions selected by
  actual touched behavior. Retain current runner/log provenance; no repeated
  broad review/suite per coverage item, no native or unavailable DB claim.

## Handoff decisions / remaining dependencies

Narrow writer + immutable grant/validated receipt chain is controller-approved.
Keep five5a2 packages: common foundation; storage (including swap/snapshot/BDM
PUT); NIC/fixed-IP; PVS/shares/events; administrator/closure. Smaller splits
require demonstrated size/risk, not automatic repetition of ten broad reviews.
Before implementation freeze reviewed5a1 base, object compatibility and exact
reservation schema/defaults. Reconcile parent receipt schema with review fixes.
The declared one-checkpoint BDM writer is intentionally concrete: if real
successful helper mutates another field or requires a distinct checkpoint,
show that actual call/ordering and add only that bounded case. Full adapters,
safe direct-call rejection and feature/version rollout remain later5a2 work.


## Controller version decision before source release

Use volume_attach flow version2 for complete reservation, in-grant local
receipt and descriptor-result semantics. Retain flow1 records/readability and
immutable receipts; never reinterpret/default an existing1 record into2. The
new receiver rejects incompatible flow before effects. Use OVO1.1 with explicit
minimum supported contract for the new methods before any protected/native
work; no silent backport. This changes internal contracts, not public ordinary
HTTP semantics. Take reservation defaults from the actual shared legacy
candidate helper and seal the resulting exact values. The one checkpoint may
be extended only when the actual successful helper demonstrates another
necessary write; preserve a bounded explicitly named receipt chain. Rebase on
the accepted5a1 shadow-migration correction, not its earlier defective schema.
