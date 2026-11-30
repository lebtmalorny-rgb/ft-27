# Spec Compliance

**✅ Spec compliant within the sole I4 correction scope. I4 closed.** The actual serving engine and cached expected engine must now each match the freshly resolved authoritative mapping URL before the same-engine shortcut can succeed. No new Critical or Important finding.

**Quality verdict: Approved for this scoped correction.** Root retains full Task5d acceptance and subsequent source-release authority; this review does not release Task5e or qualify the whole branch/runtime.

## Scope and complete coverage

BASE `2ba5d9b7d242eaa7f07938972c6c96e9e0a96678` -> HEAD `1fe710bb5484e12afa41972f48d04e196bdafcef`. Read the complete `task-5d-i4-brief.md`, including the strengthened canonical-connector/delegate-baseline requirement, and complete I4 appendix in `task-5d-report.md` (899–end). The original binding global constraints and reviewer rubric remain applicable.

Read the full supplied `.superpowers/sdd/review-2ba5d9b..1fe710b.diff` once, lines1–265 to EOF in one bounded chunk: two files,130insertions, no deletions. No regenerated diff, git commands, source/index/HEAD/branch writes, child agents, dependency changes or supplied-suite/style reruns. No probe was needed: the exact new guard and the discriminating supplied tests answer the prior doubt. Only this ignored final report was written. Root supplied exact HEAD/parent/clean and raw test/static verification.

## I4 closure and strengths

- **Current authority is independent of the UUID cache:** `nova/db/main/lun_target.py:63` parses the freshly loaded/resolved `cell.database_connection`; `engine.url != current_url` refuses before `set_target_cell` or cached-engine equality. This directly closes the reviewed warm-cache/same-cell-UUID database-change bypass. Parsing a string with SQLAlchemy make_url is a bounded local operation; the added path does not load a DB plugin, dereference a URI, open the changed file path or connect to that changed database.
- **Cached expected identity is checked too:** `nova/db/main/lun_target.py:74` rejects an expected engine whose URL differs from the same fresh mapping. The existing distinct-engine SQLite refusal and exact non-SQLite URL comparison remain immediately afterward. The original serving manager is still retained, not redirected to make a mismatched call valid.
- **No parser exception context leaks:** `nova/db/main/lun_target.py:65` catches ArgumentError/TypeError/ValueError and raises the fixed conflict after leaving the parser exception scope. No URL logging, receipt field or public-response expansion is added. `nova/tests/unit/compute/test_lun_target.py:271` covers malformed text, invalid port and empty identity, checks the sentinel is absent from error text and exception context is None.
- **The positive fixture represents actual identity:** `nova/tests/unit/compute/test_lun_target.py:25` persists cell2's actual SQLite engine URL and adds that URL as a fixture-routing key for the same existing manager. It does not replace engine.url, production mapping getters, the authority helper or production cache functions. `:197` warms the real context path and asserts both persisted URL equality and cached-engine identity before the negative.
- **Helper regression is discriminating:** `nova/tests/unit/compute/test_lun_target.py:217` first has the valid unchanged baseline, persists a different connection for the same UUID, reloads the actual mapping, confirms the stale cache remains, and requires refusal with the saved record/events unchanged. It does not manufacture invalid connector input to obtain a conflict.
- **Actual conductor writer regression is stronger than the prior helper-only proof:** `nova/tests/unit/compute/test_lun_target.py:235` uses the production connector_evidence constructor, successfully delegates through real context/OVO serialization with compute SQL disabled, snapshots the full serialized record, changes the same-UUID mapping, and requires target_claim refusal. The full record remains equal afterward, including revision, phases and existing destination/local receipts; the wire context lacks a trusted cell marker. This is valid writer-boundary evidence. No native/storage effect is asserted.
- **Independent SQLite engines remain distinguishable:** `nova/tests/unit/compute/test_lun_target.py:288` makes both persisted mapping URLs valid, prewarms the other cache and proves equal SQLite URLs but different engine identities. Existing source/target/instance/serving mismatch negatives now use canonical connector envelopes, removing the prior unrelated connector-shape refusal route.

## Findings

### Critical

None identified.

### Important

None identified. I4 is closed by the production guard plus helper and real-conductor regression evidence. Original I1/I2/I3 and M2 remain closed from the preceding scoped reviews; these two changed files do not reopen their implementations.

### Minor

**M1 retained, nonblocking:** the supplied outputs retain capability/vendor/tpool banners and existing dependency/policy deprecation warnings. They remain classified environment/fixture limitations. No dependency installation or warning suppression was introduced, and no pristine-output/native qualification claim is made.

