# Task5e1c2 correction batch — I1, I2 and M1

SOURCE RELEASE to the same c2 author only from6857a839d4a093300106a9133ee980edda73b2ac.
Original unit BASE remains32301989bb10fecb2c4fd1bded2bc4c8d186c570. No c3 release.
Read complete task-5e1c2-review.md FIRST, then this brief. Root read the full review
and checked the named guest_plan, PreparedGuest and PTY branches: I1 and I2 are
valid in-scope defects. Fix both as one batch, with separate focused red/green.
M1 is small and directly overlaps the needed admitted negative fixtures; correct
its misleading tests in this batch. M2 stays an explicit evidence limitation.

I1: derive/check the exact local role -> slot/name -> target -> protected BDM/
instance/flavor relationship before first plan sealing and before effects.
A target-matching local BDM must not authorize every accepted filename. Preserve
explicit local BDM and finite legacy implicit root/ephemeral/swap/config-drive
cases, with exact deterministic explicit ephemeral ordering. Validate supplied
operation BDI/disk_info against protected identity; do not add arbitrary path
capability, another generic owner, a caller-approved role list, or a merely
self-consistent copied plan. Preserve actual backend/projection and WWID gates.

Required regression: complete syntactically valid first-plan root->disk.eph0,
root->disk.swap and root->disk.config substitutions with consistent target,
resource XML, saved addresses and captured inputs must refuse. No constructor,
allocator, VIF/share or connect effect. Exercise the real admitted producer/
conductor seal and actual caller before-effects path as applicable. Include
positive explicit-local and implicit root/ephemeral/swap/config-drive inventory;
these must be real Nova role semantics, not fixture-only permissions. Record
any concrete original ordering ambiguity rather than guessing caller order.

I2: finite saved PTY target/class/model/address reconstruction during pure guest
assembly, preserving PTY and log semantics, without creating a TCP reservation.
Do not relax incomplete-history refusal or invent a saved identity. Actual
missing-domain startup with a fresh fully captured PTY serial, serial_console
false, one assembly, no acquire_port, exact output target/model/address and real
scoped resume is mandatory. Retain existing TCP positive and historical
observation-only compatibility. Preserve ordinary unmanaged PTY behavior.

M1: missing_nic/incompatible/missing_wwid variants must either actually exercise
their named condition through an admitted session or be renamed/consolidated as
the authority check they really prove. Prefer distinct meaningful pre-effect
negative coverage for the original conditions, not same missing-session refusal.

Use existing TDD/runner/profile; no new dependencies, native/cloud/power/security
actions, children, push/merge/deploy. Focused tests in nova/tests/unit/compute/
test_lun_guest.py, nova/tests/unit/virt/libvirt/test_driver.py and relevant
changed test_lun_topology or startup contract cases. Run one covering selection
appropriate to changed role validation and PTY/TCP integration (including actual
conductor, initialize/resume, first-plan forgery, current boot, historical console,
existing-domain, target staging and ordinary affected disk/console controls).
Do not rerun unrelated whole stop/predecessor or whole Nova suites.

Exact command/env/exit recorder from the first new run; retain red failures,
corrections, warning/noise and local fake-peer limitations. Changed Python E/F/W,
in-memory compile, full original BASE..HEAD diffcheck, clean local commit.
Append full correction report to task-5e1c2-report.md: causes, fixes, exact tests/
commands/results, manifest/commit, no acceptance claim. Work checkpoint updated.
Root reads report/raw then same reviewer rechecks the entire original unit plus
correction with focused attention to findings. Return concise status/commit/test
summary/report path; no self-acceptance or c3 work.

## Root resolution: multiple explicit ephemeral BDMs have no historical DB order

The actual query block_device_mapping_get_all_by_instance has no ORDER BY;
get_block_device_info/convert_ephemerals preserve that input order, and blockinfo
assigns disk.ephN by enumerate. Protected guest_inputs sorts UUIDs. Root checked
these exact seams. Neither UUID/ID/target sorting nor the caller list establishes
the original file-to-BDM association. Do not invent that historical rule or drop
multi-ephemeral support from the requirement.

A narrow source capture extension is authorized if needed: finite symbolic local
slot per target, observed independently from live and persistent actual source
representations, stored in accepted topology or exact existing protected source
record. Both observations must agree; tie roles to captured instance/BDM at use,
with exact supported file/RBD source grammar and instance identity. No arbitrary
host path API/backend handle. Actual first attach/adoption producers must capture
it, writers preserve/recheck it, lossy old peers refuse. Historical missing
association retains observation-only behavior but cannot justify ambiguous
executable restoration; only fresh real admitted source capture can establish
it while source exists. No absent-domain reconstruction of that evidence.

Author to send exact minimal representation/producer/check locations before this
extension. Required real chain: source capture -> persisted protected identity ->
reordered DB/BDI input -> original correct ephN mapping, plus mismatched live/
persistent/BDM, wrong role and missing legacy evidence refusals before effects.
No generic source-file lifecycle/cleanup expansion. c3 remains unreleased.

Root GO on author's finite separate descriptor local_disk_slot proposal (None or
exact symbolic disk/disk.local/disk.swap/disk.config/disk.ephN), actual plan/adopt
capture, protected inventory and canonicalized ephemeral BDI order. Important
capture-context constraints: _snapshot/restore_xml also execute on conductor/
target and synthetic frontend. They must not classify a source compute using
that process's CONF.instances_path/RBD pool. Qualify exact configured source roots
at actual source adapter/capture or pass explicit narrow capture context; later
consumers compare the protected symbolic association. Synthetic saved_frontend
cannot fabricate an observed local-slot witness and cannot fail solely for
having no real source; observed-source validation remains distinct from logical
frontend matching. Preserve anchor through descriptor refresh. Missing legacy
fields refuse ambiguous multi-eph reconstruction, not all unambiguous roots/
swap/single-eph roles. Exact BDM identity remains checked in addition to target.
Review/tests include actual attach/adoption/restore controls and old peers.
