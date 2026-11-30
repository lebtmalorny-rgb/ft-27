# Fixed nvme version reference source inventory

UPDATE2026-11-19: user chose Rocky Linux9.8 for target nova-compute container.
Current distro RPM/SRPM source lookup is task-5e1d2-rocky98-source.md. Its
nvme-cli2.16/libnvme1.16.1 references supersede these old reference versions
for the target investigation; they do not yet prove installed target equality.

Read-only root research 2026-11-19. No program, daemon, device, build, install,
or target host was executed. These are reference versions, NOT an assertion
about the target compute's installed packages or accepted compiled profile.

## Pinned sources

- Upstream https://github.com/linux-nvme/nvme-cli, tag v2.8 object
  `8da33ff18da7ea4fe7c0818ad080ee97371a6c83`, commit
  `43b716b982da3df1cf8c4658f7c31b0fe28d377b`.
  Read-only checkout `/private/tmp/lun-nvme-cli-v2.8-source`.
- Upstream https://github.com/linux-nvme/libnvme, tag v1.8 object
  `bac9ad9928112763ab1969a6df32ae8a0d715bb8`, commit
  `bff7dda7e2a0f883d0b89e23fed725c916de3e61`.
  Read-only checkout `/private/tmp/lun-libnvme-v1.8-source`.
- Exact tags/peeled commits read with git ls-remote and confirmed by clone
  checkout output. No source authenticity/signature claim beyond pinned
  upstream content. Isolated downloaded files agree on nvme.c SHA below.

## Reached v2.8 version path

1. `cmd_handler.h:103` defines plugin registration constructors. Their body
   calls `register_extension`, whose `nvme.c:9082` implementation modifies
   the in-memory plugin list. Whole checkout C/header/assembly search for
   constructor/destructor/init-array attributes found no other constructor
   body. This is a source search, not a proof of a deployed ELF's initializers.
2. `nvme.c:9089` main sets the builtin parent, calls `setlocale(LC_ALL, "")`,
   then `handle_plugin(argc-1, argv+1, builtin)` for two-argument invocation.
   The program's name is constant `nvme` (`nvme.c:127`); original argv[0] is
   not inspected in this reached branch. Do not generalize to other commands.
3. `plugin.c:138-166` formats bounded usage for fixed version, stores that
   pointer via `util/argconfig.c:51`, then handles exact `version` before
   normal command or plugin dispatch. Help/man and device handlers are not
   reached by these exact arguments.
4. `plugin.c:12-26` prints compiled program/git version and two libnvme
   version strings, then returns zero. Main maps zero to exit zero. The
   reached application bodies do not enumerate/open devices, read NVMe
   configuration, create NQN/hostid or invoke subprocesses.
5. `libnvme-wrap.c:31-42` has a weak nvme_get_version wrapper using
   `dlsym(RTLD_NEXT, "nvme_get_version")`, with literal n/a fallback.
   libnvme v1.8 `src/nvme/util.c:891` returns compiled PROJECT_VERSION or
   GIT_VERSION constants. Thus ELF symbol resolution/interposition matters;
   a filename or printable version string alone cannot qualify the code.
6. nvme-cli meson.build links libnvme >=1.8, libnvme-mi, optional json-c and
   libdl. libnvme src/meson.build optionally links json-c, OpenSSL, keyutils;
   the MI library optionally links dbus. Whole libnvme C/header/assembly
   source search found no constructor/destructor/init-array implementation.
   Linked dependencies' startup and the actual build remain separate.
7. libnvme's LIBNVME_SYSFS_PATH/HOSTNQN/HOSTID/MI_PROBE_ENABLED getenv calls
   occur in other bodies (tree/fabrics/filters/MI), not the reached constant
   version function. This does not establish loader/environment equivalence.

## Execution boundary still required

- Original os-brick nvme_present calls custom_execute directly in compute;
  use that actual compute origin and original ordered PATH search result.
  Do not run a fixed /usr/sbin binary just because another candidate exists.
- Current private process helper sanitizes env to LC_ALL=C, LANG=C and a
  fixed PATH. Original processutils env=None inherits the calling process.
  setlocale with empty locale consults the inherited locale settings. The
  dynamic loader, symbol interposition and dependency initializers also run
  before the version body. No arbitrary inherited loader/plugin environment
  is authorized by this source inventory.
- Bind the genuine invocation to the selected held executable and qualified
  ELF interpreter/dependency/environment profile. Exact source/build identity
  must be established independently; source version labels are insufficient.
  Preserve original bare argv[0] where feasible; this reference's source shows
  that it is ignored by the exact version path, not every supported build.
- A fixed C-locale/sanitized environment can be implemented only with explicit
  source-equivalence/profile reasoning. Do not silently equate it to arbitrary
  inherited settings. No environment values, raw tables or hashes of secrets
  belong in logs/public receipts. No CLI launch or manager activation follows
  from this note; retained-process/lost-result rules remain mandatory.

## SHA256 of reached source files

```
286dc8c252977e65a238fdf5138cda9ee5e12b487f8328bcdba0f25116515a8f nvme-cli/nvme.c
df5983f82b30c90a6f74e00afdba06a35eeda11bb3efd371093b5fbe1fe6f59a nvme-cli/plugin.c
46852e2fbdec70041c51cf1af0baa29ac3e2b11976cdf027287f1c7278f8104a nvme-cli/libnvme-wrap.c
c6bd0462c5d20818f541a98c865989af92699a4d36c848c1648eed4cc0c92ba1 nvme-cli/cmd_handler.h
0e80dadcd7f8fcd3c189f11e67ac3691bb4fcc6725a7b43d14993d9f79bad5b8 nvme-cli/util/argconfig.c
bd141d0c62a205fd753d57838e692ae3581dca12c7045642accaed8d3b5702ba nvme-cli/meson.build
68b345748a445b98e5daa321b9c964175c4b7f791cb679b4daa69dc39e6e625f libnvme/src/nvme/util.c
be823b65e2ed51db676767f2c2c01c2c9986d6412901490dcad210241c5fa9af libnvme/src/meson.build
feec52142b56869d3604edb39c9997a0dd44c5197c41927e4ed70d67f139132c libnvme/meson.build
```

## Later show/gen-hostnqn reference boundary

Read from the same pinned reference checkouts; not a target-build assertion and
not an execution release. nvme-cli nvme.c8320-8353 sends gen-hostnqn directly to
nvmf_hostnqn_generate; show-hostnqn first calls nvmf_hostnqn_from_file and then
generates if NULL. libnvme fabrics.c1417-1426 checks LIBNVME_HOSTNQN before the
fixed file. Its generator1376-1399 tries product_uuid, then DMI entries, device
tree, then nvme_uuid_random. DMI-entry/device-tree helpers1190-1237 honor
LIBNVME_SYSFS_PATH; the initial product_uuid path1326-1353 is fixed. util.c929-951
reads /dev/urandom for the random fallback. These reached inputs differ from the
version path. No automatic extension of a version-only environment/source proof
to show/gen; no change to the currently released fixed-DMI creator bridge.
fabrics.c SHA256: 885f9706ddc096ca46ba18a0d82861b8377e6c427279da81eee167aa2f046f71.
