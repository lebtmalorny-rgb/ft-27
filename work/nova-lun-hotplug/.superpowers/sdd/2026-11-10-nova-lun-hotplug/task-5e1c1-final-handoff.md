# Accepted c1 interfaces for c2 and later d/e

ACCEPTED bounded source unit fb68b4649daec738b0373dcb435e03a02e07bfc7..
32301989bb10fecb2c4fd1bded2bc4c8d186c570. Root read full report/raw evidence and
independent review: both verdicts approve, no Critical/Important. M1 warnings/
runner limits retained. Full c/lifecycle/feature not accepted.

## Current contracts

- Migration d8f6a4c1239e after c7e5f3b0128d adds nullable Text
  instance_lun_topologies.boot_policy_anchor; SQLNULL is uninitialized history.
- InstanceLunTopology1.2 MIN1.2, hash b987d898d9a7514712d7a47337a68d86.
- InstanceDeviceMutation1.14 MIN1.14, hash08d46db70100a38971996baafe77f57d.
- Service77 / computeRPC6.12; actual stop floor follows the localpower contract.
- action_receipts.local_power.version2; boot_inputs.version1. Snapshot1 refused,
  not reinterpreted. Full inventory and current storage/CI authority are separate.
- PVS boot request2/contract2, shares contract1. Historical boot request1 decodes
  but cannot authorize fresh legacy policy consumption. Existing PVS state gates
  remain ACTIVE/STOPPED, not the lifecycle power kind's gates.
- machine.boot remains exact five-key version1; schema1/2 meanings unchanged.

boot_policy module supplies exact anchor/publication validation. Initialized
anchor is {version:1, policy:null|{token_id,generation,request_hash},
publication:{token_id,owner_generation,topology_revision,boot_sha256}}.
The publication digest/revision are historical, not always-current topology.
Current resolver checks only its exact terminal/policy references plus existing
latest desired-policy query; bounded anchor_records never copies receipt chains.

New capture protects full nondeleted boot BDMs (local/volume/CDROM/no_device),
NIC UUID/MAC/network, instance default/kernel/image fields and system metadata.
_locked recaptures them. Existing volume attachment/CI remains independent.
Fresh PVS request seals boot_context version1 with semantic topology+revision
or null and checks it at seal/apply/finish under actual owner/barrier.

When latest desired ref equals initialized consumed anchor, historical selected
binding is retained and current_binding=None. No phantom current binding for a
legitimately detached device; complete current inventory is still checked.
Pending/new intent resolves every current selected identity and refuses missing
ones. NULL/no authoritative intent preserves current boot and stays NULL;
ambiguous historical intent needs fresh server-bound existing PVS update.

## Pure consumers and actual writer obligations

lun_boot.prepare_boot_overlay(snapshot_v2,current_boot,generated_default_boot,
frontend) -> BootTransition. See its exact implementation for finite frontend
entry grammar: protected device(type,id), frontend identity/category/binding.
Modes preserve current, apply new replacement, use generated defaults for a
new clear, or retain consumed current order despite changed defaults. Current
and desired are copied data, firmware/origin unchanged, no grants or DB writes.
c2 produces actual one-assembly frontend/default map. Startup restores current
boot and does NOT apply/consume pending desired policy; d/e owns that transition.

Private _promote_schema1 accepts captured source, approved frontend/desired boot,
and two distinct qualified live/config read records bound to current run/owner/
revision. Compares complete machine/device/controller/port/address/association,
returns source copied with schema2/boot only. No adopt(), new allocation or native
proof from a synthetic frontend. d/e produces actual reads and terminal CAS.

Exact future action_receipts.boot_publication grammar is defined by
boot_policy.validate_publication and fully documented in c1 report. Required
terminal row is succeeded/closed start/hard/soft flow2, exact request and owner,
with fixed publication {version,policy,owner_generation,topology_revision,
boot_sha256,boot}. C1 adds NO publisher. d/e must derive it from real confirmed
native outcome and atomically write topology/schema/anchor/power/terminal result.
Future-publication rows seeded directly in tests are explicitly fixtures only.

semantic_topology and explicit projections carry anchor; generic updates reject
forgery/omission of initialized anchor. Partial/descriptor writers preserve it.
Adoption needs exact existing boot continuity and cannot invent/clear an anchor.
release_allocation now also removes exact {uuid:bdm_uuid,volume_id} boot
association for managed allocations lacking preserved_devices descriptors,
preserving all unrelated boot/controllers/addresses/anchor. Actual PVS→fixture
publication→actualdetach→capture→consumedtransition passes; new missing-device
policy refuses. Actual archive/purge retains referenced non-shadow journal rows.

## Evidence and next steps

One cover231/33.412s=228pass3PVS fixture errors; missing Service fixture corrected
and selected7PVS pass0.630s. No claim of one231pass run. Final31path configured
E/F/W (unchangedtoxignore), in-memorycompile and fullrange diffcheck0. Rootread
full report/raw and full review. macOS/import-only/syncTPOOL/knownwarnings remain.

Next c2 brief prepared for actual startup PreparedGuest/materializer; c3 real
firmware provider; d/e real localpower execution/publication. Other lifecycle,
migrations, HA/recovery and realLinux/backend/native qualification still required.
Known delete error and nested-lock cleanup hang remain mandatory5e4/final.
No deployment, native host actions, push/merge or feature activation occurred.
