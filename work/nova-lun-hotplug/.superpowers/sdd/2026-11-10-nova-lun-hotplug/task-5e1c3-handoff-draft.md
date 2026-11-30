# c3 handoff draft — NOT ACCEPTED

Candidate full unit0344133394b3096985c511b830b2ca34db2693ef..
178546211a6fac24e4c4fbe8e27b17b3c8c06c50 (initialf5475f4 + correction1785462).
Independent full original-range re-review ACTIVE; initial I1–I4 not yet formally
closed. Source author completed/idle; tracked tree clean.
Do not source-release c4/d/e from this draft. Root reads/adjudicates complete
review and all corrections before writing a final accepted handoff.

## Candidate interfaces

InstanceDeviceMutation VERSION/MIN_VERSION1.17, candidate fingerprint
a25d3db083039924d515526bd173af51. Guestplan2/service79/topology1.4/
computeRPC6.12/scheduler4.6 unchanged. Existing conductor object RPC exposes
startup_firmware_inputs(context, token_id, owner), returning exact version1,
token_id, operation_revision, owner, instance_uuid, host, node, cell_uuid and
protected topology. It is a startup/resume producer, not arbitrary operation
lookup or first-attach authority.

nova/db/main/firmware.py contains serving(context, instance_uuid, host,
captured_cell), inputs, file_topology, basis_value, admission_basis and a fixed
startup writer wrapper. Fresh API Instance/Host mappings and actual serving
engine/manager are verified outside the writer; exact bind/current basis are
checked inside. Ordinary file-firmware startup/resume admission captures cell
from verified mapping because RequestContext transport drops cell_uuid.
Only that protected branch adds proof to guest_inputs/prepare_guest/check/
connection/dispatch/confirm/unknown/finish; existing _locked remains strict.
BIOS/no-files does not newly capture cell; offloaded/target behavior preserved.
No URL returned/logged, generic routing rewrite or API reads inside writer TX.

nova/virt/libvirt/lun_firmware.py: observe(topology, instance, owner, token_id),
validate, same(current,sealed), configure(guest,evidence), validate_xml,
file_backed; private retained evidence via prepare_retained/check_retained/
require_retained. These are current-readiness evidence only, not independent
effect authority or native settlement. Every fresh reply validates nonce and
operation authority before comparing stable projection. Observer incarnation
stays sealed; ordinary phase revision advancement is fresh, not resource drift.

Actual missing-domain PreparedGuest captures inputs and observes before first
assembly/effects, consumes exact approved loader/NVRAM/features/SMM/emulator,
revalidates before materialization/native use. Retained-inactive prepare_resume
observes before VIF/share/connect, materialization checks again, Session._native
checks before resume dispatch; native create branch uses local identity-only
carrier validation. No conductor in unsettled native closure. Already-running
observation cannot later grant create authority after transition to inactive.

## Finite provider and profile

Client -> root-owned fixed Unix observer -> independent protected OVO lookup ->
supervised Runtime, exact libvirt caps/absent-or-inactive domain, unique pinned
descriptor -> fixed dropped-credential Linux helper -> before/after checks.
Wireversion1 purpose=same_host_reuse, bindings only/no paths/commands. Socket
/run/nova-lun-firmware/observer.sock; fixed helper
/usr/libexec/nova-lun-firmware-probe. Fixed entry now:
/usr/bin/python3.11 -I -B -S /usr/libexec/nova-lun-firmware-observer.py;
generated console-script entry removed because it cannot meet bootstrap proof.
Pre-start foreground /usr/sbin/virtqemud with explicit virtqemud.conf, pinned
qemu.conf/NSS/artifacts/loaded libraries/descriptor directory inventories and
actual process/root/mount/user/LSM evidence. No retroactive pidfile adoption.
Dedicated authenticated TLS cell-broker inputs are deployment requirements;
no real credentials were generated/read/provisioned here.

Selected source libvirt10.0.0/QEMU8.2.0/x86_64 Linux6.8, ext4/xfs resources,
openat2/faccessat2/statx unique mount IDs/statmount IDMAP. Nonroot QEMU IDs/groups,
local-files NSS and no nscd socket, explicit namespaces=['mount'] and
remember_owner0/1; unknown/file-confining LSM and seccomp refuse. Normal private
/dev namespace retained. Qualified installed build/package provenance still
UNRUN; example placeholders intentionally cannot qualify a host. Never disable
security to force this profile to pass.

