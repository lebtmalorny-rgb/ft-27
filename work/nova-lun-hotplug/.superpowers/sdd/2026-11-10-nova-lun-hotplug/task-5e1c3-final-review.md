# Task5e1c3 final bounded source review

## Spec Compliance

- ✅ **Spec compliant for the bounded c3 source task.** Original Important findings I1–I4 are closed by the correction. No new Critical or Important defect was established in the full original-range package and its interactions. This verdict includes the root-approved finite CPython 3.11/source/bootstrap decisions; it is not an installed-host or whole-feature acceptance.
- Reviewed BASE `0344133394b3096985c511b830b2ca34db2693ef` through HEAD `178546211a6fac24e4c4fbe8e27b17b3c8c06c50`: two commits, 51 paths, supplied 6,174-line / 367,572-byte original-range package. Reused previously reviewed unchanged hunks after comparing the two complete supplied packages; read all correction changes, newly added hunks, packaging, tests and appended validation records. This was not a HEAD~1-only review.
- Read the original brief, full fix brief including the concrete root dispositions, complete appended author report including search-root follow-up and commit handoff, and the original review. The prior full report/profile/handoff evidence remains applicable to unchanged code.
- ⚠ The explicit qualifications below remain open for root disposition. Source approval does not release c4, d/e, deployment, native qualification, later lifecycle, migration, recovery or HA work.

## Strengths

- The fixes address the actual failing boundaries: ordinary XML inspection, privileged object opening, running Python implementation association and loaded-library identity. They do not replace those boundaries with ready flags or mock the corrected production producer: `nova/virt/libvirt/config.py:2968-2985,3425-3429`, `firmware_runtime.py:70-171,203-225,345-346,388-409`, `firmware_code.py:38-90`.
- The bootstrap is finite and separately packaged. It uses the fixed `-I -B -S` invocation, a fixed dependency root, a bounded named import-capture set, and removes its profile hook before service work. Runtime verifies actual flags, argv, launcher code and exact search-path tuple: `tools/lun-firmware-observer/launcher.py:6-58`, `nova/virt/libvirt/firmware_code.py:60-90`, `tools/lun-firmware-observer/nova-lun-firmware-observer.service:14`.
- The protected producer and actual consumers remain intact: finite cell/engine/writer proof, current owner and accepted topology, fresh nonce-bearing observation, stable resource projection, approved firmware serialization, and the missing-domain plus retained-inactive paths. The original-range comparison shows their operative bodies unchanged by the corrections: `nova/db/main/firmware.py:20-124`, `nova/db/main/startup.py:215-249,326-349`, `nova/virt/libvirt/lun_firmware.py:31-62,134-241`, `nova/compute/lun_startup.py:115-119,496-529,557-569`.
- The revised tests exercise real ordinary Guest enumeration, real O_PATH snapshot control flow with fake filesystem peers, real executed-source comparison and finite capture, real maps parsing, and the actual SQL-disabled remote provider/client/startup chain. The author keeps failed setup runs distinct from meaningful red assertions and retains the original mixed cover: `nova/tests/unit/virt/libvirt/test_lun_firmware_config.py:46-66`, `test_lun_firmware_filesystem.py:16-169`, `test_lun_firmware_code.py:60-147`, `validation/task-5e1c3/results-table.md:93-120`.

## Original finding dispositions

### I1 — Closed: ordinary SMM parsing compatibility

`LibvirtConfigGuestFeatureSMM.parse_dom` preserves a deep copy of parsed XML, and `format_dom` returns a new copy; constructing a new feature still emits one `<smm state="on"/>`. The shared guest parser delegates to that representation rather than enforcing the local DAC profile: `nova/virt/libvirt/config.py:2968-2985,3425-3429`.

The ordinary regression now uses actual `Guest.get_all_devices()` and `get_config()` for SMM off, omitted state and TSEG, asserting that the disk remains present and the SMM subtree roundtrips exactly: `nova/tests/unit/virt/libvirt/test_lun_firmware_config.py:46-66`. The existing-domain managed test separately rejects those forms while accepting the exact selected SMM representation: `test_lun_firmware_observer.py:231-248`. The narrow profile refusal is retained in `firmware_observer.py:163-167`.

The original reviewer's macOS import attempt remains a failed setup attempt, not a successful reproduction. Closure rests on the corrected source and supplied author regression evidence, not a recharacterization or rerun of that attempt.

