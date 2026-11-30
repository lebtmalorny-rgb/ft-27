# Task 3c1 fix-round-1 review — fd78ed1..44a8d69

## Spec compliance

**Verdict: Approved for Task 3c1.** Both Important findings from `task-3c1-review.md` are resolved. The fix remains within the read-only observation/readiness unit; executor, API and recovery work is still separately scoped.

## Code quality

**Verdict: Approved.** No new Critical or Important issue identified in the four-file fix. Existing Minor validation noise remains disclosed and does not block this task gate.

## Fix verification and strengths

- **Inactive descriptor gap closed:** `nova/virt/libvirt/lun_hotplug.py:142–152` resolves exactly one managed alias and applies the strict native descriptor validator, turning managed shape drift into Conflict. Lines 239–265 now inspect both XML scopes, validate retained controllers against their saved descriptor, validate disk allocation addresses in each scope, and compare both disk descriptors. Thus topology-only comparison no longer substitutes for native raw/block/LUN validation.
- **Regression covers the actual failure:** `nova/tests/unit/virt/libvirt/test_lun_hotplug.py:126–157` exercises block-to-file, raw-to-qcow2 and source drift in each XML scope, asserting rejection and zero native attach/detach effects. Lines 159–176 retain explicit inactive controller-model drift coverage. These tests address the prior reproducer rather than asserting only helper invocation.
- **Helper-chain bounds closed:** `nova/privsep/lun_hotplug.py:86–105` uses context-managed `os.scandir` with at most 4097 consumed names and routes `_whole` through that helper. Lines 108–115 reject a direct-SCSI slave after one entry. Initial and repeat multipath slave scans at lines 201–202 and 220–222 also use the bounded helper. Scanner closure occurs on normal/error paths; read errors and overflow still reject rather than establish absence.
- **Eager enumeration correctly addressed:** `nova/tests/unit/privsep/test_lun_hotplug.py:205–212` forbids `os.listdir` while exercising successful inventory and device inspection. Lines 239–301 test the complete SCSI/map/helper chain, first-entry slave rejection and both multipath slave reads using constrained scanner iterators. This covers the deeper eager-`Path.iterdir` issue as well as the originally reported list/set materialization.

## Regression-risk assessment

- **Intentional conservative readiness restriction:** `nova/virt/libvirt/lun_hotplug.py:260–265` rejects differing live/inactive source strings because readiness lacks protected BDM authorization to prove them equivalent. This can reject two valid aliases of the same LUN; the report explicitly documents the limitation. It does not leak paths into the safe response or allow an unsupported backing source. Future relaxation requires protected whole-device/authorization proof, not string-normalization guesses.
- **Whole-device inspector affected deliberately:** `nova/privsep/lun_hotplug.py:97–115,201–222` now bounds the existing inspector as well as observation. Direct paths with slaves were already unsupported; inspecting only the first slave preserves that rule. Multipath names remain sorted, and both reads still compare the same path list. Oversized directories newly fail closed, as required by the brief.
- **Read-only boundary preserved:** the production diff adds descriptor checks and read-only directory enumeration, with no block-data I/O, rescan/login/logout, sysfs write, mutating ioctl or VM lifecycle action. Existing exact WWID/allowlist checks are retained in the inspected diff context.

## Issues

### Critical

None identified.

### Important

None remaining from this review. Both prior Important findings are closed by the code and focused regressions cited above.

### Minor

- Existing harness/deprecation/policy output is still not pristine, as disclosed in the appended `task-3c1-report.md` fix-round section. This remains baseline validation noise; the final style output is reported empty. No new production defect is inferred from that noise.

## Evidence and scope

- Read the appended fix report and complete supplied fix diff. Recovered the beginning of the diff separately after the combined tool output was truncated; no changed source file was separately reread and no broader source search was needed.
- The report records meaningful descriptor/helper-chain RED failures, a separate eager-enumeration RED, and final **79/79 covering tests passed**, exit 0, plus empty style output and separate successful diff check. The changed tests support those reported behaviors. No existing tests were rerun: review found no concrete unresolved doubt requiring another execution.
- No git commands, source edits, remote/native actions or child agents. Only this requested review document was written.

## Unresolved cross-task dependencies

- **Task 3c2/3c3:** durable admission/ownership/revision atomicity, one active operation, host-shared executor exclusion, persisted intent before effects and non-replay of DISPATCHED/UNKNOWN effects remain executor obligations.
- **Task 3c2/3c3:** independently load and verify protected BDM/attachment ownership, original sealed authorization/hashes and actual whole-device identity; persist derived connection data/WWID before QEMU use. Readiness remains a read, not dispatch authority.
- **Task 3c3/Task 6:** retain transport/BDM/attachment while QEMU may use the disk; handle partial live/config detach, restoration with admission disabled and unresolved-effect settlement. ABSENT remains observation rather than fencing or proof that a timed-out effect cannot complete.
- **Task 4:** tenant/volume admission and public API compatibility remain outside this unit.
- **Native qualification:** these local tests do not prove Linux sysfs/DM ABI, SAN, QEMU/libvirt/guest or HA acceptance.

**Assessment: Task 3c1 accepted after fix round 1; full Task 3 is not complete.**
