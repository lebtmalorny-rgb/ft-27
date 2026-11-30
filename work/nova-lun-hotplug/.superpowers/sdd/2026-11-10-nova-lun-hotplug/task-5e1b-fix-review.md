### Spec Compliance

- ✅ Spec compliant for this bounded correction wave. I1, I2 and I3 are closed by the reviewed changes and supplied focused/covering evidence. No new requirement gap or unintended production expansion was found in the fix (`nova/virt/libvirt/local_power.py:30`, `:165`, `:248`; `nova/tests/unit/compute/test_lun_stop.py:923`, `:980`, `:1035`).
- Reviewed exact fix BASE `70cad6746569474e36eb00e7bc50685004168352` through HEAD `fb68b4649daec738b0373dcb435e03a02e07bfc7`. Original full-task BASE remains `294ff14ec84b56dedd286ebf203aaf5d45b34603`. All 367 lines of `.superpowers/sdd/review-70cad67..fb68b46.diff` were read once to EOF; the fix brief and complete correction appendix (`task-5e1b-report.md:274–426`) were read against the original requirements/review already examined in this session.
- ⚠ This verdict is task-scoped. It does not accept the full branch, remaining lifecycle consumers, deployment/native qualification, or unresolved delete/final-gate failures (`task-5e1b-report.md:410–420`).

### Strengths and closure evidence

- **I1 closed — timely off witness.** `nova/virt/libvirt/local_power.py:248` checks monotonic time after both `_scope` and `native_call(observe)` return and before interpreting an off result. A late ownership/native read therefore raises before returning a confirmable result. Existing uncertainty handling remains unchanged; no retry or hard fallback was introduced. Actual stop-path tests at `nova/tests/unit/compute/test_lun_stop.py:963` and `:966` separately delay the owner reply and native observation through SQL-disabled conductor. Their shared helper at `:923` asserts UNKNOWN/DISPATCHED, only stop_domain recorded, no serial release/unmount, unchanged active share, retained owner/task and one shutdown after duplicate delivery.
- **I1 positive boundary preserved.** `nova/tests/unit/compute/test_lun_stop.py:1017` advances time only during serial release after a timely off witness and still completes. The production deadline check remains inside the domain-stop polling body, so it does not impose the clean timeout on subsequent serial/CPU/share children (`nova/virt/libvirt/local_power.py:248`).
- **I2 closed — narrow live QGA state normalization.** `_live_devices_digest` at `nova/virt/libvirt/local_power.py:30` removes only connected/disconnected `state` on the exact virtio QGA target and then calls the existing full digest. The caller at `:165` applies this only to live XML; persistent XML retains the unmodified full digest. Source paths, target identity/address/type and disk/backend fields are not stripped. Unknown state values and automatic unix-path equivalence are not newly admitted.
- **I2 meaningful positive and negative tests.** The QGA frontend is installed before initial real LUN admission (`nova/tests/unit/compute/test_lun_stop.py:24–58`). Actual stop positives cover connected and disconnected output state disappearing on inactive XML (`:980`, `:1012`); the connected path uses SQL-disabled conductor. Persistent target-name/source-path drift remains uncertain and nonreplayed (`:1004`, `:1008`). This matches the primary libvirt channel semantics supplied and verified by root for the original review; no new network lookup was needed.
- **I3 closed — ordinary retained-volume positives.** `nova/tests/unit/compute/test_lun_stop.py:1035` builds XML using actual FC/NFS volume `get_config` methods and keeps the established frontend. The native LUKS1, external mapped LUKS2 and NFS-backed volume cases at `:1114`, `:1117`, `:1120` execute the actual stop path through SQL-disabled conductor. They assert unchanged full ordinary BDM/attachment/CI and XML, unchanged managed topology/BDM, one shutdown and succeeded stop, and forbid connect/disconnect/rebuild/secret creation/deletion. The NFS case is a volume test, separate from ShareMapping unmount. These are the required bounded retained-source proofs, not a new backend-to-CI reconstruction proof or physical acceptance claim.
- **Scope/quality preserved.** The fix changes only stop-only digest/deadline code and focused tests. Shared normalization, topology checks, wire/OVO/service/schema interfaces and storage/native mutation primitives remain unchanged in this diff (`nova/virt/libvirt/local_power.py:30`, `:165`, `:248`). The new test helpers share setup while retaining concrete output/resource assertions; no success-only stop-body replacement is introduced (`nova/tests/unit/compute/test_lun_stop.py:923`, `:1035`).