### I2 — Closed: regular-object proof precedes any data open

`file_snapshot` now resolves components and the final object with O_PATH/NOFOLLOW, verifies the final regular-file type before leaf metadata/data operations, and uses metadata only for mutable NVRAM. Immutable data is opened through the fixed internal proc link for the held, verified inode and checked again before reading; the original mutable resource pathname is not reopened: `nova/virt/libvirt/firmware_runtime.py:70-90,109-171`.

The O_PATH-specific metadata adaptation is explicit: xattrs use the checked internal proc descriptor path, while fstat/fstatvfs and verified proc fdinfo supply object/mount metadata. No ordinary NVRAM read descriptor, caller-selected FD or permissive unsupported-fd fallback was introduced: `firmware_runtime.py:70-107,132-167`.

The tests verify FIFO/block/character/socket refusal before ordinary open/read, mutable metadata-only success, immutable reopen substitution refusal before read, and an actual Observer path reaching special NVRAM and refusing before helper launch: `nova/tests/unit/virt/libvirt/test_lun_firmware_filesystem.py:95-169`. These close the identified source defect; actual Linux O_PATH/proc/xattr/fstatvfs behavior remains a task7 gate.

### I3 — Closed within the approved finite source-package profile

The new verifier requires the launcher, 12 fixed own modules and 14 named parser dependencies. It checks SourceFileLoader identity, canonical source origin, module/spec/loader association, actual top-level CodeType/co_filename and module globals, then compares the executed code with compilation of pinned bytes using explicit flags/dont_inherit/optimization: `nova/virt/libvirt/firmware_code.py:12-58,77-90`.

Own modules retain the CodeType while their body executes. The fixed launcher captures the named external dependency module-call frames during startup, refuses preloaded/missing/ambiguous captures and removes the hook in finally: `tools/lun-firmware-observer/launcher.py:6-42`. The verifier checks the actual fixed interpreter/argv/flags and exact fixed-root-plus-original-stdlib tuple, including the final search-root correction: `firmware_code.py:60-76`. It does not infer absence of site/.pth execution from `-I` alone.

Runtime verifies this association before daemon launch and repeats it with pinned source identity and stable origins for every incarnation check: `nova/virt/libvirt/firmware_runtime.py:345-346,381-391`. The actual runtime fixture includes executed source/code association; missing own artifacts, wrong loaded form/code and source drift fail through the producer: `nova/tests/unit/virt/libvirt/test_lun_firmware_host.py:140-176,253-278`. The capture/form/search-root tests exercise real code and import/capture logic with process/filesystem peers modeled explicitly: `test_lun_firmware_code.py:18-147`.

The fixed launcher and qualified dependency-tree staging are concrete packaging artifacts; the incompatible console-script addition is absent from the final original-range diff: `tools/lun-firmware-observer/Makefile:14-22`, `launcher.py:45-58`, `nova-lun-firmware-observer.service:14`, `python-package.json:1-44`. This closes the mandatory finite provider/parser provenance omission. It does not certify arbitrary Python layouts, every possible transitive import, or an installed runtime.

### I4 — Closed: actual mapped device/inode is retained and compared

`mapped_files` preserves kernel-reported path/device/inode tuples, deduplicates repeated segments of the same object and retains conflicting same-path objects as distinct entries. Invalid/zero/deleted identities refuse. `mapped_pins` requires each tuple to match its pinned object, and both observer and daemon use that check before baseline acceptance and during revalidation: `nova/virt/libvirt/firmware_runtime.py:203-225,228-252,400-409`.

The tests feed actual raw maps text through `process`, preserve two conflicting same-path inodes, and refuse both an inode mismatch and a device mismatch in actual Runtime initialization. The earlier initial-library-loading distinction remains covered: `nova/tests/unit/virt/libvirt/test_lun_firmware_filesystem.py:16-36`, `test_lun_firmware_host.py:193-209,290-293,377-382`.

## Issues

### Critical (Must Fix)

None established in this bounded source re-review.

### Important (Should Fix)

None remaining from I1–I4; no new Important issue established.

### Minor (Nice to Have)

**M1 retained — acknowledged validation warning noise.** The original report's Eventlet/oslo_privsep/lockutils, pbr/distutils, SQLAlchemy and policy warnings remain disclosed; the correction explicitly retains warning and platform-shim limits: `task-5e1c3-report.md:312-317,550-557`. This is not warning-free evidence. It does not block the bounded source verdict, and does not justify rerunning supplied suites or expanding into unrelated maintenance.

