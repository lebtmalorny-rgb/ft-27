# Spec Compliance

**❌ Needs fixes — Important I4.** I2 (atomic boot release), I3 (qualified local/image BDM association and complete consumers), and M2 (supported semantic boot hashing) are closed in this correction. The newly authorized serving-cell proof can nevertheless accept an obsolete database binding from the UUID-only cell cache after the authoritative mapping's database connection changes.

**Quality verdict: Needs fixes.** No Critical finding. I4 is confirmed at the actual proof helper with a positive baseline and persisted current mapping change; the later writer consequence is source-backed, not represented as a demonstrated remote mutation.

## Scope, method and complete package coverage

BASE `4a84762d9a5df8c4991f04786edd46fe9ae3e779` -> HEAD `2ba5d9b7d242eaa7f07938972c6c96e9e0a96678`. Read the complete `task-5d-i2-i3-brief.md`, including root-authorized fixed proposal and serving-cell corrections, and the entire new `task-5d-report.md` appendix (605–end). Original binding global constraints and task-reviewer rubric remain applicable.

Read `.superpowers/sdd/review-4a84762..2ba5d9b.diff` exactly once to EOF, consecutive chunks1–360,361–720,721–1080,1081–1407: all12paths,667insertions,50deletions. Saved IN PROGRESS coverage before probing. No regenerated diff, git commands, source/index/HEAD/branch writes, child agents, dependency changes or supplied-suite/style reruns. Only this ignored report was written. Root supplied exact HEAD/parent/clean and raw final-evidence verification.

One named unanswered serving-cache scenario was probed, with an import-order setup failure, a nondiscriminating conductor attempt and one bounded helper instrumentation refinement. All outcomes are retained below. No new scenario, broad suite or repeated race loop was run.

## Closure and strengths

- **I2 closed:** `nova/db/main/lun_hotplug.py:872` derives the exact permitted after-state with `release_allocation(before, volume_id)` rather than trusting supplied after-machine content, retains the BDM UUID/current topology/seal/owner prerequisites, and persists allocations, preserved_devices and machine together under the existing transaction/CAS. `nova/tests/unit/compute/test_lun_adoption.py:493` composes HTTP adoption and normal detach with root1/LUN2/NIC3 order, verifies the saved surviving machine, confirmed release and cleared active operation. The real sealed unrelated-order/firmware negatives at `:607` retain topology and operation revision and correctly do not replay prior effects. Inherited conductor variants exercise the same chain.
- **I3 closed:** `nova/virt/libvirt/lun_boot.py:274`, `:293`, `:306`, `:375` consistently represent volume UUID association or qualified nullable image/local and blank/local association. Missing UUID on volume storage is not treated as local. Matching by target name precedes exact association equality, catching duplicate/rebound/sourcetype drift. `nova/tests/unit/compute/test_lun_adoption.py:518`, `:533`, `:666`, `:682` exercise actual local-root publication, OVO restoration and ambiguity/rebind refusal.
- **Actual complete-BDM consumers covered:** `nova/compute/lun_startup.py:267`, `:399`, `nova/compute/lun_target.py:254`, `nova/virt/libvirt/driver.py:8153`, `nova/virt/libvirt/lun_hotplug.py:752` read complete boot associations via OVO in the saved source context before config/connection use, while retaining the separate volume-only connection list. `nova/tests/unit/compute/test_lun_target.py:90` reaches actual source/reference/require/receive/claim/repeated-preflight with SQL disabled on compute and real object serialization, using native/domain compatibility doubles rather than a mocked source receipt. The actual builder positive/rebind refusal is at `nova/tests/unit/virt/libvirt/test_driver.py:2918`.
- **M2 closed for requested forms:** `nova/virt/libvirt/lun_hotplug.py:122` normalizes supported childless file-NVRAM spelling and supported decimal timeout values while retaining raw invalid/out-of-range forms. Local and conductor HTTP controls at `nova/tests/unit/compute/test_lun_adoption.py:572` distinguish equivalent forms from changed timeout; `nova/tests/unit/virt/libvirt/test_lun_hotplug.py:43` protects unsupported negative spellings.
- **Typed proposal transport correction is bounded:** `nova/compute/lun_target.py:68`, `:111`, `:148`, `:309`, `nova/db/main/startup.py:231` normalize only the fixed Flavor/ImageMeta envelope and preserve immutable proposal equality/current types and versions across actual serializer reconstruction. Wrong kind, changed proposal and wrong-version controls exercise real admission/receipts rather than replacing returned records. This adds no effect authority.
- **Serving-cell design has useful safeguards despite I4:** `nova/db/main/lun_target.py:27`, `:75` enforces compute SQL prohibition, resolves instance/source/target API mappings outside its held writer, refuses absent/mismatched cells and distinct SQLite engines, retains the original serving manager, and checks session engine identity inside the writer. The wrapper applies to all target receipt progression methods. The missing safeguard is comparison to the current resolved database identity before accepting a cached engine.