BIOS no-file branch independent of observer; stateless UEFI no invented NVRAM;
stateful existing nonempty raw regular NVRAM, no preflight repair/copy/reset.
Mutable content/normal timestamps/size are not immutable hashes; nonempty and
current access/identity checked. Immutable loader/template/descriptor hashed.
Unique current descriptor selection is not historical filename proof.
TemplateFormat XML is rejected for10.0 (introduced10.10); generic serializer
preserves vocabulary. Single SMM element and emulator/firmware roundtrip fixed.
Current code purpose supports missing/inactive startup; c4 running attach/adopt
and d/e local-power need their own real protected finite producers, not fake
startup/absent-domain records or caller-authoritative candidate paths.

## Evidence and required remaining owners

Root read COMPLETE report, exact cover command and final check records/raw:
firmwarematrix28/28; retained trueRED3 thenGREEN4; singlecover344=342pass,
old1.16 assertion + obsolete c2 selector,45.286s. Semantic admitted frontend
negative was included/passed. Corrections/user-map6/6,1.195s; full344 not repeated.
Initial30 Python files E/F/W/compile,36 source/package/test hashes, staged/full
diff0; initial43paths3983+/41-. Correction evidence below supersedes final
changed-path counts. Known warnings and every fixture
error retained; no aggregate unique-test count. Native Linux compilation/helper/
sockets/broker/host/boot/runtime UNRUN; macOS shim/sync-tpool/VSBD limits retained.

c4 actual first-attach/adopt initial boot capture/capability/failed-empty-row
compatibility is required CODE. d/e actual power/boot-policy terminal publisher,
5e2–4/f/g/h lifecycle/migration/HA,6 recovery and7 whole-branch/native/backend
qualification remain. Old5e4 actual delete/terminate regressions not waived.
Default feature flags remain false. No source acceptance from this draft.

## Correction1785462 candidate handoff (re-review still pending)

I1 shared SMM retains deep-copied parsed XML (off/omitted/TSEG included), returns
fresh copies and preserves ordinary Guest device enumeration. Constructed SMM
remains one on element; managed provider keeps profile refusal.
I2 root file_snapshot uses O_PATH/O_NOFOLLOW component walk and regular fstat
before any leaf metadata/data-open. Mutable NVRAM is metadata-only; immutable
content reopens only the internally held verified /proc/self/fd inode, compares
metadata before read and after. xattrs use that verified proc path; no arbitrary
FD/path service or unsupported fallback. Linux O_PATH/proc ABI remainsUNRUN.
I4 raw process maps retain kernel dev/inode per path object, deduplicate equal
segments but preserve conflicting objects, compare mandatory pins before baseline
and each current(). Same path with different dev/inode refuses.

I3 mandatory CPython3.11 source deployment:12 own entry/provider/verifier/parser
modules retain actual executing top-levelCodeType; fixed launcher retains its own
and captures14 explicitly named external parser imports with startup-only
sys.setprofile. Captured globals belong to actual sys.modules entry; missing/
preloaded/ambiguous capture and unsupported loader/form refuse, finally removes
hook. Exact SourceFileLoader, origin/spec/loader/co_filename and module-body code
must match compilation of pinned sourcebytes(flags0,dont_inherit,optimize0).
Direct-file __main__.__spec__None is explicitly supported only for main.
Runtime requires exact actual interpreter/argv/orig_argv/isolated/no-site flags,
fixed dependency root plus retained isolated stdlib paths, no ongoing hook and
stable source-origin list. All mandatory artifacts are checked before daemon
start and every current(); replacement/code/origin/search-root drift refuses.

Install staging requires already qualified PYTHON_TREE at
/usr/lib/nova-lun-firmware/python; Makefile fetches/installs no dependencies.
README/python-package.json record exact12/14 module set and qualified installed
layout. Profile/artifact example remains nonqualifying placeholder. No C build,
installation, actual isolated fixed-launcher invocation or service run occurred.
Unit tests execute real source/code/finite import capture but fake OS flags,
file/process identities and Linux/libvirt peers; source peers deliberately do
not call service main. No claim of a generic Python sandbox or arbitrary package
form. The broader actual installed runtime/build/source exclusion gate remains7.

Correction focused I1=5/5,I2=4/4,I4=4/4,I3codehost20/20,consumers11/11,
realbootstrap/filesystem10/10; overlapping not a unique total. ONE affected
cover166/166,17.250s. Subsequent exact-search-root red1 -> green9/9,2.791s;
166 was not rerun/relabelled after follow-up. Final refreshed E/F/W37,compile37,
43 source/package/testSHA checks and original-range diff0. Root read COMPLETE
report/raw evidence. Correction29paths980+/56-. Retain all old mixed cover,
fixture/macOS/lint-profile mistakes and known warnings; no warning-free claim.
Full review .superpowers/sdd/review-0344133..1785462.diff, two commits367572bytes;
expected task-5e1c3-final-review.md. Do not release c4 until root acceptance.
