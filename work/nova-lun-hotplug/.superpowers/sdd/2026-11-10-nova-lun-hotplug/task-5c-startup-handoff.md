# Accepted Task5b to Task5c interface handoff

Task5b is source-scope accepted throughdb5289075e6009fe8449e74a6999f0adadfc8c1e
from3907da9 after full review and I1/M1 re-review. Read task-5b-report.md and
task-5b-rereview.md for exact interfaces and qualification gates. Task5c source
release is now recorded in task-5c-brief.md; this handoff supplements it.

The complete exact contracts are in the report sections Exact interfaces /
versions, Mount restart interface, and Protected original-source handoff. Avoid
another broad audit of predecessors. The prepared5c notes identify the actual
_get_guest_config, pre_live_migration and staged scheduler consumers.

- Accepted OVO VERSION/MIN_VERSION1.8, hash
  1.8-061b5af7a9a37d8270b7a86e1fc31218; service71 and computeRPC6.7 unchanged.
  Qualify the actual receiving contract, not an assumed forever-fixed number.
- startup_admit coherently freezes fresh host/node/task/vm/topology revision and
  volume bindings. startup_check/dispatch/confirm/unknown/finish retain exact
  owner/generation/revision. No compute SQL fallback or authority from stale
  Instance/BDM/serialized topology.
- Session.native dispatches before constructing Invocation(NativeControl).
  connect:<bdm_uuid> binds admitted BDM/volume/attachment/CI/protocol and saved
  allocation WWID. Its confirmation atomically writes only permitted changed
  local device_path/multipath_id with the exact CI receipt.
- The positive5b path covers canonical EXISTING domains, with strict frontend,
  XML source/CI identity and a RUNNING observation. Running guests only plug VIFs;
  original desired power policy is retained. Generalized/missing-domain XML
  regeneration and mixed ordinary-volume restoration are mandatory5c positives.
- Destination native preflight is domainless/read-only and distinct from source
  RUNNING checks. Target connection authority must originate in the actual
  winning fixed lifecycle/delegation contract; do not obtain it by substituting a
  target host into startup authority or by reconstructing a saved phase scope.
  Later actual lifecycle/migration producers must consume that real contract.
- CURRENT and all pending mount child references are restored before host_up,
  under the existing host mount gate. Full lifecycle/umount parents remain5e.
- Source capture is immutable and atomic with its parent receipt; source_retire
  and target_handoff outputs are separately bound to snapshot/grants/generation.
  Generalized ordinary-volume capture remains a later actual producer gate:
  supply useful shared binding/identity primitives in5c and report exact
  integration obligations for5e/f/g/h. Do not silently claim mixed-volume source
  cleanup complete from the LUN-only captured allocation fixture.

The source-files locality gap is tracked in task-5-source-files-handoff.md for
actual lifecycle/transfer producers. It is not resolved by target compatibility
traits, WWID equality, a local path or an etcd lease. All runtime qualification
and full-feature activation limits in the5c brief remain unchanged.

Accepted5b fix db52890 adds a DB-only short publication barrier on the current nova-compute Service row before local LUN/ordinary volume admission and source capture. Exact APIs/lock-order preconditions are in the appended5b fix report. Later producers must invoke capture at its owning OVO/DB boundary, not under an already-held instance or journal lock. Tests should create explicit real Service anchors where appropriate; do not bypass the new guard in production or global fixtures. No OVO/service/RPC version change was made by this fix. Independent re-review closed I1/M1 in source; backend execution remains unqualified.