## Evidence and review checks

- Read-only comparison of complete original-range packages identified unchanged whole blocks and unchanged sections within corrected blocks. All nonmatching sections were read, including removed setup.cfg console-script integration. Source line references were derived from the supplied diff's new-file hunk coordinates.
- No new external-diff source inspection was necessary. The prior named checks of ordinary Guest parser consumers, the protected startup barrier, cut PreparedGuest/native-use functions and tagged Linux/libvirt semantics remain recorded in `task-5e1c3-review.md`; none was broadened or rerun.
- The complete correction report, exact appended command ledger, correction selectors and result table were read. Supplied evidence is 166/166 affected correction tests, followed by the separate 9/9 search-root/remote/retained selection, plus refreshed 37-path lint/compile, 43-artifact digest checks and original-range diff checks. These are author/root-supplied results, not tests independently rerun here: `validation/task-5e1c3/results-table.md:111-120`, `commands.jsonl:157-212`.
- Original 344-test mixed-cover accounting remains unchanged. The later selections overlap; there is no combined unique-test total. Setup/import/mock errors and failed lint attempts were retained and are not treated as passing behavioral evidence: `results-table.md:75-78,93-110`.
- Two read-only text-extraction attempts encountered KeyError while comparing package sections (one greedy parser pattern, then a newly added file absent from the old package). The corrected extraction and direct new-block read completed those sections. They caused no source or evidence mutation and were not test executions.
- No test, supplied static check, Git command, dependency install, helper/launcher execution, real socket/broker/libvirt, host/security/credential/power or deployment action ran during this re-review. The only intended workspace write is this final-review file; source/index/HEAD/branch were not modified.

## Explicit outstanding qualifications for root disposition

- ⚠ **Native object/syscall gate:** Linux C compilation and diagnostics, helper execution/ABI, real O_PATH/proc-fd/xattr/fstatvfs behavior, openat2/statx/statmount/faccessat2, credentials/groups, ACL/search/readonly/idmap/immutable/append controls remain UNRUN. Source/fake-filesystem tests do not prove those operations on a host: `tools/lun-firmware-observer/probe.c:25-28,54-205`, `nova/virt/libvirt/firmware_runtime.py:70-171`.
- ⚠ **Installed launcher/package gate:** the exact CPython 3.11 interpreter/build, `-I -B -S` launch, complete supported source/dependency layout, real loader/capture association, native lxml/_json/regex and library mappings, package staging/install, and absence of extra search/bootstrap behavior remain UNRUN. The positive fixtures execute actual source/capture logic under modeled process metadata, not the installed service: `test_lun_firmware_code.py:18-57`, `tools/lun-firmware-observer/README.md:204-254`.
- ⚠ **Host provenance/transport gate:** actual libvirt 10/QEMU 8.2/kernel/distro-build qualification, loaded config/defaults, NSS, LSM/inherited restrictions, private-/dev equivalence, process/supervisor/cgroup association, Unix peer credentials and dedicated authenticated cell broker transport remain task7 obligations. No available host was established as satisfying this finite profile.
- ⚠ **Eligibility versus settlement:** current successful access observation is not proof of a future open/lock/I/O, guest firmware choice, boot or native settlement. d/e still owns actual lifecycle outcomes and atomic terminal boot/anchor publication while preserving DISPATCHED/UNKNOWN and attached resources.
- ⚠ **Later source owners:** c4 first-attach boot/capability and failed placeholders, remaining same-cell lifecycle, migration target qualification, cross-cell rejection, recovery and HA remain mandatory. The original global no-automatic-power/no-replay/address-preservation and fork PVS 2.108 constraints remain binding; this task is not a branch-wide revalidation of those implementations.
- ⚠ **Validation boundaries:** macOS native-capability/storage-client shims, synchronous tpool and known warning noise remain; supplied local tests establish neither real Linux/native readiness nor scheduling/race/HA proof. The original failed reviewer `prctl` import was not rerun or converted into success.

## Assessment

**Spec compliance:** ✅ Approved for bounded c3 source scope, with the explicit outstanding qualifications above.

**Task quality:** **Approved.**

The four concrete defects are corrected in the actual producer/parser/packaging paths and covered by meaningful source-level controls. Root may disposition c3 source acceptance separately from the still-open native/package/runtime and later-feature gates.
