# Task5c review correction — I1 and I2

Source release: sole existing author lun_target_recovery, starting exact HEAD
7e50fc431e7a2bcd872ba82bbce7d0bcd3ea95a9. The full5c base stays db52890.
Read complete task-5c-review.md and original task-5c-brief.md. Root read the full
review: Spec Issues / Quality Needs fixes, two Important findings. Both are
current shared-consumer gaps and must be closed before5c acceptance. No new
user mechanism question or broad preparation audit is needed.

## I1 — complete protected frontend before any connection

The supplied pre-live BDI currently proves only UUID/volume/CI. Actual blockinfo
subsequently consumes unchecked mount/type/bus/boot values. The review probe
observed vdz/virtio/disk/boot10 after exactly one connection and a CONFIRMED
receipt for protected sdb/scsi/lun. Its final string-versus-int expectation
failed; retain this exact evidence classification, not a claimed passing probe.

Validate the entire supplied volume set and all relevant frontend fields against
protected destination bindings/saved canonical topology BEFORE the first connect.
Alternatively construct frontend from exact protected values, while refusing
inconsistent supplied fields. Keep one complete upfront validation pass; a later
invalid BDM must not be discovered after connecting an earlier BDM. Do not fix by
ignoring input drift or relying on5g to validate a poisoned partial stage. Keep
ordinary/CDROM/boot devices and the exact-layout positive, same saved WWID/new
path and existing typed incomplete PreparedVolumes boundary. Add focused real
blockinfo behavioral RED/GREEN for device/type/bus/boot drift and complete-set
ordering, not only mock-return assertions.

## I2 — admitted current receiving connector provenance

Fresh Cinder reads currently compare protocol/target-LUN but discard connector
metadata preserved by nova.volume.cinder._translate_attachment_ref. Same volume,
VM, attachment and WWID cannot prove the correct receiving host/initiators.

Add a bounded immutable expected connector/provenance contract to the actual
startup and destination paths. It must bind exact instance/BDM/volume/attachment,
receiving host/owner/generation and protocol-specific host/initiator identity,
come from genuine current local connector/protected attachment producer evidence,
and be checked against the fresh Cinder attachment before native dispatch. Use
existing connector and typed receipt primitives where suitable. Do not turn an
arbitrary caller connector or a raw target host string into authority. Do not
substitute the original source connector for destination, infer authorization
from WWID/target-LUN, silently waive absent provenance, or make legacy ordinary
restoration permanently unsupported to avoid integrating its real attachment.
The current ordinary legacy path resolves an actual attachment ID by fresh volume
read; preserve and qualify that concrete path without mutating its source BDM.

The fixed target contract must have an enforceable slot that later5e/f/g/h actual
attachment producers can populate and consumers can verify. Creation/transfer of
attachments stays those tasks. Shared preparation here must seal and compare the
provenance, with no unowned attach/update/initialize_connection or generic new
workflow engine. Keep no-effect reads outside DB transactions and existing
Service/instance/journal ordering. Missing/wrong/mutated connector must refuse
before connect; no implicit cleanup of an uncertain existing phase. Protected
connector/secret/CI data must not leak to public status/errors.

Test same-VM wrong-host and wrong iSCSI/FC initiator, missing provenance and stale
binding with zero connections. Include exact valid source and distinct valid
destination connectors, source BDM/CI unchanged, ordinary crypto/CDROM/legacy
restoration and offloaded source attachment=None. Preserve typed wire/OVO
contracts, version/fingerprint checks and hard old-peer rejection when extended.
Ask root only for a specific unresolved interface/design constraint; do not
broaden into the full later attachment producer workflow.

## Covering validation and report

Use focused TDD and the existing runner/cached dependencies. Main covering paths:
- nova/tests/unit/compute/test_lun_target.py
- nova/tests/unit/compute/test_lun_startup.py
- affected managed/pre-live selectors in nova/tests/unit/virt/libvirt/test_driver.py
- modified storage/regeneration DB/OVO/contract tests and object fingerprints.
Run the exact affected tests once after fixes, with only warranted follow-up for
new edits/failures. Do not repeat the whole821 set by default. Sync-tpool only
for selected fake-libvirt fixtures; preserve all backend/native limits.

Append full fix report to task-5c-report.md with exact command/output/logs, RED
classification, new typed fields/signatures/versions and precise downstream
producer handoff. Keep task-5c-work.md current. Check changed-path E/F/W against
accepted base, compile and full fix diff. Local commit permitted; no push/merge,
installs/dependency changes, children, native/cloud/power/deployment or activation.
Return compact commit/test/concern summary. Root verifies evidence then same
independent reviewer examines the entire fix package, not supplied-suite reruns.
No5d source release before accepted closure of I1/I2 and cross-task dispositions.