## Findings

### Critical

None identified in this correction scope.

### Important

**I4 — the serving-cell proof substitutes a same-UUID cached engine for the current authoritative database connection.**

New code: `nova/db/main/lun_target.py:27` (`_serving_cell`), particularly the `set_target_cell`/expected-engine comparison at `:61–70`; wrapper mutation boundary at `:75–93`. Existing dependency inspected for this exact risk: `nova/context.py:327–369` (`set_target_cell`, `CELL_CACHE`), `nova/objects/cell_mapping.py:157–167` (resolved database connection on fresh object load).

The helper freshly obtains the authoritative CellMapping but checks `database_connection` only for nonempty text. It then calls `set_target_cell(verified, cell)` to derive the expected engine. That function's existing cache is keyed only by cell UUID. When this UUID is already cached, it selects the cached manager without consulting the freshly resolved `cell.database_connection`.

After a cell's database connection is changed while its UUID remains the same, a long-lived process may therefore compare its old serving engine to that same old cached engine. `engine is expected` succeeds and the helper returns a verified context carrying the current cell UUID but the obsolete DB manager. Source/target/instance mappings can all agree on the UUID and the in-writer `get_bind() is engine` check still confirms only the old engine. This violates the released requirement that actual serving DB match authoritative resolved mapping identity; caller-marker refusal and SQLite distinct-engine refusal do not repair it.

**Confirmed evidence:** the refined one-case probe first obtains a successful actual `_serving_cell` result. It persists a new database connection on the same CellMapping UUID, reloads InstanceMapping and asserts the fresh resolved connection differs from the serving URL, and asserts the UUID cache still holds exactly that serving engine. The second actual `_serving_cell` call returns a verified context and the old `Engine(sqlite://)` instead of raising conflict. No cache entry, mapping getter, authority guard or engine comparison was mocked/injected. Only the synthetic API mapping in the existing test DB was changed. The new destination filename was an inert test identifier, not opened/read for this helper result.

**Consequence boundary:** this proves the authority helper accepts stale mapping identity. The wrapper/source code shows subsequent receipt mutation would rely on that accepted context and unchanged engine check. The refined probe did not execute a post-change delegate mutation, so this report does not claim such a remote write was directly observed. The earlier conductor attempt independently raised conflict and is expressly not evidence of stale acceptance; it lacked the positive helper/cache baseline and did not isolate the rejecting condition.

**Required correction:** compare the actual serving engine against the *freshly resolved authoritative mapping URL/identity* independently of UUID-only cache reuse before accepting engine equality. Reject an expected cached manager whose resolved URL disagrees with that current mapping, or use an equivalent bounded trusted comparison without changing global context serialization or retargeting the serving write. Preserve SQL-disabled enforcement, distinction between independent SQLite engines, exact non-SQLite URL/parameter comparison and conservative alias handling, API reads outside the writer, in-writer serving binding recheck, owner/revision barriers and URL/credential privacy. Do not let same-engine identity bypass the current mapping identity check. Add the warm-cache/same-cell-UUID mapping-change refusal with a successful unchanged-mapping baseline and unchanged receipt/revision on refusal; retain the existing real conductor lost-marker positive/negative controls.

### Minor

**M1 retained:** supplied results and reviewer probes retain explicit capability/vendor/tpool banners and existing dependency/policy deprecation noise. They are classified environment/fixture limitations; no warning suppression, dependency installation or native/SAN/HA inference is justified. No additional blocking warning finding.

## Named bounded outside-diff checks