## Boundary checks and method notes

- The complete production delta is13added lines in `nova/db/main/lun_target.py`, plus imports. Source inspection establishes ordering: existing SQL prohibition/actual manager and journal observation/API mapping checks; fresh parsed mapping comparison; expected cache URL comparison; original distinct-engine checks; original-manager pin. No owner/revision/source-cell/BDM/target/provider/grant logic was removed or changed.
- The unchanged wrapper at `nova/db/main/lun_target.py:86` and its delegate/claim/check/connection/dispatch/confirm/unknown consumers were already bounded-reviewed in the immediately preceding correction. This fix leaves that common entry intact, including API mapping reads outside the held writer transaction and session bind identity recheck before mutation. No whole-file reread or broader cache audit was performed.
- No new outside-diff dependency inspection was necessary. The preceding review established the actual `get_engine`/manager decorators, UUID-only `set_target_cell` behavior, fresh CellMapping URL resolution, RequestContext serialization and real ConductorWire boundary. This review used the complete new diff to verify that the correction executes before those unchanged mechanisms. A narrow rg lookup supplied current definition line numbers only.
- Exact SQLAlchemy URL value equality remains a conservative configuration identity rule: driver, credentials, database, host/port and query parameters participate. This is not database-equivalence discovery. Source/expected engine equality does not waive the fresh URL comparison, and global CELL_CACHE/RequestContext serialization/DB factories are unchanged.

## Supplied evidence and attempt classification

No author suite was rerun by this reviewer. Root read the raw evidence; the report and changed tests were assessed together:

- Initial focused RED:3tests/2failures. Stale helper identity and malformed mapping were behavioral failures. Its conductor refusal was nondiagnostic because the old fixture supplied a raw connector.
- Strengthened conductor first attempt:1fixture error at baseline connector validation; not a valid positive or DB identity failure.
- Strengthened conductor RED2: actual valid baseline delegation succeeded, then target_claim returned a changed destination-owner receipt after the same-UUID mapping change instead of conflicting. This is a directly observed writer regression, stronger than the prior review's helper-only failure.
- Focused GREEN:3/3, exit0, using the strengthened baseline/claim scenario and malformed/empty identity controls.
- Complete covering target module:45/45 in16.888s, exit0, no skips. Covers the added tests and existing SQL-disabled/lost-marker, complete-BDM/proposal, target progression/pre-live/unknown and offloaded contracts. It is not a rerun or relabeling of earlier82/268/100 matrices.
- Initial changed-path style:two E501 findings; both corrected by comment shortening/assertion wrapping with reported AST equality. Final complete two-file style, compile and fix/full-base diff checks pass. No semantic source edit followed45; no runtime proof follows from compilation/style.
- Earlier mapping-negative raw-connector results are explicitly withdrawn as discriminating mapping evidence. The updated tests' valid envelopes and successful delegate baseline resolve that weakness without a production storage-contract change. Prior raw logs and reviewer nondiagnostic attempts remain historical, not silently recast as successful proof.

## Cross-task and operational uncertainties

- ⚠️ Exact non-SQLite URL matching is source-verified, not tested against live MySQL/MariaDB/PostgreSQL or deployment aliases. The fixture's real SQLite engines and real object/handler serialization do not prove production isolation, broker routing or multi-cell deployment compatibility. Conservative refusal of equivalent aliases/credential/driver spellings remains documented.
- ⚠️ API mapping availability remains a dependency for target receipt progression. This correction prevents stale identity acceptance; it does not create a distributed transaction with the API DB or a database-identity platform.
- ⚠️ Future PVS desired-boot transition remains Task5e; captured current boot must not be replaced by future policy without its protected lifecycle transition.
- ⚠️ Foreign-origin firmware/NVRAM target use remains held until the specified protected resource readiness/ownership/relocation receipt is integrated in5e/f/g/h. Read-only compatibility still precedes effectful preparation; this correction adds no producer or file authority.
- ⚠️ Mandatory5e–h/6/7, real backend isolation qualification, installed nested-FC liveness, PVS access-principal/NFS/shared-CephX and managed-LUN extension holds, disabled-default policy, and Linux/QEMU/SAN/guest/firmware/HA qualification remain unchanged.

## Assessment

**I4 closed. Spec: compliant for this correction. Quality: Approved.** The fresh authoritative URL is checked before cache reuse and before any serving-cell mutation, with a valid unchanged baseline, direct helper refusal and actual SQL-disabled conductor claim refusal preserving the complete receipt. Root may assess Task5d source-scope acceptance using this closure and the preceding reviews; no whole-feature/runtime acceptance or Task5e release is implied.
