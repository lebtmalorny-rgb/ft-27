# Rocky Linux 9.8 target and reference package inventory

User answered the pending target nova-compute container OS question on
2026-11-19: Rocky Linux 9.8. This resolves the OS/version choice, not installed
RPM equality or a compiled/native execution profile. Global target remains
KVM x86_64. Do not carry the older nvme-cli2.8/libnvme1.8 reference assumptions
over to these builds without source checks.

Root fetched only public reference files, inspected package payload/spec/source
and ELF headers with bsdtar/objdump, and did not install, build or execute any
downloaded program, library, scriptlet or service. Actual target container has
not been inspected. No signature verification or reproducible-build claim.

## Official package references observed

- [nvme-cli binary listing](https://download.rockylinux.org/pub/rocky/9.8/BaseOS/x86_64/os/Packages/n/): nvme-cli-2.16-1.el9.x86_64.rpm.
- [libnvme binary listing](https://download.rockylinux.org/pub/rocky/9.8/BaseOS/x86_64/os/Packages/l/): libnvme-1.16.1-3.el9.x86_64.rpm.
- [nvme-cli source listing](https://dl.rockylinux.org/pub/rocky/9.8/BaseOS/source/tree/Packages/n/): nvme-cli-2.16-1.el9.src.rpm.
- [libnvme source listing](https://download.rockylinux.org/pub/rocky/9.8/BaseOS/source/tree/Packages/l/): libnvme-1.16.1-3.el9.src.rpm.

Local reference directory: `/private/tmp/lun-rocky98-reference`.
Exact URLs, sizes, SHA256 and directly linked ELF dependencies are saved in
`reference-manifest.json`; raw ELF headers are `nvme.elf.txt`,
`libnvme.so.1.16.1.elf.txt`, `libnvme-mi.so.1.16.1.elf.txt` there.
Source trees are `nvme-src/nvme-cli-2.16` and `libnvme-src/libnvme-1.16.1`.
The libnvme tar tree is unpatched reference; read the one SRPM patch separately.

RPM SHA256:

```
8b07c62b70be2c908411ebc4fe51ab504ef261675b29673bec4f7cef535c18e4 nvme-cli-2.16-1.el9.src.rpm
627b69a18fa44614c3d6200afa6d7aa43661cc3a08847aee48f3cd093a240931 nvme-cli-2.16-1.el9.x86_64.rpm
849aa9c016100ac5ecc95faae68791b84af8dcf4a23ff43529592dd8d2efbd24 libnvme-1.16.1-3.el9.src.rpm
6785b8ab8f94d4180b1f3c3f24a25791e4d5581d4939c01e8485d1c78cda95c7 libnvme-1.16.1-3.el9.x86_64.rpm
```

## Build and reached source differences

nvme-cli spec has no downstream source patch, requires libnvme-devel>=1.16-1,
json-c>=0.14, and sets pdc-enabled=false. Its postinstall would generate host
identities/reload systemd/udev; it was only read, never run. libnvme spec sets
libdbus=disabled and liburing=disabled. Its patch changes namespace/path cleanup
in tree.c, outside the inspected constant version handler; the tree below is not
a fully patched/rebuilt artifact.

Exact `nvme version` source path: plugin constructors in cmd_handler.h103 call
register_extension, which updates the in-memory plugin list. nvme.c11138 main
sets locale and now calls nvme_install_sigint_handler BEFORE handle_plugin.
util/sighdl.c15 sets the child's SIGINT handler/flag; no device or subprocess
effect in that body. plugin.c151 recognizes version before device commands;
version_cmd12 prints compiled program and library versions. libnvme-wrap.c40
still weakly resolves nvme_get_version via dlsym(RTLD_NEXT); util.c919 returns
constant project/git strings. This is not enough to qualify loader interposition.

Unlike the old reference, libnvme ioctl.c325 has an unconditional constructor
reading LIBNVME_FORCE_4K and setting a process-local bool. Its additional
io_uring probe constructor349 is conditional on CONFIG_LIBURING; supplied spec
disables it, and supplied ELF has no liburing dependency. Source/build boundary
must be preserved; do not assert that every libnvme1.16.1 build lacks this probe.
Version body does not use the force_4k state, but inherited environment/startup
equivalence still needs the full fixed profile and actual executable binding.

show-hostnqn/gen-hostnqn remain separate commands. nvme.c9434/9449 reaches
libnvme fabrics.c1469/1492. Hostnqn file read honors LIBNVME_HOSTNQN; generation
now delegates through nvmf_hostid_generate, which reads DMI/product UUID then
device tree/random. These are not authorized by a version-only profile.

## ELF facts and remaining boundary

Downloaded nvme is elf64-x86-64, interpreter `/lib64/ld-linux-x86-64.so.2`,
build-id `9a10f9702f814b8a892763d843e6a7b3fa4eeb11`, SHA256
`fc9c5cd5c16849f8dbfe2a0c7ef49bbe439c9dd2d41a1a12c511f2adb581b4c4`.
DT_NEEDED: libnvme.so.1, libnvme-mi.so.1, libjson-c.so.5, libgcc_s.so.1,
libc.so.6. libnvme additionally needs libcrypto.so.3 and libkeyutils.so.1;
MI needs libgcc_s.so.1/libc.so.6 only. These three ELFs contain no RPATH/RUNPATH.
libnvme SHA256 `8d1b8a16dd23c337b7a3fd068482a69c2d477aa1971801a7c463ae1b95f82dc8`;
MI SHA256 `e34f61edc3a769d18d899187c9e587afa99f684cba18cd006fde4cc19d9ebfe2`.

Still required: actual serving process/worker origin and installed selected
executable/loader/dependencies/environment profile, held-file execution rather
than reopen by path, all fixed query input/settlement controls and native tests.
Reference RPMs do not identify packages installed in a customized Kolla image.
No real _dispatch_nvme or manager activation release follows from this note.

## Existing transport boundaries read after the metadata slice

`nova/virt/libvirt/ordinary_connector_program.py` still explicitly refuses
`_dispatch_nvme`; its positive PATH observation is not an executable grant.
Companion `ordinary_connector_search.search` retains `_Search.program` and
`readable` internally, checks held paths/identity before and after yielding,
but yields only a deep-copied observation dictionary. The selected descriptor
is not currently available as a private typed execution capability. Reopening
`selected['path']` would lose the held-object relationship.

`nova/privsep/ordinary_crypt_process.run` has a bounded original-subprocess
transport, conservative unknown-spawn retention, output draining and no kill or
retry. Its existing `connector_query=True` branch explicitly rejects `pass_fds`,
uses path-based `Popen(argv)`, and substitutes LC_ALL=C/LANG=C/fixed PATH. These
properties are not original inherited-environment/held-file execution proof.
The generic existing pass_fds branch does not change that query constraint.

Companion origin v1 captures actual process/thread incarnation, namespaces,
credentials, root, PATH/default_path; it does not capture all other inherited
environment variables. Rocky9.8's constructors/loader therefore cannot be
qualified solely by reusing this record. These are source dependencies for the
next finite proposal, not authorization for generic execution or new RPC.

Installed original caller: os-brick6.11.1 nvmeof.py `nvme_present` calls
`custom_execute('nvme', 'version')` without keyword overrides. Installed
oslo_concurrency/processutils.py defaults env_variables=None, cwd=None,
run_as_root=False and attempts=1; Popen inherits environment/cwd, closes other
FDs, and `_subprocess_setup` resets SIGPIPE. The new fixed transport's substituted
environment must therefore be justified explicitly, not called identical by
default. Source inspection did not invoke the original getter or subprocess.


## Additional official dependency references and prepared glibc source

Static binary closure is saved in
`/private/tmp/lun-rocky98-reference/dependencies/dependency-manifest.json` with
exact URLs, RPM sizes/hashes, selected ELF hashes/SONAME/DT_NEEDED and raw headers
in `elf/`. Retrieved official BaseOS x86_64 references: glibc2.34-284.el9_8.4
(loader and libc), json-c0.14-11.el9, keyutils-libs1.6.3-1.el9,
libgcc11.5.0-14.el9, openssl-libs3.5.8-2.el9_8 and zlib1.2.11-40.el9.
libcrypto DT_NEEDED adds libz.so.1; the other added dependencies resolve within
this set. None of these seven selected objects has RPATH/RUNPATH. Together with
previous nvme/libnvme/MI this is ten ELF objects and complete static NEEDED-name
coverage; it does not prove actual runtime mapping, initializers or target equality.
Only archive bytes and ELF headers were read; no installation or execution.

Matching glibc SRPM is20,214,604bytes, SHA256
986a302c9bbf0a2550788699701199f62f5e064fc09bcfc7e5c540d7331ca550.
`source-manifest.json` records all six COMPLETE dependency SRPMs, including
gcc81,963,141bytes and OpenSSL53,413,306bytes after resumed downloads. No partial
archive is used. Preparation details and static initializer read follow below.

Under `dependencies/sources/glibc-2.34-284.el9_8.4`, spec declares392 unconditional
patches. Initial BSD patch applied49; patch67 misparsed a quoted diff in its
commit message before any source hunk. `git apply --check` succeeded, then all343
remaining patches applied. `prepared-source.json`, `patch-apply.log/json` and
`git-patch-continuation.log/json` retain the exact record. No RPM scripts or
build executed. Four cache reader/writer/header hashes are unchanged from the
initial source read recorded in ENDwork. Other initializers/loader paths still
need source qualification; full trusted code-deployment assumptions are in brief.

## Completed preparation and static initializer read after1693

Dependency SRPM preparation is data-only. json-c8 patches, keyutils0,
x86_64 zlib21 patches (s390-only patch1 excluded), OpenSSL59 supplied patches
applied. OpenSSL conditional patch53 is absent from the actual SRPM; the
RHEL-only/non-CentOS macro variant cannot be assumed. Each source directory
contains exact preparation logs/manifests. No RPM macro/script/build executed.

GCC was selectively extracted: complete libgcc, relevant compiler headers and
four common/config/i386 files. Initial broad include pattern matched missing
nonselected GCC architecture headers at patch8; git apply failed atomically.
Continuation applied ONLY libgcc hunks through all remaining spec patches;
all30 patches touching libgcc (2,11,14,42..68) are applied. All79 applicable
patches were also checked against common/config/i386; none changes those files.
Other extracted GCC files are not claimed as a fully patched compiler tree.
Logs selected-patch-log.json/libgcc-patch-continuation.json/cpuinfo-patch-log.json
are under dependencies/sources/gcc-11.5.0-14.el9. No compiler build or execution.

Static ELF initializers, sections, relocation and dynamic-symbol dumps are
under /private/tmp/lun-rocky98-reference/initializers. Actual selected10 ELF
headers contain no RPATH/RUNPATH/AUDIT/DEPAUDIT/FILTER/AUXILIARY; all bind NOW,
libcrypto additionally NODELETE. Weak __gmon_start__ and ITM registration symbols
have no definition in this fixed closure. Kernel vDSO remains trusted kernel
runtime, not an extra RPM library or an interposition policy.

Observed array/code cross-checks (not native execution):

- nvme .init_array has frame_dummy and aggregated plugin registrations;
  register_extension mutates the process-local plugin list. main then sets
  locale, installs its SIGINT handler, and dispatches the fixed version command.
- libnvme .init_array has frame_dummy and nvme_init_env. Actual disassembly
  matches LIBNVME_FORCE_4K comparisons and one process-local bool store.
  The io_uring probe constructor is absent from this supplied disabled build.
- MI/json-c/keyutils/zlib each have one frame_dummy entry and ordinary CRT
  .init weak profiling call. json-c REFCOUNT_DEBUG constructor is not enabled;
  keyutils shared library builds only keyutils.c, with no library constructor;
  zlib's s390 DFLTCC constructor is not this x86_64 build.
- libcrypto .init adds OPENSSL_cpuid_setup; crypto/cpuid.c reads
  OPENSSL_ia32cap, otherwise CPUID. Its .init_array contains frame_dummy.
  Patched context.c read_kernel_fips_flag reads OPENSSL_FORCE_FIPS_MODE or
  /proc/sys/crypto/fips_enabled only from default_context_do_init API path;
  that API initializer is not a load constructor, and fixed version does not
  call the crypto-context APIs. Do not conflate all getenv sites with reached
  load initialization.
- libgcc array relocation names __cpu_indicator_init plus frame_dummy.
  config/i386/cpuinfo.c/common/config/i386/cpuinfo.h use CPUID/XGETBV and
  process-local CPU feature structures. New unwind registered-frame destructor
  destroys process-local trees/free lists; no device or subprocess action.
- libc actual array symbols are _init_first and check_stdfiles_vtables:
  FPU/process arguments/environ/program-name and stdio-vtable setup.
  elf/libc_early_init.c initializes ctype, single-threaded state and NPTL;
  pthread_early_init reads RLIMIT_STACK and tunables, sets local attributes.
  Loader CPU/IFUNC/TLS/auxv inputs remain normal trusted runtime inputs.

Source disposition for the first finite environment profile (not implemented):
normal non-secure ELF launch, no set-id/file capabilities on main; no loader
interposition/profiling variables, no GLIBC_TUNABLES or MALLOC_* overrides;
LIBNVME_* and OPENSSL_* absent in first profile. Effective per-category locale
must be C/POSIX: glibc locale/findlocale.c119..143 resolves LC_ALL, category,
LANG, then built-in C with no locale data load; setlocale.c252 reads LOCPATH,
so initially reject LOCPATH/GCONV_PATH too. Preserve inherited effective query
semantics; do not replace an unqualified native environment with a convenient
C/PATH dict and call it equivalent. Python os.environ alone is not native
libc environ and /proc/self/environ is not a current-setenv snapshot. A private
bounded snapshot/current check must resolve this before real dispatch.

Under no RPATH/RUNPATH/environment/preload, elf/dl-load.c tries cache then default
paths; the Linux _dl_sysdep_open_object hook is the generic null hook. Required
cache entries must all yield held exact reference files, so this finite profile
never relies on default fallback. /etc/ld.so.preload must be positively absent
or empty in the current held namespace. Same-object fixed PT_INTERP and cached
loader SONAME must be corroborated. File/preload/cache observations rely on the
already documented trusted code-maintenance assumption, not hash immutability.

Initial strict profile leaves normal broader packages/locales/hwcaps/custom
configuration compatibility open in the original matrix. This source read does
not grant target image equality, actual kernel/loader execution, owner dispatch,
manager integration, MD teardown or full D2 readiness.

## Concrete native environment sampling considerations

Additional glibc Linux source dl-librecon.h recognizes LD_ASSUME_KERNEL; include
it alongside rtld.c environment cases and dl-tunables aliases. All twelve locale
categories are COLLATE, CTYPE, MONETARY, NUMERIC, TIME, MESSAGES, PAPER, NAME,
ADDRESS, TELEPHONE, MEASUREMENT, IDENTIFICATION. LC_ALL dominates each nonempty
category value, then LANG; absent/empty falls to C. C.UTF-8 is not the built-in C
short circuit and is not covered by this first profile. OpenSSL cpuid.c45 maps
ossl_getenv directly to getenv on this platform (not ossl_safe_getenv).

Actual inherited native environment can contain variables absent from Python's
os.environ after direct putenv/C-library updates. A proposed bounded PRIVATE
native snapshot may use the already-trusted process C runtime (PyDLL(None),
environ/strnlen with the GIL held only PER CALL), bytes keys/values, explicit count/entry/total
bounds, reject duplicates and invalid names, and a second current observation.
This does not load an external C library. Do not unbounded-string-copy before
checking a limit, read beyond a terminating NUL, or use /proc/environ as current
state. Full private native snapshot preserves otherwise irrelevant inherited
variables; future child receives this exact captured mapping rather than
validating a snapshot then passing env=None. No snapshot/secret values, hashes,
keys or paths belong in DTO/journal/log/repr/error. Actual ABI implementation and
its local fixtures still need proposal/read/test disposition.

Normal trusted process runtime is the same existing assumption as Python/C
module execution. It does not promise safety against unsynchronized arbitrary
native writes to libc environment pointer arrays; do not invent a process-wide
host/storage fence for that unsupported code mutation model. Preserve ordinary
configuration behavior with captured child values and observed-drift refusal.
No environment observation grants storage owner or child execution authority.

Retain actual cwd directory identity if preserving cwd via an eventual fixed
FD path; do not use a caller cwd or unsafe caller preexec callback. Original
oslo_concurrency _subprocess_setup resets SIGPIPE. A future transport must
explicitly account for that behavior and CPython restore_signals semantics.
Parent AT_SECURE plus absence of set-id/file caps is not universal proof of a
child's LSM secure-exec state; do not label a parent auxv read as child evidence.
SELinux/namespace/kernel runtime acceptance remains task7. Credentials, current
origin, main security attributes and any further finite spawn profile remain
mandatory source/integration work before dispatcher activation.


## Root RELEASE native environment/cwd2d after1699

Root read all seven-point proposal plus CPython3.11.15 posixmodule11229..11247
and prepared glibc stdlib/setenv.c128..175. The stale environ array issue is real:
PyDLL holds the GIL per call, not across a Python iteration; a second pointer
check cannot establish lifetime. No claim of loop atomicity is permitted.

Choose the minimal supported STABLE PROCESS ENVIRONMENT profile, as an explicit
trusted service-runtime/deployment condition: once compute serves these calls,
its native environment is configuration fixed until worker restart. No Python
or C environment mutation may overlap bounded capture or this live context.
This is an assumption, not an enforced lock or proof from rechecks. Known
observed drift still permanently refuses; arbitrary concurrent native pointer
writes are outside the trusted process-runtime model. Do not add a compiled
snapshot helper, global lock/switch-interval change, setenv patch or host fence.

Source-bounded check: no production Nova environment writes found by targeted
os.environ/putenv/unsetenv search; reached installed oslo_privsep/os-brick/eventlet
and oslo_concurrency paths likewise show no runtime write, except
lockutils._lock_wrapper sets OSLO_LOCK_PATH for its standalone test-wrapper
console entry. That is not the serving compute version-query path. This limited
inspection is not a theorem about arbitrary plugins/C extensions. Target
qualification/operator docs must state the stable environment condition and
must not enable a profile with live parent environment mutation.

RELEASE2d otherwise as proposed: actual same live selection+loader, one-use
local registration, bounded full PRIVATE native bytes snapshot (4096 entries,
64KiB per entry INCLUDING NUL,1MiB total INCLUDING NULs), native policy/effective
C/POSIX across12 categories, original Python/native PATH meanings kept separate,
held cwd directory identity without invented ownership constraint, complete
current rechecks/sticky invalidation/structured cleanup. Bound strnlen before
copying and reject duplicate/invalid names/framing; no proc-environ substitute,
caller environment/path/FD/argv, RPC/export, parent mutation or spawn grant.

Tests use fake ABI/FD leaves and external reached witnesses. A bounded snapshot
is not atomic or wall-clock bounded and real ABI acceptance is not implied by
these fixtures. Record the runtime assumption in production module docs and
work/report, not solely this ignored brief. Main filecapability/child LSM and
SIGPIPE/restore_signals/actual consumed-owner transport remain pre-spawn work.
Full original D2/lifecycle/HA matrix and defaults-off requirement stay active.

## Later transport simplification under the released stable-environment profile

Local CPython3.11.15 subprocess.py SHA256
baa9f9138d8d20df6284f67e7d2e790f847f65e2c5370de322d54cccd737f2d9;
this is source from the local macOS validation interpreter, not target Linux
Python ABI qualification. Its1823 audit event includes explicit env argument.
Earlier suggestion to always pass the entire frozen private native mapping must
therefore be reconsidered after the stable-environment disposition: within that
explicit live-context condition, env=None preserves original native inheritance
and avoids introducing raw environment into Popen audit arguments. Actual
native snapshot/policy/current checks remain mandatory; this is equivalence
under a runtime condition, not a claim that checks prevent concurrent mutation.
No transport is yet released or implemented. 2d still exports no mapping/FD/grant.

The already pinned _posixsubprocess.c633 chdir(cwd) precedes close_fds696 and
execve/execv706. A future closed cwd=/proc/self/fd/<held cwd fd> can use the
inherited directory before the normal close-fds step; only selected main FD
needs to survive exec in pass_fds. Both FDs must be >2 and current/lifetime-bound;
no caller cwd or preexec callback. Explicit close_fds/pass_fds/cwd bypasses the
posix_spawn fast path in subprocess.py1825..1840. This is a candidate source
composition for the later fixed transport, not native exec or ABI evidence.

CPython posixmodule12998..13053 routes getxattr(integer_fd, fixed attribute) to
fgetxattr on that FD with bounded128/XATTR_SIZE_MAX allocations. A fixed main
security.capability read can therefore use the actual held readable descriptor,
not a pathname. ENODATA is positive absence; other failures need disposition,
not conversion to absence. No actual xattr was read during this source review.
Old cached Linux6.8 SELinux hooks2401..2408 show SID transition can independently
set secureexec. Container OS9.8 does not establish host kernel or active LSM;
that cached source is not target acceptance and parent auxv is not child proof.

Fixed signal source fetched read-only from
https://raw.githubusercontent.com/python/cpython/v3.11.15/Modules/signalmodule.c
as /private/tmp/lun-cpython-3.11.15-signalmodule.c, SHA256
a2c3c1145d65fb312488cb69743927cfb8d436ca63580f81a90f40fb7073270f.
_Py_RestoreSignals1973..1983 resets SIGPIPE/SIGXFZ/SIGXFSZ to SIG_DFL where
compiled. Original processutils preexec resets SIGPIPE in addition to Popen's
default restore_signals. Thus this pinned source supports using the normal
restore_signals=True path for equivalent resets without a Python preexec callback.
No signal was changed and no subprocess was launched for this source check.
The source-version and target native-qualification boundaries above still apply.

## Normal exec credentials are not parent credential equality

Root reread cached /private/tmp/lun-linux-6.8-commoncap.c789..820 and886..973.
Even without set-id bits or file capabilities, ordinary exec transforms caps:
privileged root derives permitted from bounding/inheritable; ordinary nonroot
effective/permitted derive from ambient. Saved/fs IDs are normalized to effective
IDs. This is cross-version source evidence, not the Rocky host kernel profile.
The fixed transport must preserve normal original exec semantics, not invent a
child-equals-parent capability requirement. Parent origin/current observations
still matter, while child secure-exec/LSM behavior needs its own supported
runtime condition. Existing origin fields alone omit securebits/user namespace
and cannot prove every kernel credential transformation. No credential or LSM
configuration was changed, and no child was started for this inspection.

## CPython fork callbacks and retained transport proposal

Pinned _posixsubprocess.c777..846 and1056..1065 call PyOS_AfterFork_Child and
PyOS_BeforeFork only when preexec_fn is not None. The proposed fixed Popen uses
preexec_fn=None, so its vfork or fork fallback does not run Python at-fork
callbacks; a Python quarantine callback therefore cannot close its held main or
cwd descriptors before exec on this source path. subprocess.py1825..1899 still
selects this fork_exec path because cwd/close_fds/pass_fds bypass posix_spawn.
These are pinned source facts, not target Python ABI or native fork evidence.

Ordinary os.fork is separate: installed oslo_privsep.daemon.ForkingClientChannel
310 can create a persistent daemon, and oslo_service's process launcher556
forks service children; nova-compute itself calls service.serve without workers.
Original processutils supplies its SIGPIPE preexec callback and therefore does
run Python at-fork hooks in the pinned source. No global claim that serving
compute cannot fork is justified by this limited search.

subprocess.py1120..1133 __del__ invokes _internal_poll; inherited Popen objects
must stay referenced/quarantined rather than fall into a destructor. Unwinding
thread-affine generator contexts in an after-fork handler can run current checks
or meet a generator that was executing in a different thread. Buffered pipe
close may inherit synchronization. Transport proposal therefore still needs an
explicit bounded child-local quarantine/known raw-FD disposition, including
in-progress spawn gaps; no retry, PID adoption, parent-PID polling or fresh
authority can result from a fork. No hook or lifecycle code was changed here.

## Popen poll is not an exact exit-status receipt

Root read pinned subprocess.py1973..2016: _internal_poll maps ECHILD to
returncode=0, and _try_wait similarly masks ChildProcessError. Therefore its
zero cannot prove actual successful nvme/version completion. The fixed transport
must observe original os.waitpid(actual returned Popen.pid, WNOHANG) in its sole
retained worker and validate the exact PID/status. Only a genuine WIFEXITED
status supplies0..255; signalled exit remains incomplete, though genuinely reaped.
ECHILD/other loss cannot synthesize success or trigger another numeric-PID wait.
Keep uncertain Popen objects referenced; set their returncode only after the
transport genuinely observes a terminal status, preventing later destructor
reaping of a reused PID. No caller PID/adoption or signal is added.
Pinned posixmodule8629..8645 os.waitpid retries EINTR internally under Python's
normal signal handling, then raises other errors; this is not a command retry.
This source finding refines the released fake/source transport before author
implements settlement. No process or waitpid call was executed for this review.

## Eventlet import provenance and bounded Popen disposition

Actual local read-only diagnostic1720 ran through validation/run-unit.py after
Nova monkey_patch: original subprocess module=True, but its Popen globals'
os/read/waitpid and threading/Lock identities differ from original modules;
os.close remains original and _fork_exec is builtin. Raw1720 and diagnostic
helper validation/ordinary_connector_process_imports.py contain only identity
booleans, no spawn/FD/environment values. This is local import evidence, not
Linux/target execution. Root read raw/helper/exact recorder, no rerun.

Installed eventlet.patcher.original190..227 special-cases threading/queue, not
selectors dependencies. green/selectors replaces DefaultSelector by SelectSelector
and removes epoll classes; original('selectors') alone is not reliable after
monkey patching. Own transport drain therefore uses original os plus a fixed
original select.epoll facade. green/os.py37..55 read uses the hub and can return
str on IOClosed; waitpid95..108 delegates original for WNOHANG, green-sleeps
otherwise. hubs/__init__.py12..13,98..111 stores hubs in original threading.local;
trampoline136..156 switches the current coroutine inside that native thread.

Root disposition: keep installed original Popen class unchanged, with its known
Eventlet dependencies, as the potentially blocking constructor inside the same
retained native worker. Do not call it fully unpatched; do not clone stdlib or
mutate global module state to pretend otherwise. Constructor exceptions, errpipe
type errors, failed-exec waits or timeout cannot authorize a result. Only an
actual returned handle followed by our original-os genuine status, both EOF and
successful own closes can. Worker registration/context lifetime survives its
green wait as well as native blocking; actual target Eventlet/thread behavior
remains qualification work. No runtime constructor/child/FD operation was done
for this source review. This narrows the implementation to the known runtime,
without claiming every arbitrary Eventlet hub/plugin is qualified.