1. **Actual writer/reader engine selection and SQL prohibition:** `nova/db/main/api.py:130–146`, `:184–227`. `get_engine` selects the actual writer by default; context decorators select their manager and enforce DISABLE_DB_ACCESS. This verifies the new helper's concrete binding mechanics, not a hypothetical manager interface.
2. **Serialization/cache authority:** `nova/context.py:161–199`, `:327–390`. Local DB/MQ/cell attributes are absent from to_dict; UUID-only set_target_cell cache ignores newly loaded database connection when warm. This is the I4 chain.
3. **Fresh resolved mapping source:** bounded `nova/objects/cell_mapping.py:108–167`, `:205–220` confirms database URLs/templates are resolved on object load and normal save updates the authoritative DB row. No URL credentials were printed.
4. **Source/target cut-off authority consumers:** `nova/compute/lun_target.py:123–159`, `:271–294`, `nova/db/main/startup.py:191–226` show source-cell remapping, current owner/revision/instance snapshot checks, volume-only original bindings and TargetSession's source-context claim. New complete-BDM observations do not replace volume connection provenance.
5. **Real conductor evidence versus fixture routing:** `nova/tests/unit/compute/test_lun_hotplug_conductor.py:1–125` shows actual serializer/context reconstruction/handler/object/DB execution and explicit SQL disablement outside server scope. After the first behavioral probe was nondiscriminating, bounded `nova/tests/fixtures/nova.py:450–489`, `:510–564`, `:292–307`, `:352–371` established that test cell routing/manager fixtures can change manager selection independently of the production UUID cache. This motivated one same-scenario helper instrumentation refinement, not a broader fixture audit.

## Focused cache probe ledger

All invocations used the cached interpreter and known import shim, with fake-libvirt synchronous tpool only. No supplied test/style selection was rerun. One scenario: a current CellMapping changes database identity while retaining the UUID of an already established serving binding.

1. **Harness setup failure, exit1, zero tests:** initial script imported `nova.compute.lun_target` before the fixture class. It failed on the existing circular import with `AttributeError: partially initialized module 'nova.compute.lun_startup' has no attribute 'driver_boundary'`. This says nothing about I4.
2. **Corrected conductor attempt, exit0, one test0.766s:** moved `TargetContractTest` import first, constructed ordinary admitted source/target, changed same-UUID mapping, then asserted conflict from actual SQL-disabled conductor target_delegate. It printed `CURRENT_RESOLVED_MAPPING_DIFFERS_FROM_SERVING_URL: True` and passed. It did not establish which guard rejected or a successful cached-helper baseline; it is nondiagnostic for cache acceptance and is not relabeled as a failing test.
3. **Same-scenario bounded helper refinement, exit1, one test0.907s:** exact command below. Positive baseline and current/cached identity assertions succeed; expected conflict fails because the real helper returns the old engine. No further probe was run.

```sh
NOVA_UNIT_SYNC_TPOOL=1 .venv/bin/python - <<'PYPROBE'
import runpy
import unittest
from unittest import mock
with mock.patch('unittest.main'):
    runpy.run_path('validation/run-unit.py', run_name='__main__')
from nova.tests.unit.compute.test_lun_target import TargetContractTest
from nova.compute import lun_target
from nova.db.main import api as db
from nova.db.main import lun_target as target_db
from nova import context, exception, objects
from nova.tests.unit.compute import test_lun_hotplug as core
class ServingCellCacheProbe(TargetContractTest):
    def test_same_uuid_mapping_db_change_refuses(self):
        session = self.admitted()
        spec = objects.RequestSpec(instance_uuid=core.UUID,
                                   flavor=objects.Flavor(extra_specs={}))
        lun_target.reference(session, spec)
        target, unused = self.target()
        verified, serving = target_db._serving_cell(self.context, session.record['id'], target)
        self.assertIs(serving, db.get_engine(context=verified))
        print('BASELINE_SERVING_CELL_PROOF_SUCCEEDED: True')
        mapping = self.cell_mappings['cell2']
        mapping.database_connection = 'sqlite:////private/tmp/task5d-review-never-opened.sqlite'
        mapping.save()
        fresh = objects.InstanceMapping.get_by_instance_uuid(
            self.context, core.UUID).cell_mapping
        self.assertEqual(mapping.database_connection, fresh.database_connection)
        self.assertNotEqual(str(serving.url), fresh.database_connection)
        self.assertIs(serving, context.CELL_CACHE[mapping.uuid][0].writer.get_engine())
        print('CURRENT_RESOLVED_MAPPING_DIFFERS_FROM_CACHED_SERVING_URL: True')
        self.assertRaises(exception.DeviceMutationConflict,
            target_db._serving_cell, self.context, session.record['id'], target)
suite = unittest.TestSuite([ServingCellCacheProbe('test_same_uuid_mapping_db_change_refuses')])
result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(not result.wasSuccessful())
PYPROBE
```