### Issues

#### Critical (Must Fix)

- None found in this fix range.

#### Important (Should Fix)

- None remaining from I1–I3; no new Important issue established in the fix range.

#### Minor (Nice to Have)

- **M1 retained — validation output is not pristine.** `task-5e1b-report.md:414–418` retains macOS/import-only shims, synchronous TPOOL, Eventlet/pbr/distutils/SQLAlchemy and policy warnings, plus the intentional DeviceBusy warning. No broad warning suppression was added. Continue tracking/asserting expected warning output where practical; these shims and synchronous fixtures remain limits on asynchronous/native evidence.

### Retained cross-task findings

- ⚠ **Delete/final-gate failures remain unresolved:** the original 264-test selection remains 263 passing plus one error in `LibvirtConnTestCase.test_destroy_timed_out`; the interrupted `ComputeTestCase.test_stop` delete-cleanup hang remains exit 130. The fix neither touches those delete seams nor reruns/reclassifies them (`task-5e1b-report.md:129–150`, `:417–420`). Root must keep them mandatory for 5e4/final review. This scoped approval does not establish that those failures are harmless or independently prove their baseline status.
- ⚠ **Deployment/physical proof remains required:** stock source qualification and the local UUID lock do not certify installed/vendor behavior, all-writer exclusion, old-request/worker drainage, daemon restart exclusion, SAN/guest/QEMU operation or cache/I/O durability (`task-5e1b-report.md:110–119`, `:410–412`). Automatic channel source-path equivalence has not been added; exact source provenance remains necessary (`:319–323`).
- ⚠ **Unchanged cross-task contracts retain prior evidence boundaries:** first-LUN exclusion in both orders, attachment safety, safe detach/restore with feature flags off, backend/Galera lock scheduling and remaining lifecycle consumers were not re-audited by this two-file fix review. Original independent review findings and later mandatory gates still apply (`task-5e1b-review.md:5–6`; `task-5e1b-report.md:410–412`).

### Checks and evidence limits

- Source review: full fix package read once in two bounded chunks; hunk counters subsequently used only to locate exact finding/closure line references. No outside-diff production-source inspection was needed for this correction wave; no concrete unanswered doubt justified another probe.
- Supplied execution evidence: `task-5e1b-report.md:351–380` preserves original regression failures, fixture corrections, a separate 1/1 native-LUKS1 rerun and the 211/211 affected covering run in 26.913 seconds, including all 65 stop tests. Root reports reading the exact raw output. These are supplied runs, not reviewer-rerun results.
- Supplied static evidence: all 15 full-unit changed Python paths passed the existing E/F/W profile and in-memory compile; fix/full diff checks passed (`task-5e1b-report.md:387–398`). No wire/schema changes require a new negotiation contract in this fix. No suite, static or git command was rerun by the reviewer.
- Read-only bounds: no source/index/HEAD modifications, children, installs, native/cloud/power/network actions or new test executions. Only this review report was written. The corrected evidence manifest at `task-5e1b-report.md:422–426` is explicitly a raw-log-derived reproduction metadata correction, not another test run.

### Assessment

- **Task quality: Approved for this bounded Task5e1b correction wave.** The patch closes the late-witness authorization bug, keeps runtime QGA normalization narrowly separated from immutable identity, and supplies the missing ordinary retained-volume positives. Known M1 warnings and explicit cross-task/deployment gates remain; no whole-branch or runtime acceptance is implied.
- **Full report:** `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5e1b-fix-review.md`.