Exact diagnostic output from refinement (informational/policy fixture logging classified separately):

```text
UNIT ONLY: macOS capabilities shim; native syscalls fail closed.
UNIT ONLY: storage_client unavailable; VSBD calls cannot run.
UNIT ONLY: tpool executes synchronously; no scheduling proof.
test_same_uuid_mapping_db_change_refuses (__main__.ServingCellCacheProbe.test_same_uuid_mapping_db_change_refuses)
__main__.ServingCellCacheProbe.test_same_uuid_mapping_db_change_refuses ... BASELINE_SERVING_CELL_PROOF_SUCCEEDED: True
CURRENT_RESOLVED_MAPPING_DIFFERS_FROM_CACHED_SERVING_URL: True
FAIL

Traceback (most recent call last):
  File "<stdin>", line 31, in test_same_uuid_mapping_db_change_refuses
  File "/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/.venv/lib/python3.11/site-packages/testtools/testcase.py", line 495, in assertRaises
    self.assertThat(our_callable, matcher)
  File "/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/.venv/lib/python3.11/site-packages/testtools/testcase.py", line 509, in assertThat
    raise mismatch_error
testtools.matchers._impl.MismatchError: <function _serving_cell at 0x10bd2ea20> returned (<nova.context.RequestContext object at 0x10d2ab410>, Engine(sqlite://))

Ran 1 test in 0.907s

FAILED (failures=1)
```

The full output additionally contains negative-interval periodic-task INFO, fixture migration INFO, VIF plugin INFO, two existing JSON-policy deprecation warnings and one redundant-policy warning. No skipped test or native firmware/database-network qualification is inferred. Preliminary commands used the same setup/mapping mutation: their differences and exact outcomes are recorded above rather than pretending three different behavioral cases passed/failed.

## Supplied evidence interpretation and cross-task uncertainties

- Root verified82pass,268total=266pass+2errors, then100pass covering complete target42/native56 plus local/conductor semantic-digest controls2 after the exact late HostMappingNotFound/timeout corrections. Full12path style/compile and fix/full diff checks pass as supplied. The268 run is not wholly passing and its266 earlier passes are not represented as rerun after later edits. No additional reviewer suite pass count is claimed.
- Supplied serving negatives cover differing/missing Instance/Host mappings and wrong serving engine with another cell UUID. They do not exercise a warmed same-UUID cache after its authoritative connection is updated. The I4 probe fills that specific missing control, without replacing the supplied SQL-disabled conductor evidence.
- The fixed proposal transport and complete-BDM source-cell checks are legitimate bounded root-authorized scope, not unsolicited new lifecycle work. Native target capability was mocked in the combined conductor proof; actual native compatibility/builder helpers have separate supplied coverage. This remains fake transport and local SQLite, not broker deployment or live multi-cell routing proof.
- ⚠️ Future PVS boot-policy overlay/transition remains Task5e. Captured current XML boot must remain distinct from desired future policy, with typed topology/descriptor/policy/device associations and winning lifecycle authority at eventual application.
- ⚠️ Foreign-origin loader/NVRAM actual target use remains held pending the specified protected resource readiness/ownership/relocation receipt in5e/f/g/h. Read-only compatibility remains earlier than preparation; current source-origin/path equality is not destination ownership or completion.
- ⚠️ Real MySQL/MariaDB/PostgreSQL isolation/backend qualification, database URL/driver/credential alias deployment compatibility, installed nested-FC callback liveness, PVS access-principal/NFS/shared-CephX and managed-LUN extension holds remain. Mandatory5e–h/6/7, Linux/QEMU/SAN/guest/firmware/HA qualification and disabled-default policy are unchanged.

## Assessment

**I2: closed. I3: closed. M2: closed. Original I1: remains closed.** **Spec and Quality: Needs fixes for I4.** The requested boot corrections now compose through real publication/detach and source/target consumers, but the new serving-cell authority must validate the current resolved mapping independently of stale UUID cache identity. Root retains acceptance and source-release authority; no Task5e release is implied.
